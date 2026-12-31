"""Strict, zero-mock real-HTTP & real-SQLite tests for stateless MCP 2026-07-28 server (S5.01)."""

from __future__ import annotations

import http.client
import json
import pathlib
import sqlite3
import sys
import threading
import uuid
from typing import Any

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VD_HOST_DIR = REPO_ROOT / "services" / "vd-host"
if str(VD_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(VD_HOST_DIR))

from mcp_server import (  # noqa: E402
    MCP_PROTOCOL_VERSION,
    UI_APP_URIS,
    create_http_server,
)
from workspace_fs import init_project_workspace, rebuild_board_db_from_git  # noqa: E402

TEST_TOKEN = "vd-s501-test-bearer-token-32chars-min"


def _make_live_db(tmp_path: pathlib.Path) -> tuple[pathlib.Path, str]:
    ws = tmp_path / "proj"
    proj_id = str(uuid.uuid4())
    board_id = str(uuid.uuid4())
    init_project_workspace(ws, "mcp-test-board", project_uuid=proj_id, board_uuid=board_id, init_git=False)
    db_path = rebuild_board_db_from_git(ws)
    return db_path, proj_id


def _post_mcp(
    port: int,
    payload: dict[str, Any] | bytes,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        hdrs = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TEST_TOKEN}",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            "Host": f"127.0.0.1:{port}",
        }
        if isinstance(payload, dict) and "method" in payload:
            hdrs["Mcp-Method"] = str(payload["method"])
            if payload["method"] == "tools/call" and isinstance(payload.get("params"), dict) and "name" in payload["params"]:
                hdrs["Mcp-Name"] = str(payload["params"]["name"])
        if headers:
            for k, v in headers.items():
                if v == "__DROP__":
                    hdrs.pop(k, None)
                else:
                    hdrs[k] = v
        conn.request("POST", "/mcp", body=raw, headers=hdrs)
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        return resp.status, body
    finally:
        conn.close()


def _get_json(port: int, path: str) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read().decode("utf-8"))
    finally:
        conn.close()


@pytest.fixture()
def live_mcp(tmp_path: pathlib.Path):
    db_path, proj_id = _make_live_db(tmp_path)
    server, core = create_http_server(
        db_path=db_path,
        project_id=proj_id,
        bearer_token=TEST_TOKEN,
        host="127.0.0.1",
        port=0,
    )
    port = int(server.server_address[1])
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield port, db_path, proj_id, core
    finally:
        server.shutdown()
        server.server_close()


def test_mcp_2026_discover_well_known_and_traceparent(live_mcp) -> None:
    port, _db, _proj, _core = live_mcp
    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

    status, body = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "server/discover",
            "_meta": {"traceparent": tp},
        },
    )
    assert status == 200
    res = body["result"]
    assert res["protocolVersion"] == "2026-07-28"
    assert res["stateless"] is True
    assert res["cacheScope"] == "private"
    assert res["ttlMs"] > 0
    assert res["issuer"] == f"http://127.0.0.1:{port}"
    assert res["authorization_response_iss_parameter_supported"] is True
    assert res["hotToolsCount"] == 16
    assert body["_meta"]["traceparent"] == tp
    assert body["_meta"]["cacheScope"] == "private"
    # Zero deprecated capabilities
    caps = set(res["capabilities"].keys())
    assert not (caps & {"roots", "sampling", "logging"})

    # RFC 9207 OAuth metadata endpoints
    st_as, meta_as = _get_json(port, "/.well-known/oauth-authorization-server")
    assert st_as == 200
    assert meta_as["issuer"] == f"http://127.0.0.1:{port}"
    assert meta_as["authorization_response_iss_parameter_supported"] is True

    st_rs, meta_rs = _get_json(port, "/.well-known/oauth-protected-resource")
    assert st_rs == 200
    assert meta_rs["resource"] == f"http://127.0.0.1:{port}/mcp"


def test_mcp_2026_strict_header_auth_origin_and_deprecated_rejections(live_mcp) -> None:
    port, _db, _proj, _core = live_mcp
    base_req = {
        "jsonrpc": "2.0",
        "id": 2,
        "protocol_version": MCP_PROTOCOL_VERSION,
        "method": "tools/list",
    }

    # 1. Missing/wrong Bearer token -> 401 AUTH_REQUIRED
    st, body = _post_mcp(port, base_req, headers={"Authorization": "Bearer wrong"})
    assert st == 401 and body["error"]["data"]["error_code"] == "AUTH_REQUIRED"
    st, body = _post_mcp(port, base_req, headers={"Authorization": "__DROP__"})
    assert st == 401 and body["error"]["data"]["error_code"] == "AUTH_REQUIRED"

    # 2. Evil Origin & Host headers -> 403 ORIGIN_REJECTED
    for bad_origin in ("http://evil.com", f"http://127.0.0.1.evil.com:{port}", f"http://127.0.0.1:{port + 1}"):
        st, body = _post_mcp(port, base_req, headers={"Origin": bad_origin})
        assert st == 403 and body["error"]["data"]["error_code"] == "ORIGIN_REJECTED", bad_origin

    # 3. Stateful Mcp-Session-Id header forbidden
    st, body = _post_mcp(port, base_req, headers={"Mcp-Session-Id": "legacy-session-123"})
    assert st == 400 and body["error"]["code"] == -32020

    # 4. Protocol version mismatch -> 400 / -32022
    st, body = _post_mcp(port, base_req, headers={"MCP-Protocol-Version": "2025-03-26"})
    assert st == 400 and body["error"]["code"] == -32022
    st, body = _post_mcp(port, base_req, headers={"MCP-Protocol-Version": "__DROP__"})
    assert st == 400 and body["error"]["code"] == -32022

    # 5. Mcp-Method mismatch -> 400 / -32020
    st, body = _post_mcp(port, base_req, headers={"Mcp-Method": "server/discover"})
    assert st == 400 and body["error"]["code"] == -32020

    # 6. Mcp-Name mismatch on tools/call -> 400 / -32020
    st, body = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tools/call",
            "params": {"name": "hw_inspect", "arguments": {}},
        },
        headers={"Mcp-Name": "hw_discover"},
    )
    assert st == 400 and body["error"]["code"] == -32020

    # 7. Missing/unsupported capability -> 400 / -32021
    st, body = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 4,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "server/discover",
            "params": {"required_capability": "io.modelcontextprotocol/nonexistent"},
        },
    )
    assert st == 400 and body["error"]["code"] == -32021

    # 8. Deprecated SEP-2577 methods + initialize rejected (-32601)
    for dead_method in ("roots/list", "sampling/createMessage", "logging/setLevel", "initialize"):
        st, body = _post_mcp(
            port,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "protocol_version": MCP_PROTOCOL_VERSION,
                "method": dead_method,
            },
        )
        assert st == 400 and body["error"]["code"] == -32601, dead_method

    # 9. Malformed JSON -> 400 INVALID_JSON
    st, body = _post_mcp(port, b"{not valid json", headers={"Mcp-Method": "tools/list"})
    assert st == 400 and body["error"]["data"]["error_code"] == "INVALID_JSON"


def test_mcp_2026_gate8_mrtr_tasks_base_rev_and_csp_apps(live_mcp) -> None:
    port, db_path, proj_id, _core = live_mcp

    # 1. Agent calling hw_signoff or hw_export -> 403 GATE8_HUMAN_ONLY
    for gated in ("hw_signoff", "hw_export"):
        st, body = _post_mcp(
            port,
            {
                "jsonrpc": "2.0",
                "id": 10,
                "protocol_version": MCP_PROTOCOL_VERSION,
                "method": "tools/call",
                "params": {"name": gated, "arguments": {"actor": "agent", "human_confirmed": True}},
            },
        )
        assert st == 403 and body["error"]["data"]["error_code"] == "GATE8_HUMAN_ONLY"

    # 2. Human without confirmation -> MRTR input_required
    st, body = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 11,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tools/call",
            "params": {"name": "hw_export", "arguments": {"actor": "human", "human_confirmed": False}},
        },
    )
    assert st == 200 and body["result"]["status"] == "input_required" and body["result"]["mrtr"] is True

    # 3. Human WITH confirmation -> allowed
    st, body = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 12,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tools/call",
            "params": {"name": "hw_export", "arguments": {"actor": "human", "human_confirmed": True, "base_rev": 0}},
        },
    )
    assert st == 200 and body["result"]["status"] == "completed"

    # 4. Real SQLite tasks lifecycle fenced on base_rev
    st, created = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 13,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tasks/create",
            "params": {"engine_id": "freerouting", "base_rev": 0},
        },
    )
    assert st == 200 and created["result"]["state"] == "QUEUED"
    task_id = created["result"]["taskId"]

    st, upd_ok = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 14,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tasks/update",
            "params": {"taskId": task_id, "state": "RUNNING"},
        },
    )
    assert st == 200 and upd_ok["result"]["state"] == "RUNNING"

    # Simulate human advancing project rev in SQLite -> task MUST fail closed with STALE_BASE_REV (409)!
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("UPDATE projects SET rev = 5 WHERE uuid = ?", (proj_id,))
        conn.commit()
    finally:
        conn.close()

    st, stale = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 15,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tasks/update",
            "params": {"taskId": task_id, "state": "SUCCEEDED"},
        },
    )
    assert st == 409 and stale["error"]["data"]["error_code"] == "STALE_BASE_REV"

    # Cancel still works cleanly so stale jobs can be terminated
    st, cancelled = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 16,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "tasks/cancel",
            "params": {"taskId": task_id},
        },
    )
    assert st == 200 and cancelled["result"]["state"] == "CANCELLED"

    # 5. Double-origin CSP sandbox on all ui://vajra/* MCP Apps
    st, res_list = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 17,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "resources/list",
        },
    )
    assert st == 200
    uris = [r["uri"] for r in res_list["result"]["resources"]]
    assert tuple(uris) == UI_APP_URIS
    st, app_res = _post_mcp(
        port,
        {
            "jsonrpc": "2.0",
            "id": 18,
            "protocol_version": MCP_PROTOCOL_VERSION,
            "method": "resources/read",
            "params": {"uri": "ui://vajra/gerber"},
        },
    )
    assert st == 200
    assert app_res["result"]["doubleOrigin"] is True
    assert app_res["result"]["cacheScope"] == "private"
    assert "default-src 'none'" in app_res["result"]["csp"]
    assert "frame-ancestors 'none'" in app_res["result"]["csp"]

    # Non-loopback binding refused
    with pytest.raises(ValueError, match="ORIGIN_REJECTED"):
        create_http_server(
            db_path=db_path,
            project_id=proj_id,
            bearer_token=TEST_TOKEN,
            host="0.0.0.0",
        )
