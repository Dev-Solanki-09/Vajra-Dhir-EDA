"""Strict, zero-mock S9.01 tests: 6 fab presets, DFM violations, IPC-2581 XML & vd-ci manifest."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.fab_pack import (  # noqa: E402
    REQUIRED_FABS,
    build_vd_ci_release_manifest,
    check_board_against_fab_preset,
    load_fab_presets,
    probe_fab_tools,
    validate_ipc2581_xml,
)


def test_six_fab_presets_and_dfm_enforcement() -> None:
    presets = load_fab_presets()
    assert set(presets.keys()) == set(REQUIRED_FABS)

    # Clean board passes every single fab preset
    for fid in REQUIRED_FABS:
        assert (
            check_board_against_fab_preset(
                fid,
                layers=4,
                min_trace_nm=150_000,
                min_space_nm=150_000,
                min_drill_nm=300_000,
                min_annular_ring_nm=150_000,
                min_mask_dam_nm=120_000,
            )
            == []
        )

    # Aggressive board fails OSH Park limits
    issues = check_board_against_fab_preset(
        "oshpark",
        layers=8,
        min_trace_nm=80_000,
        min_space_nm=80_000,
        min_drill_nm=150_000,
        min_annular_ring_nm=50_000,
        min_mask_dam_nm=50_000,
    )
    assert len(issues) == 6

    probes = probe_fab_tools(allow_path_fallback=False)
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"


def test_ipc2581_xml_and_vd_ci_manifest(tmp_path: pathlib.Path) -> None:
    ok = validate_ipc2581_xml("<IPC-2581><Content/><Ecad><CadData/></Ecad><Bom/></IPC-2581>")
    assert ok["valid"] is True and ok["missing_sections"] == []

    bad = validate_ipc2581_xml("<IPC-2581><Content/></IPC-2581>")
    assert bad["valid"] is False and "Bom" in bad["missing_sections"]

    with pytest.raises(AdapterError):
        validate_ipc2581_xml("<not-closed")

    (tmp_path / "top.gbr").write_text("G04 test*\nM02*\n", encoding="utf-8")
    (tmp_path / "drill.drl").write_text("M48\n%\nM30\n", encoding="utf-8")
    manifest = build_vd_ci_release_manifest(tmp_path)
    assert manifest["file_count"] == 2
    assert all(len(f["sha256"]) == 64 for f in manifest["files"])
