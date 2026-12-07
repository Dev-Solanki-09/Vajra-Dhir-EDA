"""M-ACT-02 (M-CRIT-03) loopback TCP principal isolation matrix tests."""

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

import sync_propagator  # noqa: E402
from board_store import init_db  # noqa: E402

_HUMAN_TOKEN = "vd-m-act-02-human-tok"
_AGENT_TOKEN = "vd-m-act-02-agent-tok"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _req(base: str, method: str, path: str, token: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = {"X-VD-Token": token, "Content-Type": "application/json"}
    r = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_commit_tx_defaults_missing_principal_to_agent(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "default_principal.vd.db"
    con = init_db(db_path)
    try:
        code, body = sync_propagator.commit_tx(
            con,
            {
                "actor_kind": "human",
                "ops": [],
            },
        )
        assert code == 403
        assert body["error_code"] == "ACTOR_SPOOF_REJECTED"
    finally:
        con.close()


def test_agent_token_escalation_matrix_over_live_tcp(tmp_path: pathlib.Path) -> None:
    db_dir = tmp_path / "db"
    db_dir.mkdir(parents=True, exist_ok=True)

    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env["VD_DB_DIR"] = str(db_dir)
    env["VD_SESSION_TOKEN"] = _HUMAN_TOKEN
    env["VD_AGENT_TOKEN"] = _AGENT_TOKEN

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
                st, _ = _req(base, "GET", "/api/v1/health", _HUMAN_TOKEN, None)
                if st == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            pytest.fail("vd-daemon failed to become healthy")

        st_b, board = _req(base, "GET", "/api/v1/board", _HUMAN_TOKEN, None)
        assert st_b == 200
        locked = [c for c in board.get("components", []) if c.get("locked")]
        assert locked
        comp_id = str(locked[0]["id"])

        # 1. MCP hw_patch spoofing actor_kind='human' on locked component
        st, mcp_resp = _req(
            base,
            "POST",
            "/mcp",
            _AGENT_TOKEN,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "hw_patch",
                    "arguments": {
                        "agent_role": "layout_agent",
                        "actor_kind": "human",
                        "ops": [{"op": "MOVE_COMPONENT", "component_id": comp_id, "x_nm": 99000000, "y_nm": 99000000}],
                    },
                },
            },
        )
        assert st == 200
        text_payload = json.dumps(mcp_resp)
        assert "ACTOR_SPOOF_REJECTED" in text_payload or "KERNEL_LOCK_VIOLATION" in text_payload or "403" in text_payload

        # 2. Gate-8 signoff spoofed with actor_role='engineer'
        st, body = _req(
            base,
            "POST",
            "/api/v1/fab/signoff",
            _AGENT_TOKEN,
            {"actor": "boss", "actor_role": "engineer", "human_confirmed": True},
        )
        assert st == 403 and body.get("error_code") == "GATE8_HUMAN_SIGNOFF_REQUIRED"

        # 3-8. Privileged control-plane endpoints
        for path, payload in (
            ("/api/v1/agent/policy", {"tier": "PUBLIC_OPEN"}),
            ("/api/v1/agent/settings", {"memory_write_approval": False}),
            ("/api/v1/agent/vault", {"provider": "openai", "clear": True}),
            ("/api/v1/undo", {}),
            ("/api/v1/redo", {}),
            ("/api/v1/tx/undo", {}),
            ("/api/v1/tx/redo", {}),
            ("/api/v1/system/shutdown", {}),
        ):
            st, body = _req(base, "POST", path, _AGENT_TOKEN, payload)
            assert st == 403, f"Expected 403 on {path}, got {st}: {body}"
            assert body.get("error_code") == "HUMAN_PRINCIPAL_REQUIRED", f"Bad error_code on {path}: {body}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
