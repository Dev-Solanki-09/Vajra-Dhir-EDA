"""Strict, zero-mock S7.02.b unit tests for thermal Arrhenius, Pre-EMC/ESD, 2^k WCCA & IPC rules."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from ee_rules.thermal_emc import (  # noqa: E402
    check_copper_balance,
    check_esd_connector_protection,
    check_iec60664_isolation,
    check_ipc7525_qfn_stencil,
    check_mlcc_flex_crack_risk,
    check_pre_emc_split_and_stitch,
    check_thermal_arrhenius,
    run_wcca_2k_corners,
)


def test_thermal_arrhenius_and_esd() -> None:
    assert [f.code for f in check_thermal_arrhenius("U1", 55.0, 2.0, 40.0)] == ["THERMAL_TJ_EXCEEDED"]
    assert [f.code for f in check_thermal_arrhenius("U2", 55.0, 1.0, 30.0)] == ["ARRHENIUS_LIFE_DEGRADED"]
    assert check_thermal_arrhenius("U3", 45.0, 0.5, 20.0) == []

    assert [f.code for f in check_esd_connector_protection("J1", False, None, 15.0)] == ["MISSING_ESD_TVS"]
    assert [f.code for f in check_esd_connector_protection("J2", True, 18.0, 15.0)] == ["TVS_CLAMP_MARGIN_FAIL"]
    assert check_esd_connector_protection("J3", True, 9.2, 15.0) == []
    assert check_esd_connector_protection("J_INT", False, None, 15.0, external_exposed=False) == []


def test_pre_emc_wcca_2k_dfm_and_iec60664() -> None:
    emc_bad = check_pre_emc_split_and_stitch("USB_DP", True, 12.0, 2.45e9, er_eff=4.0)
    assert {f.code for f in emc_bad} == {"SPLIT_PLANE_CROSSING", "STITCH_VIA_GAP_TOO_WIDE"}
    assert check_pre_emc_split_and_stitch("USB_DP", False, 2.5, 2.45e9, er_eff=4.0) == []

    # 2^3 = 8 corners for resistor feedback divider Vout = 0.8 * (1 + R1/R2)
    def vout(p: tuple[float, ...]) -> float:
        vref, r1, r2 = p
        return vref * (1.0 + r1 / r2)

    stats, bad_wcca = run_wcca_2k_corners("BUCK_VOUT", vout, [(0.8, 0.02), (31_250, 0.05), (10_000, 0.05)], 3.20, 3.40)
    assert stats["corners"] == 8.0
    assert [f.code for f in bad_wcca] == ["WCCA_CORNER_OUT_OF_SPEC"]

    _, ok_wcca = run_wcca_2k_corners("BUCK_VOUT", vout, [(0.8, 0.005), (31_250, 0.001), (10_000, 0.001)], 3.20, 3.40)
    assert ok_wcca == []

    assert [f.code for f in check_copper_balance(78.0, 42.0)] == ["COPPER_IMBALANCE_WARP"]
    assert check_copper_balance(55.0, 48.0) == []
    assert [f.code for f in check_mlcc_flex_crack_risk("C10", 1.2, True)] == ["MLCC_FLEX_CRACK_RISK"]
    assert check_mlcc_flex_crack_risk("C10", 1.2, False) == []
    assert [f.code for f in check_ipc7525_qfn_stencil("U4", 82.0)] == ["IPC7525_STENCIL_COVERAGE"]
    assert check_ipc7525_qfn_stencil("U4", 60.0) == []

    # IEC 60664-1 5000m (1.48x) + sub-minimum slot rejected
    iso_bad = check_iec60664_isolation(
        "PRI_SEC", 3.0, 4.0, 5000, slot_width_mm=0.9, direct_creepage_mm=4.0, detour_creepage_mm=9.0, required_creepage_mm=8.88
    )
    assert {f.code for f in iso_bad} == {"IEC60664_CLEARANCE_FAIL", "IEC60664_CREEPAGE_FAIL"}
    assert (
        check_iec60664_isolation(
            "PRI_SEC", 3.0, 4.44, 5000, slot_width_mm=1.0, direct_creepage_mm=4.0, detour_creepage_mm=9.0, required_creepage_mm=8.88
        )
        == []
    )
    with pytest.raises(ValueError):
        run_wcca_2k_corners("BAD", lambda _: 0.0, [], 0.0, 1.0)
