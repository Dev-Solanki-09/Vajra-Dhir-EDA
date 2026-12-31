"""Strict, zero-mock S5.03 tests for NARAD Blackboard, Presence Cursor, M0-M3, 6 backends, FTS5 & RL export."""

from __future__ import annotations

import concurrent.futures
import json
import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from narad.blackboard import (  # noqa: E402
    ALLOWED_COMPUTE_BACKENDS,
    AuthorityMode,
    Blackboard,
    BlackboardError,
    BlackboardMemoryFTS,
    append_rl_trajectory,
    evaluate_authority,
    promote_skill_tier,
    validate_cron_schedule,
    validate_remote_burst_config,
)
from narad.presence import EntityPos, PresenceCursor, PresenceError  # noqa: E402


def test_blackboard_artifact_only_close_qa_veto_and_stall_salvage(tmp_path: pathlib.Path) -> None:
    art_root = tmp_path / "artifacts"
    art_root.mkdir()
    bb = Blackboard(art_root)

    # 1. Cannot verify/close without attached verified artifact on disk
    t1 = bb.open_ticket(ticket_id="T-01", owner_role="layout_route", summary="Route buck SW", entity_uuids=["u-sw-1"])
    bb.claim_ticket("T-01", "layout_route")
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        bb.verify_ticket("T-01")
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        bb.close_ticket("T-01")

    # 2. Traversal/missing artifact rejected fail-closed
    with pytest.raises(BlackboardError, match="SYMLINK_ESCAPE"):
        bb.attach_artifact("T-01", "../outside.json")
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        bb.attach_artifact("T-01", "does_not_exist.json")

    # 3. Attach real artifact, QA veto blocks close until lifted
    drc_file = art_root / "drc_pass.json"
    drc_file.write_text(json.dumps({"errors": 0, "unconnected": 0}), encoding="utf-8")
    bb.attach_artifact("T-01", "drc_pass.json", metric_score=1.0)
    bb.verify_ticket("T-01")

    # Non-QA role cannot issue veto; qa_gatekeeper_ro can block merge
    with pytest.raises(BlackboardError, match="FORBIDDEN_PRINCIPAL"):
        bb.record_qa_veto("T-01", "layout_route", "nope")
    bb.record_qa_veto("T-01", "qa_gatekeeper_ro", "missing thermal vias")
    with pytest.raises(BlackboardError, match="FORBIDDEN_PRINCIPAL"):
        bb.close_ticket("T-01")
    bb.clear_qa_veto("T-01", "qa_gatekeeper_ro")
    closed = bb.close_ticket("T-01")
    assert closed.state == "CLOSED"
    assert t1.to_schema_dict()["state"] == "CLOSED"

    # 4. Tampered artifact after attach MUST fail verify_ticket
    bb.open_ticket(ticket_id="T-TAMPER", owner_role="analog_pi", summary="Check PDN")
    bb.claim_ticket("T-TAMPER", "analog_pi")
    pdn = art_root / "pdn.json"
    pdn.write_text('{"z_mohm": 12}', encoding="utf-8")
    bb.attach_artifact("T-TAMPER", "pdn.json", metric_score=12.0)
    pdn.write_text('{"z_mohm": 999}', encoding="utf-8")
    with pytest.raises(BlackboardError, match="tampered"):
        bb.verify_ticket("T-TAMPER")

    # 5. Stall salvage after 2 consecutive flat passes (same metric / artifact hash)
    bb.open_ticket(ticket_id="T-STALL", owner_role="layout_route", summary="Difficult BGA", entity_uuids=["u-bga"])
    bb.claim_ticket("T-STALL", "layout_route")
    f1 = art_root / "pass1.json"
    f1.write_text('{"unconnected": 3}', encoding="utf-8")
    bb.attach_artifact("T-STALL", "pass1.json", metric_score=3.0)
    assert bb.attach_artifact("T-STALL", "pass1.json", metric_score=3.0).state == "ARTIFACT_ATTACHED"
    stalled = bb.attach_artifact("T-STALL", "pass1.json", metric_score=3.0)
    assert stalled.state == "STALLED_ESCALATED"
    assert stalled.salvage_snapshot is not None
    assert stalled.salvage_snapshot["reason"] == "TWO_CONSECUTIVE_FLAT_PASSES"


def test_blackboard_human_lock_immunity_qa_readonly_and_concurrency(tmp_path: pathlib.Path) -> None:
    bb = Blackboard(tmp_path / "art")
    bb.set_human_lock("u-locked-j1", locked=True)

    # Agent claim on human_locked UUID fails closed
    bb.open_ticket(ticket_id="T-LOCK", owner_role="layout_route", summary="Move J1", entity_uuids=["u-locked-j1"])
    with pytest.raises(BlackboardError, match="KERNEL_LOCK_VIOLATION"):
        bb.claim_ticket("T-LOCK", "layout_route")

    # Read-only QA Gatekeeper cannot claim mutable entity ticket
    bb.open_ticket(ticket_id="T-QA", owner_role="qa_gatekeeper_ro", summary="Edit C1", entity_uuids=["u-c1"])
    with pytest.raises(BlackboardError, match="FORBIDDEN_PRINCIPAL"):
        bb.claim_ticket("T-QA", "qa_gatekeeper_ro")

    # Concurrent claim race on same entity UUID -> EXACTLY ONE winner
    bb.open_ticket(ticket_id="T-R1", owner_role="layout_route", summary="Edit U1", entity_uuids=["u-u1"])
    bb.open_ticket(ticket_id="T-R2", owner_role="analog_pi", summary="Edit U1", entity_uuids=["u-u1"])

    def _claim(tid: str) -> str:
        try:
            bb.claim_ticket(tid, "layout_route" if tid == "T-R1" else "analog_pi")
            return "WIN"
        except BlackboardError as exc:
            assert exc.code == "MERGE_CONFLICT"
            return "CONFLICT"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_claim, ("T-R1", "T-R2")))
    assert sorted(outcomes) == ["CONFLICT", "WIN"]


def test_presence_cursor_gesture_yield_lock_immunity_and_ctrl_z() -> None:
    cur = PresenceCursor(
        [
            EntityPos("u-locked", 10_000_000, 20_000_000, locked=True),
            EntityPos("u-free", 5_000_000, 6_000_000, locked=False),
        ]
    )

    # Human lock strictly immutable (0 drift)
    with pytest.raises(PresenceError, match="KERNEL_LOCK_VIOLATION"):
        cur.agent_move("u-locked", 99, 99)
    assert cur.get_entity("u-locked").x_nm == 10_000_000

    # Immediate yield during active human gesture
    cur.set_gesture_active(True)
    y = cur.agent_move("u-free", 1_000_000, 2_000_000)
    assert y.applied is False and y.yielded is True and y.reason == "GESTURE_ACTIVE_YIELD"
    assert cur.get_entity("u-free").x_nm == 5_000_000

    # Float coordinate rejected strictly
    with pytest.raises(PresenceError, match="INVALID_SCHEMA"):
        cur.agent_move("u-free", 1.5, 2)  # type: ignore[arg-type]

    # Once gesture ends, move applies and Ctrl+Z restores exact integer nm
    cur.set_gesture_active(False)
    ok = cur.agent_move("u-free", 7_500_000, 8_500_000)
    assert ok.applied is True and cur.get_entity("u-free").x_nm == 7_500_000
    restored = cur.undo()
    assert restored is not None and restored.x_nm == 5_000_000 and restored.y_nm == 6_000_000


def test_m0_m3_authority_6_backends_fts5_cron_skill_tiers_and_rl(tmp_path: pathlib.Path) -> None:
    # M0-M3 authority modes
    assert evaluate_authority(AuthorityMode.M0_OFF, "read_inspect")["allowed"] is False
    assert evaluate_authority(AuthorityMode.M1_COPILOT, "read_inspect")["allowed"] is True
    assert evaluate_authority(AuthorityMode.M1_COPILOT, "route_unlocked")["pause_required"] is True
    assert evaluate_authority(AuthorityMode.M2_DIRECTOR, "route_unlocked")["allowed"] is True
    assert evaluate_authority(AuthorityMode.M2_DIRECTOR, "fab_release")["pause_required"] is True
    assert evaluate_authority(AuthorityMode.M3_AUTOPILOT, "fab_release")["allowed"] is True
    assert evaluate_authority(AuthorityMode.M3_AUTOPILOT, "git_push")["pause_required"] is True
    assert evaluate_authority(AuthorityMode.M3_AUTOPILOT, "unknown_action")["reason"] == "UNKNOWN_NOT_SAFE"

    # 6 Hermes compute backends + Remote SSH/Tailscale burst rules
    assert len(ALLOWED_COMPUTE_BACKENDS) == 6
    for be in ("local", "docker", "singularity", "daytona", "modal"):
        assert validate_remote_burst_config(backend=be)["ok"] is True
    assert validate_remote_burst_config(
        backend="ssh",
        host="gpu-lab.tail123.ts.net",
        user="eda",
        port=22,
        use_tailscale=True,
        ssh_key_path="~/.ssh/id_ed25519",
    )["remote_burst"] is True
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        validate_remote_burst_config(backend="ssh", host="bad host;rm", user="eda", ssh_key_path="k")
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        validate_remote_burst_config(backend="ssh", host="a.ts.net", user="eda", password_auth=True, ssh_key_path="k")
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        validate_remote_burst_config(backend="ssh", host="evil.com", user="eda", use_tailscale=True, ssh_key_path="k")

    # Cron & skill tier promotions
    assert validate_cron_schedule("0 2 * * *") == "0 2 * * *"
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        validate_cron_schedule("not a cron")
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        promote_skill_tier("L0_DRAFT", "L2_BENCH_PROVEN", bench_report_sha256="a" * 64)
    assert promote_skill_tier("L0_DRAFT", "L1_SOLVER_PASSED", solver_receipt_sha256="a" * 64) == "L1_SOLVER_PASSED"
    assert promote_skill_tier("L1_SOLVER_PASSED", "L2_BENCH_PROVEN", bench_report_sha256="b" * 64) == "L2_BENCH_PROVEN"

    # Real SQLite FTS5 partitioned memory (immutable_standards cannot be overwritten!)
    fts = BlackboardMemoryFTS(tmp_path / "memory.db")
    fts.add_entry("STD-IEC60664", "immutable_standards", "IEC 60664-1 Clearance", "altitude 5000m creepage 4.44mm")
    fts.add_entry("ADR-001", "project_adrs", "Buck Stackup", "4-layer In1.Cu solid GND plane")
    with pytest.raises(BlackboardError, match="KERNEL_LOCK_VIOLATION"):
        fts.add_entry("STD-IEC60664", "immutable_standards", "Overwrite", "forbidden")
    hits = fts.search("creepage", partition="immutable_standards")
    assert len(hits) == 1 and hits[0]["doc_id"] == "STD-IEC60664"
    # Mutable ADR updates cleanly
    fts.add_entry("ADR-001", "project_adrs", "Buck Stackup v2", "4-layer solid GND and 10uH inductor")
    assert "inductor" in fts.search("inductor", partition="project_adrs")[0]["body"]

    # Deterministic RL trajectory JSONL with secret redaction
    rl_path = tmp_path / "traj.jsonl"
    rec = append_rl_trajectory(
        rl_path,
        episode_id="ep-1",
        step=0,
        action="route token=sk-secret-999",
        reward=1.0,
        x_nm=31_000_000,
        y_nm=20_000_000,
        secret_to_redact="sk-secret-999",
    )
    assert "sk-secret-999" not in rec["action"] and "[REDACTED]" in rec["action"]
    assert len(rec["sha256"]) == 64
    with pytest.raises(BlackboardError, match="INVALID_SCHEMA"):
        append_rl_trajectory(rl_path, episode_id="ep-1", step=1, action="move", reward=0.0, x_nm=1.5, y_nm=0)  # type: ignore[arg-type]
