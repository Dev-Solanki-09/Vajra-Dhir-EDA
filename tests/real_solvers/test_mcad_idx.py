"""Strict, zero-mock S8.03.a tests: MCAD isolation probes, RSS 0.292mm near-miss & ProSTEP IDX."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.mcad_idx import (  # noqa: E402
    build_prostep_idx_xml,
    evaluate_rss_clash_clearance,
    parse_and_diff_prostep_idx,
    probe_mcad_engines,
)


def test_mcad_probes_rss_clash_and_prostep_idx_roundtrip() -> None:
    probes = probe_mcad_engines()
    assert set(probes.keys()) == {"py312_cad", "freecad"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"

    # 0.05 mm near-miss caught!
    near = evaluate_rss_clash_clearance(0.25, [0.15, 0.13])
    assert near["status"] == "NEAR_MISS" and near["passed"] is False
    assert near["worst_case_gap_mm"] == pytest.approx(0.0515, abs=0.005)

    # Hard clash caught
    assert evaluate_rss_clash_clearance(0.10, [0.15, 0.10])["status"] == "CLASH"

    # Clean margin >= 0.292 mm passes
    assert evaluate_rss_clash_clearance(0.60, [0.15, 0.12])["passed"] is True

    # Real ProSTEP IDX XML round-trip catches 0.8 mm cutout shift
    base_xml = build_prostep_idx_xml("BuckMCU", 65.0, 56.0, 1.6, [{"x_mm": 10.0, "y_mm": 10.0, "diameter_mm": 3.2}])
    shifted_xml = build_prostep_idx_xml("BuckMCU", 65.0, 56.0, 1.6, [{"x_mm": 10.8, "y_mm": 10.0, "diameter_mm": 3.2}])
    assert parse_and_diff_prostep_idx(base_xml, base_xml)["passed"] is True
    diff = parse_and_diff_prostep_idx(base_xml, shifted_xml, max_cutout_shift_mm=0.25)
    assert diff["passed"] is False
    assert diff["drifted_cutouts"][0]["shift_mm"] == pytest.approx(0.8, abs=1e-4)
