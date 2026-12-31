"""M-ACT-07 (M-CRIT-05, M-CRIT-20) regression tests: server-derived principal, spoof rejection, fail-closed ACP role."""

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

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import acp_orchestrator  # noqa: E402
import mcp_protocol_2026  # noqa: E402
from board_store import init_db  # noqa: E402

_HUMAN_TOKEN = "vd-m-act-07-human"
_AGENT_TOKEN = "vd-m-act-07-agent"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _req(base: str, method: str, path: str, token: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"X-VD-Token": token}
    if data is not None:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_acp_role_and_mcp_hw_lock_fail_closed(tmp_path: pathlib.Path) -> None:
    denial_none = acp_orchestrator.check_agent_role_capability(None, verb="hw_patch")
    assert denial_none is not None and denial_none["status"] == 403
    assert denial_none["error_code"] == "AGENT_CAPABILITY_DENIED"

    denial_empty = acp_orchestrator.check_agent_role_capability("   ", verb="hw_verify")
    assert denial_empty is not None and denial_empty["status"] == 403
    assert denial_empty["error_code"] == "AGENT_CAPABILITY_DENIED"

    con = init_db(tmp_path / "hw.vd.db")
    try:
        res_no_role = mcp_protocol_2026.dispatch_mcp_tool(
            "hw_lock",
            {"refdes": "J1", "locked": False, "human_confirmed": True},
            con=con,
        )
        assert res_no_role["ok"] is False
        assert res_no_role["error_code"] == "AGENT_CAPABILITY_DENIED"
    finally:
        con.close()


def test_agent_token_cannot_spoof_human_on_patch_or_tx_commit() -> None:
    port = _free_port()
    with tempfile.TemporaryDirectory(prefix="vd_m_act_07_", ignore_cleanup_errors=True) as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        env = dict(os.environ)
        env["VD_DB_DIR"] = str(tmp / "db")
        env["VD_SESSION_TOKEN"] = _HUMAN_TOKEN
        env["VD_AGENT_TOKEN"] = _AGENT_TOKEN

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
                    code, _ = _req(base, "GET", "/api/v1/health", _HUMAN_TOKEN)
                    if code == 200:
                        break
                except Exception:
                    time.sleep(0.1)
            else:
                raise TimeoutError("vd-daemon failed to start")

            st_b, board = _req(base, "GET", "/api/v1/board", _HUMAN_TOKEN)
            assert st_b == 200
            locked = [c for c in board.get("components", []) if c.get("locked")]
            assert locked, "Expected at least one locked component"
            locked_id = locked[0]["id"]

            # 1. Agent token claiming actor_kind="human" on /api/v1/patch -> 403 ACTOR_SPOOF_REJECTED
            st_spoof, body_spoof = _req(base, "POST", "/api/v1/patch", _AGENT_TOKEN, {
                "actor_kind": "human",
                "ops": [{"op": "MOVE_COMPONENT", "component_id": locked_id, "x_nm": 1_000_000, "y_nm": 1_000_000}],
            })
            assert st_spoof == 403
            assert body_spoof["error_code"] == "ACTOR_SPOOF_REJECTED"

            # 2. Agent token without actor_kind on locked row -> 409 KERNEL_LOCK_VIOLATION
            st_lock, body_lock = _req(base, "POST", "/api/v1/patch", _AGENT_TOKEN, {
                "ops": [{"op": "MOVE_COMPONENT", "component_id": locked_id, "x_nm": 1_000_000, "y_nm": 1_000_000}],
            })
            assert st_lock == 409
            assert body_lock["error_code"] == "KERNEL_LOCK_VIOLATION"

            # 3. Agent token claiming actor_kind="human" on /api/v1/tx/commit -> 403 ACTOR_SPOOF_REJECTED
            st_tx, body_tx = _req(base, "POST", "/api/v1/tx/commit", _AGENT_TOKEN, {
                "actor_kind": "human",
                "ops": [],
            })
            assert st_tx == 403
            assert body_tx["error_code"] == "ACTOR_SPOOF_REJECTED"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
