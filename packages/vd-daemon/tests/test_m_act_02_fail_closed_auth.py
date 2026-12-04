"""M-ACT-02 (M-CRIT-02) regression tests: fail-closed auth when VD_SESSION_TOKEN is unset."""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _get_status(base: str, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_tokenless_daemon_fails_closed_on_api_and_sse() -> None:
    port = _free_port()
    with tempfile.TemporaryDirectory(prefix="vd_m_act_02_", ignore_cleanup_errors=True) as tmp_dir:
        env = dict(os.environ)
        env.pop("VD_SESSION_TOKEN", None)
        env.pop("VD_EXCHANGE_CODE", None)
        env["VD_DB_DIR"] = str(pathlib.Path(tmp_dir) / "db")

        proc = subprocess.Popen(
            [sys.executable, "packages/vd-daemon/src/daemon.py", str(port)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(80):
                try:
                    code, _ = _get_status(base, "/api/v1/health")
                    if code == 200:
                        break
                except Exception:
                    time.sleep(0.1)
            else:
                raise TimeoutError("vd-daemon failed to start")

            st_proj, body_proj = _get_status(base, "/api/v1/project")
            assert st_proj == 401
            assert body_proj.get("error") == "UNAUTHORIZED"

            st_sse, body_sse = _get_status(base, "/api/v1/events/stream")
            assert st_sse == 401
            assert body_sse.get("error") == "UNAUTHORIZED"

            st_ex, body_ex = _get_status(base, "/api/v1/auth/exchange", method="POST", body={"code": "anything"})
            assert st_ex == 401
            assert body_ex.get("error") == "INVALID_OR_USED_CODE"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
