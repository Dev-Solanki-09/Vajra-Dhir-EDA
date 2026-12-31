"""Strict, zero-mock S7.03 tests: proposer-only KRT scorer + real FreeRouting 2.6.0 + real KiCad zone refill."""

from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.krt import (  # noqa: E402
    RouteProposal,
    probe_krt,
    run_freerouting_step_debug_and_refill,
    score_route_proposals,
)

PCB_FIXTURE = REPO_ROOT / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_pcb"


def test_probe_krt_is_honest_proposer_only() -> None:
    info = probe_krt(allow_path_fallback=False)
    assert info["mode"] == "proposer_only"
    if not info["available"]:
        assert info["error_code"] == "ENGINE_UNAVAILABLE"


def test_proposer_only_scorer_hard_rejects_shorts_and_locks() -> None:
    proposals = [
        # Shortest wirelength BUT shorted -> MUST BE REJECTED!
        RouteProposal("p_short", "krt", short_count=1, unconnected_count=0, locked_violations=0, total_length_nm=10_000_000, via_count=0),
        # Clean DRC BUT violates human lock -> MUST BE REJECTED!
        RouteProposal("p_lock", "krt", short_count=0, unconnected_count=0, locked_violations=1, total_length_nm=12_000_000, via_count=0),
        # Negative length poisoned input -> MUST BE REJECTED!
        RouteProposal("p_bad", "krt", short_count=0, unconnected_count=0, locked_violations=0, total_length_nm=-1, via_count=0),
        # Valid but leaves 1 unconnected -> loses to fully connected!
        RouteProposal("p_unconn", "freerouting", short_count=0, unconnected_count=1, locked_violations=0, total_length_nm=20_000_000, via_count=2),
        # Valid, 0 shorts, 0 unconnected, 6 vias
        RouteProposal("p_vias", "freerouting", short_count=0, unconnected_count=0, locked_violations=0, total_length_nm=30_000_000, via_count=6),
        # WINNER: valid, 0 shorts, 0 unconnected, 2 vias
        RouteProposal("p_win", "krt", short_count=0, unconnected_count=0, locked_violations=0, total_length_nm=32_000_000, via_count=2),
    ]
    winner, all_scored = score_route_proposals(proposals)
    assert winner is not None and winner.proposal_id == "p_win"
    reasons = {s.proposal_id: s.reject_reason for s in all_scored}
    assert reasons["p_short"] == "DRC_SHORT_REJECTED"
    assert reasons["p_lock"] == "KERNEL_LOCK_VIOLATION"
    assert reasons["p_bad"] == "INVALID_SCHEMA"
    assert reasons["p_win"] is None

    # When EVERY proposal is bad/shorted, returns None (never commits junk copper!)
    none_winner, _ = score_route_proposals(proposals[:3])
    assert none_winner is None


def test_real_freerouting_step_debug_and_kicad_zone_refill(tmp_path: pathlib.Path) -> None:
    assert PCB_FIXTURE.is_file(), f"Missing real PCB fixture: {PCB_FIXTURE}"
    result = run_freerouting_step_debug_and_refill(PCB_FIXTURE, tmp_path / "step_debug", max_passes=5, timeout_sec=120.0)
    assert result["ok"] is True
    assert result["zones_refilled"] is True
    assert len(result["step_artifacts"]["dsn_sha256"]) == 64
    assert len(result["step_artifacts"]["ses_sha256"]) == 64
    assert len(result["step_artifacts"]["routed_pcb_sha256"]) == 64
    assert result["freerouting_version"] in ("jar", "2.6.0") or "2.6" in str(result["freerouting_version"])
    assert result["drc_after_errors"] == 0
    assert result["drc_after_unconnected"] == 0
