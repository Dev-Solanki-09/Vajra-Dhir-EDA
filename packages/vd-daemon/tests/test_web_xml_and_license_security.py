"""M-ACT-06 (M-CRIT-13, M-CRIT-14, M-CRIT-17) CORS, XXE, rate-limit, and license parity tests."""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import auth_middleware  # noqa: E402
import fab_pack_engine  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_cors_rejects_different_port_origin() -> None:
    assert auth_middleware.is_allowed_origin("http://127.0.0.1:41900", expected_port=41900) is True
    assert auth_middleware.is_allowed_origin("http://localhost:41900", expected_port=41900) is True
    assert auth_middleware.is_allowed_origin("http://localhost:3000", expected_port=41900) is False


def test_xml_billion_laughs_rejected_cleanly(tmp_path: pathlib.Path) -> None:
    bomb = tmp_path / "xxe_bomb.xml"
    bomb.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE lolz [\n'
        ' <!ENTITY lol "lol">\n'
        ' <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">\n'
        ']>\n'
        '<IPC-2581><Content>&lol2;</Content></IPC-2581>\n',
        encoding="utf-8",
    )
    res = fab_pack_engine.validate_ipc2581_xml(bomb)
    assert res["valid"] is False
    assert res["error_count"] >= 1


def test_auth_exchange_rate_limited_and_nosniff_header(tmp_path: pathlib.Path) -> None:
    db_dir = tmp_path / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env["VD_DB_DIR"] = str(db_dir)
    env["VD_SESSION_TOKEN"] = "vd-m-act-06-human"

    proc = subprocess.Popen(
        [sys.executable, str(_DAEMON_SRC / "daemon.py"), str(port)],
        cwd=str(_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(60):
            try:
                r = urllib.request.Request(f"{base}/api/v1/health", method="GET")
                with urllib.request.urlopen(r, timeout=5) as resp:
                    if resp.status == 200:
                        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
                        break
            except Exception:
                time.sleep(0.2)
        else:
            pytest.fail("vd-daemon failed to start")

        statuses = []
        for _ in range(13):
            r = urllib.request.Request(
                f"{base}/api/v1/auth/exchange",
                data=json.dumps({"code": "bad-code"}).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(r, timeout=5) as resp:
                    statuses.append(resp.status)
            except urllib.error.HTTPError as exc:
                statuses.append(exc.code)
        assert 429 in statuses
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_zero_unwrap_in_nine_gates_and_spdx_parity() -> None:
    pipeline_rs = (_ROOT / "packages" / "nine-gates" / "src" / "pipeline.rs").read_text(encoding="utf-8")
    assert ".unwrap()" not in pipeline_rs

    proc = subprocess.run(
        ["node", "scripts/check-spdx-firewall.mjs"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"check-spdx-firewall failed:\n{proc.stdout}\n{proc.stderr}"
    arch = (_ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    rel = (_ROOT / "docs" / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in arch
    assert "GPL-3.0-or-later" in rel
