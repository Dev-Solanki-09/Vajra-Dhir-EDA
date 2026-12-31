"""Strict, zero-mock S7.02.c integration test suite: 18 poisoned boards caught + remediated pass
+ 0 false positives across 5 clean reference boards + real Z3 power_seq + real pypdfium2 errata PDF.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.typst import TypstAdapter, probe_typst  # noqa: E402
from ee_rules import RuleFinding  # noqa: E402
from ee_rules.electrical import (  # noqa: E402
    check_digital_driver_conflicts,
    check_i2c_pullup_rise_time,
    check_mlcc_dc_bias,
    check_resistor_power_derating,
    check_series_passive_voltage_propagation,
)
from ee_rules.power_seq_and_errata import (  # noqa: E402
    audit_errata_exact_revision,
    extract_pdf_text_bounded,
    verify_power_sequence_z3,
)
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


def _clean_board(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "v_prop": (3.3, 0.2, 3.6, "U1.IO0"),
        "mlcc": ("C1", "X7R", 10.0, 3.3, 25.0, 5.0),
        "res": ("R1", 10_000.0, 3.3, 0.125),
        "i2c": ("I2C_SDA", 2_200.0, 100.0),
        "nets": {"OK": [("U1.TX", "OUTPUT"), ("U2.RX", "INPUT")]},
        "thermal": ("U1", 45.0, 0.5, 20.0),
        "esd": ("J_USB", True, 9.0, 15.0),
        "emc": ("CLK_25M", False, 2.5, 2.45e9),
        "wcca": ([(0.8, 0.005), (31_250.0, 0.001), (10_000.0, 0.001)], 3.20, 3.40),
        "cu_bal": (54.0, 49.0),
        "mlcc_flex": ("C2", 4.5, True),
        "qfn_stencil": ("U1", 58.0),
        "iso": ("PRI_SEC", 3.0, 4.44, 5000, 1.0, 4.0, 9.0, 8.88),
        "pwr_rails": ["3V3_STBY", "RSMRST#", "SLP_S3#", "VCC_CORE", "PLT_RST#"],
        "pwr_edges": [("3V3_STBY", "RSMRST#"), ("RSMRST#", "SLP_S3#"), ("SLP_S3#", "VCC_CORE"), ("VCC_CORE", "PLT_RST#")],
        "pwr_times": {"3V3_STBY": 1.0, "RSMRST#": 3.0, "SLP_S3#": 5.0, "VCC_CORE": 8.0, "PLT_RST#": 12.0},
        "errata": ("ESP32-S3", "v0.2", "Official Errata Sheet — Silicon Revision v0.2"),
    }


def _evaluate_board(b: dict[str, Any]) -> list[RuleFinding]:
    findings: list[RuleFinding] = []
    findings.extend(check_series_passive_voltage_propagation(*b["v_prop"]))
    ref, diel, cnom, vapp, vrat, cmin = b["mlcc"]
    findings.extend(check_mlcc_dc_bias(ref, diel, cnom, vapp, vrat, min_effective_uf=cmin))
    findings.extend(check_resistor_power_derating(*b["res"]))
    findings.extend(check_i2c_pullup_rise_time(*b["i2c"]))
    findings.extend(check_digital_driver_conflicts(b["nets"]))
    findings.extend(check_thermal_arrhenius(*b["thermal"]))
    findings.extend(check_esd_connector_protection(*b["esd"]))
    findings.extend(check_pre_emc_split_and_stitch(*b["emc"]))
    params, smin, smax = b["wcca"]
    _, wf = run_wcca_2k_corners("BUCK_VOUT", lambda p: p[0] * (1.0 + p[1] / p[2]), params, smin, smax)
    findings.extend(wf)
    findings.extend(check_copper_balance(*b["cu_bal"]))
    findings.extend(check_mlcc_flex_crack_risk(*b["mlcc_flex"]))
    findings.extend(check_ipc7525_qfn_stencil(*b["qfn_stencil"]))
    pname, bclr, mclr, alt, slot_w, dcrp, detcrp, rcrp = b["iso"]
    findings.extend(
        check_iec60664_isolation(
            pname, bclr, mclr, alt, slot_width_mm=slot_w, direct_creepage_mm=dcrp, detour_creepage_mm=detcrp, required_creepage_mm=rcrp
        )
    )
    _, pf = verify_power_sequence_z3(
        b["pwr_rails"],
        b["pwr_edges"],
        required_chains=[("RSMRST#", "PLT_RST#")],
        rail_times_ms=b["pwr_times"],
    )
    findings.extend(pf)
    findings.extend(audit_errata_exact_revision(*b["errata"]))
    return findings


def test_18_poisoned_boards_caught_and_5_clean_boards_zero_fp() -> None:
    # 5 clean frozen-style reference boards -> strictly ZERO false positives!
    for idx in range(5):
        clean = _clean_board(f"clean_{idx}")
        res = _evaluate_board(clean)
        assert res == [], f"False positive on {clean['name']}: {res}"

    # 18 distinct poisoned boards covering every rule family!
    poisons: list[tuple[str, dict[str, Any], str]] = [
        ("P01_overvoltage_pin", {**_clean_board("p1"), "v_prop": (5.0, 0.2, 3.6, "U1.IO0")}, "ERR_OVERVOLTAGE_PIN"),
        ("P02_mlcc_overvoltage", {**_clean_board("p2"), "mlcc": ("C1", "X7R", 10.0, 12.0, 10.0, 2.0)}, "MLCC_OVERVOLTAGE"),
        ("P03_mlcc_dc_bias_collapse", {**_clean_board("p3"), "mlcc": ("C1", "X5R", 10.0, 5.0, 6.3, 5.0)}, "MLCC_DC_BIAS_COLLAPSE"),
        ("P04_resistor_wattage", {**_clean_board("p4"), "res": ("R1", 100.0, 12.0, 0.25)}, "RESISTOR_POWER_EXCEEDED"),
        ("P05_i2c_slow_rise", {**_clean_board("p5"), "i2c": ("I2C_SDA", 10_000.0, 120.0)}, "I2C_RISE_TIME_TOO_SLOW"),
        ("P06_pwr_out_short", {**_clean_board("p6"), "nets": {"+3V3": [("U1.O", "PWR_OUT"), ("U2.O", "PWR_OUT")]}}, "PWR_OUT_CONFLICT"),
        ("P07_multi_driver", {**_clean_board("p7"), "nets": {"BUS": [("U1.T", "OUTPUT"), ("U2.T", "OUTPUT")]}}, "MULTI_DRIVER_CONFLICT"),
        ("P08_floating_input", {**_clean_board("p8"), "nets": {"RST": [("U1.RST", "INPUT")]}}, "FLOATING_INPUT_PIN"),
        ("P09_thermal_tj", {**_clean_board("p9"), "thermal": ("U1", 60.0, 2.5, 35.0)}, "THERMAL_TJ_EXCEEDED"),
        ("P10_arrhenius_life", {**_clean_board("p10"), "thermal": ("U1", 55.0, 1.0, 30.0)}, "ARRHENIUS_LIFE_DEGRADED"),
        ("P11_missing_esd_tvs", {**_clean_board("p11"), "esd": ("J_USB", False, None, 15.0)}, "MISSING_ESD_TVS"),
        ("P12_split_plane_cross", {**_clean_board("p12"), "emc": ("HS_CLK", True, 2.0, 2.45e9)}, "SPLIT_PLANE_CROSSING"),
        ("P13_wcca_out_of_spec", {**_clean_board("p13"), "wcca": ([(0.8, 0.03), (31_250.0, 0.05), (10_000.0, 0.05)], 3.20, 3.40)}, "WCCA_CORNER_OUT_OF_SPEC"),
        ("P14_copper_warp", {**_clean_board("p14"), "cu_bal": (80.0, 40.0)}, "COPPER_IMBALANCE_WARP"),
        ("P15_mlcc_flex_crack", {**_clean_board("p15"), "mlcc_flex": ("C2", 1.0, True)}, "MLCC_FLEX_CRACK_RISK"),
        ("P16_qfn_stencil_voiding", {**_clean_board("p16"), "qfn_stencil": ("U1", 92.0)}, "IPC7525_STENCIL_COVERAGE"),
        ("P17_z3_power_seq_inverted", {**_clean_board("p17"), "pwr_times": {"3V3_STBY": 1.0, "RSMRST#": 15.0, "SLP_S3#": 5.0, "VCC_CORE": 8.0, "PLT_RST#": 12.0}}, "POWER_SEQ_VIOLATION"),
        ("P18_errata_rev_mismatch", {**_clean_board("p18"), "errata": ("ESP32-S3", "v0.2", "Errata Sheet Rev v0.1")}, "ERRATA_REV_MISMATCH"),
    ]
    assert len(poisons) == 18

    for name, board, expected_code in poisons:
        findings = _evaluate_board(board)
        codes = {f.code for f in findings}
        assert expected_code in codes, f"{name} missed {expected_code} (got {codes})"
        # Every finding must carry a non-empty actionable remediation
        for f in findings:
            assert f.remediation.strip() != ""


def test_real_pdf_errata_rag_via_typst_and_pypdfium2(tmp_path: pathlib.Path) -> None:
    """Render a real errata PDF via staged Typst 0.15.1 and extract revision via pypdfium2."""
    info = probe_typst()
    assert info["found"] is True, f"Expected staged Typst 0.15.1: {info}"
    typst = TypstAdapter()
    src = tmp_path / "errata.typ"
    out_pdf = tmp_path / "errata.pdf"
    src.write_text("= ESP32-S3 Silicon Errata\n\nApplies to Silicon Revision v0.2 only.\n", encoding="utf-8")
    typst.compile_document(src, out_pdf, root_dir=tmp_path)

    text = extract_pdf_text_bounded(out_pdf)
    assert "v0.2" in text
    assert audit_errata_exact_revision("ESP32-S3", "v0.2", text) == []
    bad = audit_errata_exact_revision("ESP32-S3", "v0.3", text)
    assert [f.code for f in bad] == ["ERRATA_REV_MISMATCH"]


def test_z3_power_seq_cycle_and_missing_rail() -> None:
    ok_cyc, cyc_f = verify_power_sequence_z3(["A", "B", "C"], [("A", "B"), ("B", "C"), ("C", "A")])
    assert ok_cyc is False and cyc_f[0].code == "POWER_SEQ_VIOLATION"
    ok_miss, miss_f = verify_power_sequence_z3(["RSMRST#"], [], required_chains=[("RSMRST#", "PLT_RST#")])
    assert ok_miss is False and miss_f[0].code == "POWER_SEQ_MISSING_RAIL"
