import io
import json
import pathlib
import sqlite3
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import acp_orchestrator  # noqa: E402
import agent_routes  # noqa: E402
import daemon  # noqa: E402
import mcp_live_server  # noqa: E402
import sync_propagator  # noqa: E402


class _FakeHandler:
    def __init__(self, con: sqlite3.Connection, headers: dict | None = None) -> None:
        self.con = con
        self.headers = headers or {}
        self.status = 0
        self.wfile = io.BytesIO()

    def send_response(self, status: int, _msg: str = "") -> None:
        self.status = status

    def send_header(self, _k: str, _v: str) -> None:
        pass

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass


def _make_seeded_db(tmp_path: pathlib.Path) -> sqlite3.Connection:
    con = daemon.init_db(tmp_path / "hwir.sqlite")
    daemon.seed_reference_board(con)
    return con


def test_role_capabilities_reject_disallowed_verbs_and_preserve_hwir(tmp_path: pathlib.Path) -> None:
    con = _make_seeded_db(tmp_path)
    try:
        rev_before = con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0]
        comp_row = con.execute(
            "SELECT refdes, x_nm, y_nm FROM components ORDER BY refdes LIMIT 1"
        ).fetchone()
        assert comp_row is not None
        refdes, orig_x, orig_y = str(comp_row[0]), int(comp_row[1]), int(comp_row[2])

        # 1. Read-only datasheet_researcher can inspect, cannot patch
        ok_res = mcp_live_server.dispatch_mcp_tool(
            "hw_inspect", {"agent_role": "datasheet_researcher"}, con=con
        )
        assert ok_res["ok"] is True

        deny_res = mcp_live_server.dispatch_mcp_tool(
            "hw_patch",
            {
                "agent_role": "datasheet_researcher",
                "ops": [{"op": "MOVE_COMPONENT", "refdes": refdes, "x_nm": orig_x + 1_000_000, "y_nm": orig_y}],
            },
            con=con,
        )
        assert deny_res["ok"] is False
        assert deny_res["status"] == 403
        assert deny_res["error_code"] == "AGENT_CAPABILITY_DENIED"

        # 2. verification_agent and release_agent cannot mutate or signoff Gate 8
        for role in ("verification_agent", "release_agent", "placement_agent", "routing_agent", "unknown_rogue_role"):
            signoff_res = mcp_live_server.dispatch_mcp_tool(
                "hw_signoff",
                {"agent_role": role, "actor": "bot", "human_confirmed": True},
                con=con,
            )
            assert signoff_res["ok"] is False
            assert signoff_res["status"] == 403
            assert signoff_res["error_code"] == "AGENT_CAPABILITY_DENIED"

        # 3. placement_agent cannot SET_LOCK or ADD_TRACE
        lock_deny_code, lock_deny_body = sync_propagator.commit_tx(
            con,
            {
                "agent_role": "placement_agent",
                "actor_kind": "agent",
                "ops": [{"op": "SET_LOCK", "refdes": refdes, "locked": False}],
            },
        )
        assert lock_deny_code == 403
        assert lock_deny_body["error_code"] == "AGENT_CAPABILITY_DENIED"

        trace_deny_code, trace_deny_body = sync_propagator.commit_tx(
            con,
            {
                "agent_role": "placement_agent",
                "actor_kind": "agent",
                "ops": [{"op": "ADD_TRACE", "net": "GND"}],
            },
        )
        assert trace_deny_code == 403
        assert trace_deny_body["error_code"] == "AGENT_CAPABILITY_DENIED"

        # 4. HTTP header X-VD-Agent-Role on /mcp tools/call denies disallowed action cleanly
        handler = _FakeHandler(con, headers={"X-VD-Agent-Role": "verification_agent"})
        handled = mcp_live_server.handle_mcp_http_post(
            handler,
            "/api/v1/mcp",
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "hw_patch", "arguments": {"ops": []}},
            },
            con=con,
        )
        assert handled is True
        rpc_out = json.loads(handler.wfile.getvalue().decode("utf-8"))
        assert rpc_out["result"]["isError"] is True
        assert rpc_out["result"]["structuredContent"]["error_code"] == "AGENT_CAPABILITY_DENIED"

        # 5. /api/v1/agent/autonomous rejects write role escalation
        auto_handler = _FakeHandler(con)
        assert agent_routes.handle_agent_post(
            auto_handler,
            "/api/v1/agent/autonomous",
            {"agent_role": "datasheet_researcher", "apply": True},
            tmp_path,
            lambda *_a: None,
            lambda *_a: None,
        )
        assert auto_handler.status == 403
        auto_body = json.loads(auto_handler.wfile.getvalue().decode("utf-8"))
        assert auto_body["error_code"] == "AGENT_CAPABILITY_DENIED"

        # 6. Verify HW-IR was completely untouched
        rev_after = con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0]
        comp_after = con.execute(
            "SELECT x_nm, y_nm FROM components WHERE refdes = ?", (refdes,)
        ).fetchone()
        assert rev_after == rev_before
        assert int(comp_after[0]) == orig_x
        assert int(comp_after[1]) == orig_y
        assert set(acp_orchestrator.serialize_role_capabilities().keys()) == set(
            acp_orchestrator.AGENT_ROLE_CAPABILITIES.keys()
        )
    finally:
        con.close()
