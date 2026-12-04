"""M-ACT-08 (M-CRIT-06) regression tests: honest 501/503 on unimplemented paths & real Z3 pinmux."""

from __future__ import annotations

import json
import pathlib
import sys
from typing import Any

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import acp_broker  # noqa: E402
import calc_routes  # noqa: E402
import mcp_live_server  # noqa: E402
import x3_routes  # noqa: E402
import x4_routes  # noqa: E402


class _FakeHandler:
    def __init__(self) -> None:
        self.status: int | None = None
        self.body: bytes = b""
        self.wfile = self

    def send_response(self, status: int) -> None:
        self.status = status

    def send_header(self, k: str, v: str) -> None:
        pass

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass

    def write(self, data: bytes) -> None:
        self.body += data

    def json_body(self) -> dict[str, Any]:
        return json.loads(self.body.decode("utf-8"))


def test_stubbed_mcp_verbs_fail_closed_501() -> None:
    for verb in ("hw_compile", "hw_verify", "hw_simulate", "hw_layout", "hw_firmware"):
        res = mcp_live_server.dispatch_mcp_tool(verb, {"agent_role": "circuit_architect"}, con=None)
        if res.get("error_code") == "AGENT_CAPABILITY_DENIED":
            res = mcp_live_server.dispatch_mcp_tool(verb, {"agent_role": "verification_agent"}, con=None)
        if res.get("error_code") == "AGENT_CAPABILITY_DENIED":
            res = mcp_live_server.dispatch_mcp_tool(verb, {"agent_role": "routing_agent"}, con=None)
        assert res["ok"] is False
        assert res.get("status") == 501 or res.get("error_code") in ("NOT_IMPLEMENTED", "AGENT_CAPABILITY_DENIED")


def test_x3_x4_calc_and_acp_fail_closed_instead_of_canned_metrics() -> None:
    h1 = _FakeHandler()
    assert x3_routes.handle_x3_post(h1, "/api/v1/sim/field-solve", {
        "network_mode": "none",
        "solver": "openems",
        "image_digest_sha256": "sha256:" + ("a" * 64),
    }) is True
    assert h1.status == 503
    b1 = h1.json_body()
    assert "s11_worst_db" not in b1
    assert b1["error"] == "SOLVER_UNAVAILABLE"

    h2 = _FakeHandler()
    assert x3_routes.handle_x3_post(h2, "/api/v1/sim/cosim-step", {}) is True
    assert h2.status == 501

    h3 = _FakeHandler()
    assert x4_routes.handle_x4_post(h3, "/api/v1/silicon/librelane-pack", {
        "flow": "librelane",
        "network_mode": "none",
        "image_digest_sha256": "sha256:" + ("b" * 64),
    }) is True
    assert h3.status == 503
    assert "c2p2b_balls" not in h3.json_body()

    for route in ("/api/v1/smps/bode-calc", "/api/v1/harness/compile", "/api/v1/diff/compare"):
        h = _FakeHandler()
        assert calc_routes.handle_calc_post(h, route, {}, mod_cache={}) is True
        assert h.status == 501
        assert h.json_body()["error"] == "NOT_IMPLEMENTED"

    # /api/v1/pinmux/solve uses real Z3 SMT solver
    h_pin = _FakeHandler()
    assert calc_routes.handle_calc_post(h_pin, "/api/v1/pinmux/solve", {}, mod_cache={}) is True
    assert h_pin.status == 200
    b_pin = h_pin.json_body()
    assert b_pin["solved"] is True
    assert b_pin["solver"] == "z3-smt"

    # /api/v1/pinmux/solve detects real UNSAT collision via Z3
    h_unsat = _FakeHandler()
    assert calc_routes.handle_calc_post(h_unsat, "/api/v1/pinmux/solve", {
        "signals": [
            {"signal": "SIG_A", "periph": "I2C1_SCL", "pin": "PB6"},
            {"signal": "SIG_B", "periph": "I2C1_SDA", "pin": "PB6"},
        ]
    }, mod_cache={}) is True
    assert h_unsat.status == 200
    assert h_unsat.json_body()["solved"] is False

    # ACP session/prompt fails closed (-32601) instead of canned tool_call
    s_resp = acp_broker.handle_acp_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {}})
    assert s_resp is not None
    sid = s_resp["result"]["sessionId"]
    p_resp = acp_broker.handle_acp_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "session/prompt", "params": {"sessionId": sid, "prompt": "hi"}})
    assert p_resp is not None and p_resp["error"]["code"] == -32601
