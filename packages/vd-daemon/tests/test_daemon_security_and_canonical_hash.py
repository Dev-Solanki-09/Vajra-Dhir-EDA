"""TDD tests for Task 3.5B: instance registry, project_id scoping, Host pinning, canonical 100nm hash & async job fencing."""

from __future__ import annotations

import pathlib
import sys

import pytest

_DAEMON_SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))


def test_instance_registry_project_scope_host_pin_and_token_file(tmp_path: pathlib.Path) -> None:
    from instance_registry import (
        is_strict_host_header,
        list_live_instances,
        register_instance,
        require_project_scope,
        resolve_project_endpoint,
        unregister_instance,
        write_owner_only_token_file,
    )

    reg_file = tmp_path / "instances.json"
    register_instance(reg_file, project_id="proj-a", host="127.0.0.1", port=41901, pid=1001)
    register_instance(reg_file, project_id="proj-b", host="127.0.0.1", port=41902, pid=1002)
    assert len(list_live_instances(reg_file)) == 2
    assert resolve_project_endpoint(reg_file, "proj-b") == "http://127.0.0.1:41902"

    unregister_instance(reg_file, project_id="proj-a")
    assert resolve_project_endpoint(reg_file, "proj-a") is None
    assert resolve_project_endpoint(reg_file, "proj-b") == "http://127.0.0.1:41902"

    # Strict project_id scoping
    assert require_project_scope({"project_id": "proj-b"}, active_project_id="proj-b")["ok"] is True
    missing = require_project_scope({}, active_project_id="proj-b")
    assert missing["ok"] is False and missing["error_code"] == "PROJECT_ID_REQUIRED"
    mismatch = require_project_scope({"project_id": "proj-a"}, active_project_id="proj-b")
    assert mismatch["ok"] is False and mismatch["error_code"] == "PROJECT_SCOPE_MISMATCH"

    # Strict Host header pinning (anti-DNS-rebinding)
    assert is_strict_host_header("127.0.0.1:41902", expected_port=41902) is True
    assert is_strict_host_header("localhost:41902", expected_port=41902) is True
    assert is_strict_host_header("evil.example:41902", expected_port=41902) is False
    assert is_strict_host_header("127.0.0.1:9999", expected_port=41902) is False
    assert is_strict_host_header("", expected_port=41902) is False

    # Owner-only token file write
    tok_path = write_owner_only_token_file(tmp_path / "daemon.token", "sec-tok-123")
    assert tok_path.is_file()
    assert tok_path.read_text(encoding="utf-8").strip() == "sec-tok-123"


def test_canonical_semantic_hash_ignores_sub100nm_and_formatting_jitter() -> None:
    from canonical_hash import canonical_semantic_sha256, quantize_nm

    assert quantize_nm(1_000_040) == 1_000_000
    assert quantize_nm(1_000_060) == 1_000_100

    board_a = {
        "updated_at": "2026-12-21T00:00:00Z",
        "comment_whitespace": "   foo  ",
        "components": [
            {"refdes": "R2", "x_nm": 10_000_000, "y_nm": 20_000_000, "value": "10k"},
            {"refdes": "R1", "x_nm": 5_000_000, "y_nm": 6_000_000, "value": "1k"},
        ],
        "traces": [
            {"id": "t1", "net": "GND", "layer": "F.Cu", "x1_nm": 0, "y1_nm": 0, "x2_nm": 10_000_000, "y2_nm": 0, "width_nm": 250_000}
        ],
    }
    # Reordered entities + different timestamp + 30 nm KiCad decimal-mm rounding jitter
    board_b = {
        "updated_at": "2026-12-25T12:34:56Z",
        "components": [
            {"refdes": "R1", "x_nm": 5_000_030, "y_nm": 5_999_970, "value": "1k"},
            {"refdes": "R2", "x_nm": 9_999_965, "y_nm": 20_000_020, "value": "10k"},
        ],
        "traces": [
            {"id": "t1", "net": "GND", "layer": "F.Cu", "x1_nm": 10, "y1_nm": -10, "x2_nm": 10_000_040, "y2_nm": 5, "width_nm": 250_020}
        ],
    }
    h_a = canonical_semantic_sha256(board_a)
    h_b = canonical_semantic_sha256(board_b)
    assert h_a == h_b

    # Real 500 nm movement MUST change hash
    board_moved = {
        "components": [
            {"refdes": "R1", "x_nm": 5_000_500, "y_nm": 6_000_000, "value": "1k"},
            {"refdes": "R2", "x_nm": 10_000_000, "y_nm": 20_000_000, "value": "10k"},
        ],
        "traces": board_a["traces"],
    }
    assert canonical_semantic_sha256(board_moved) != h_a


def test_async_job_base_rev_generation_fencing() -> None:
    from job_fencing import AsyncJobFence, evaluate_job_result

    fence = AsyncJobFence(job_id="padne-run-1", base_rev=41)
    ok = evaluate_job_result(fence, current_rev=41, payload={"max_drop_mv": 12.4})
    assert ok["accepted"] is True
    assert ok["status"] == "applied"
    assert ok["payload"]["max_drop_mv"] == 12.4

    # Human hit Ctrl+Z or moved a trace (rev 41 -> 42) while job was running
    stale = evaluate_job_result(fence, current_rev=42, payload={"max_drop_mv": 12.4})
    assert stale["accepted"] is False
    assert stale["status"] == "stale_dropped"
    assert stale["error_code"] == "STALE_JOB_DROPPED"
    assert stale["job_base_rev"] == 41
    assert stale["current_rev"] == 42


@pytest.mark.anyio
async def test_mcp_traceparent_and_sep2549_ttl_cache_meta() -> None:
    import mcp.types as mt
    from mcp import Client
    from mcp_protocol_2026 import SkillsListResult, build_mcp_server, extract_traceparent

    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    assert extract_traceparent({"traceparent": tp}) == tp
    assert extract_traceparent({"traceparent": "invalid-tp"}) is None
    assert extract_traceparent(None) is None

    class _SkillsListReq(mt.Request[mt.RequestParams | None, str]):
        method: str = "skills/list"
        params: mt.RequestParams | None = None

    srv = build_mcp_server(con=None, principal_id="agent")
    async with Client(srv) as client:
        listed = await client.session.send_request(_SkillsListReq(), SkillsListResult)
        data = listed.model_dump(by_alias=True)
        assert data["ttlMs"] > 0
        assert data["cacheScope"] == "workspace"
