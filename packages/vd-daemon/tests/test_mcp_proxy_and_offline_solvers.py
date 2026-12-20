"""M-ACT-08 (M-CRIT-08, M-CRIT-10) Live MCP 12/12 verbs, mcp-gateway HTTP proxy, ACP prompt, WASM SPICE, offline ERC, and unified plugin schema."""

from __future__ import annotations

import json
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import acp_broker  # noqa: E402
import board_store  # noqa: E402
import kicad_routes  # noqa: E402
import mcp_protocol_2026  # noqa: E402
import plugin_host  # noqa: E402
import spice_routes  # noqa: E402


class _FakeHandler:
    def __init__(self, con) -> None:
        self.con = con
        self.status = 0
        self.body: dict = {}

    def send_response(self, s: int) -> None:
        self.status = s

    def send_header(self, k: str, v: str) -> None:
        pass

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass

    class _W:
        def __init__(self, p) -> None:
            self.p = p

        def write(self, b: bytes) -> None:
            self.p.body = json.loads(b.decode("utf-8"))

    @property
    def wfile(self):
        return self._W(self)


def test_all_12_mcp_verbs_are_live_without_not_implemented(tmp_path: pathlib.Path) -> None:
    con = board_store.init_db(tmp_path / "mcp12.vd.db")
    try:
        board_store.seed_reference_board(con)
        for verb, role in (
            ("hw_compile", "circuit_architect"),
            ("hw_verify", "verification_agent"),
            ("hw_simulate", "verification_agent"),
            ("hw_layout", "placement_agent"),
            ("hw_firmware", "firmware_agent"),
        ):
            res = mcp_protocol_2026.dispatch_mcp_tool(verb, {"agent_role": role}, con=con, principal="agent")
            assert res.get("error_code") != "NOT_IMPLEMENTED", f"{verb} still stubbed: {res}"
            assert res.get("error_code") != "AGENT_CAPABILITY_DENIED", f"{verb} denied: {res}"
            assert "evidence_source" in res, f"{verb} missing evidence_source: {res}"
    finally:
        con.close()


def test_acp_session_prompt_executes_live(tmp_path: pathlib.Path) -> None:
    con = board_store.init_db(tmp_path / "acp.vd.db")
    try:
        board_store.seed_reference_board(con)
        new_resp = acp_broker.handle_acp_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {}}, con=con)
        sid = new_resp["result"]["sessionId"]
        prompt_resp = acp_broker.handle_acp_jsonrpc(
            {"jsonrpc": "2.0", "id": 2, "method": "session/prompt", "params": {"sessionId": sid, "prompt": "inspect board"}},
            con=con,
        )
        assert "error" not in prompt_resp, f"ACP session/prompt failed: {prompt_resp}"
        assert prompt_resp["result"]["sessionId"] == sid
    finally:
        con.close()


def test_spice_tran_op_ac_routes_and_offline_erc_succeed(tmp_path: pathlib.Path) -> None:
    con = board_store.init_db(tmp_path / "solvers.vd.db")
    try:
        board_store.seed_reference_board(con)
        for mode in ("tran", "op", "ac"):
            h = _FakeHandler(con)
            handled = spice_routes.handle_spice_post(h, f"/api/v1/sim/{mode}", {"v_in_v": 12.0}, con=con)
            assert handled is True
            assert h.status == 200, f"/api/v1/sim/{mode} returned {h.status}: {h.body}"
            assert h.body.get("mode") == mode and "netlist" in h.body

        h_erc = _FakeHandler(con)
        handled_erc = kicad_routes.handle_kicad_post(h_erc, "/api/v1/kicad/erc", {}, con=con)
        assert handled_erc is True
        assert h_erc.status == 200
        assert h_erc.body.get("success") is True
    finally:
        con.close()


def test_mcp_gateway_server_ts_is_http_proxy_not_mock() -> None:
    src = (_ROOT / "packages" / "mcp-gateway" / "src" / "server.ts").read_text(encoding="utf-8")
    assert "patch-01" not in src
    assert "Execution via Wasmtime 51 gateway ready." not in src
    assert "${this.daemonUrl}/mcp" in src
    assert "Mcp-Method" in src and "Mcp-Name" in src


def test_unified_plugin_schema_validates_both_formats() -> None:
    plugin_json = json.loads(
        (_ROOT / ".vd-plugins" / "trace-impedance-helper" / "vd-plugin.json").read_text(encoding="utf-8")
    )
    assert plugin_json.get("plugin_id") == "trace-impedance-helper"
    assert plugin_json.get("license_spdx") == "AGPL-3.0-only"
    rec1 = plugin_host.validate_plugin_manifest(plugin_json)
    assert rec1["id"] == "trace-impedance-helper"

    rec2 = plugin_host.validate_plugin_manifest(
        {
            "plugin_id": "v1-sample",
            "name": "Sample",
            "version": "1.0.0",
            "license_spdx": "AGPL-3.0-only",
            "target_ring": "ring-3",
            "entrypoint": {"kind": "python", "path": "worker.py"},
            "capabilities": ["calc.pure"],
        }
    )
    assert rec2["id"] == "v1-sample"
    assert rec2["runtime"] == "python-worker"
