"""Phases 13-20 (M-ACT-27..34) verification: WCCA, Power Safety, EMC/Analog, DFMEA/FIT, AVL/CPL, ECO Diff, Overlays, and Red-Team."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (
    ROOT / "packages" / "symbolic-verifier" / "src",
    ROOT / "packages" / "dfm-dfa-safety" / "src",
    ROOT / "packages" / "vd-daemon" / "src",
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from acp_orchestrator import check_agent_role_capability  # noqa: E402
from avl_cpl import normalize_cpl_rotations, resolve_variant_bom  # noqa: E402
from eco_diff import compute_semantic_eco_diff, generate_bringup_runbook  # noqa: E402
from egress_guard import check_egress  # noqa: E402
from emc_analog_audit import EMC_44_RULES, compute_analog_precision_budget, evaluate_emc_44_rules  # noqa: E402
from physics_overlays import compute_physics_overlays, score_routing_physics  # noqa: E402
from power_safety import audit_esd_backpowering, audit_inrush_and_soa, audit_power_sequencing  # noqa: E402
from reliability_dru import compute_dfmea_rpn, estimate_arrhenius_fit, generate_kicad_dru_rules  # noqa: E402
from wcca_engine import run_wcca  # noqa: E402


def test_m_act_27_wcca_eva_rss_mc() -> None:
    res = run_wcca(
        lambda v: 0.8 * (1.0 + v["r_top"] / v["r_bot"]),
        [
            {"name": "r_top", "nominal": 31200.0, "tol_pct": 1.0, "tempco_ppm_c": 50.0},
            {"name": "r_bot", "nominal": 10000.0, "tol_pct": 1.0, "tempco_ppm_c": 50.0},
        ],
        spec_min=3.15,
        spec_max=3.45,
        delta_t_c=40.0,
        mc_trials=200,
    )
    assert res["nominal"] == pytest.approx(3.296)
    assert res["eva"]["passed"] is True
    assert res["rss"]["passed"] is True
    assert res["monte_carlo"]["passed"] is True
    assert res["monte_carlo"]["cpk"] >= 1.33


def test_m_act_28_power_sequencing_esd_inrush() -> None:
    seq_bad = audit_power_sequencing(
        [
            {"name": "VDD_3V3", "turn_on_ms": 0.0, "ramp_ms": 5.0},
            {"name": "VDD_1V8", "turn_on_ms": 2.0, "ramp_ms": 2.0, "depends_on": ["VDD_3V3"]},
        ]
    )
    assert seq_bad["passed"] is False
    assert seq_bad["violations"][0]["rule"] == "SEQUENCE_ORDER_VIOLATION"

    esd_bad = audit_esd_backpowering(
        [{"signal": "UART_TX", "driver_v": 3.3, "receiver_rail_off_v": 0.0, "series_ohm": 33.0}]
    )
    assert esd_bad["passed"] is False
    assert esd_bad["violations"][0]["rule"] == "ESD_CLAMP_BACKPOWER"

    inrush_bad = audit_inrush_and_soa(
        [{"name": "BUCK_IN", "c_bulk_uf": 470.0, "v_step_v": 24.0, "ramp_ms": 0.5, "soa_i_peak_a": 10.0}]
    )
    assert inrush_bad["passed"] is False
    assert inrush_bad["violations"][0]["rule"] == "INRUSH_EXCEEDS_SOA"


def test_m_act_29_emc_44_and_analog_precision() -> None:
    assert len(EMC_44_RULES) == 44
    checks = {r["id"]: True for r in EMC_44_RULES}
    assert evaluate_emc_44_rules(checks)["passed"] is True

    checks["EMC-02"] = False
    fail_emc = evaluate_emc_44_rules(checks)
    assert fail_emc["passed"] is False
    assert fail_emc["failed_ids"] == ["EMC-02"]

    budget = compute_analog_precision_budget(
        v_os_mv=0.05,
        i_bias_na=1.0,
        r_source_ohm=100.0,
        gain=1.0,
        r_noise_ohm=100.0,
        bandwidth_hz=1000.0,
        adc_vref_v=3.3,
        adc_bits=12,
    )
    assert budget["within_1_lsb"] is True


def test_m_act_30_dru_dfmea_arrhenius() -> None:
    dru = generate_kicad_dru_rules([{"name": "HV_MAINS", "netclass": "MAINS", "clearance_mm": 3.2, "creepage_mm": 6.4}])
    assert '(constraint clearance (min 3.200mm))' in dru
    assert '(constraint hole_clearance (min 3.200mm))' in dru

    dfmea = compute_dfmea_rpn([{"id": "FM-1", "failure_mode": "FB open", "severity": 8, "occurrence": 3, "detection": 5}])
    assert dfmea["max_rpn"] == 120
    assert dfmea["passed"] is False

    fit = estimate_arrhenius_fit(base_fit_per_1e9_h=12.0, t_use_c=55.0, t_stress_c=125.0)
    assert fit["acceleration_factor"] > 10.0
    assert fit["mtbf_hours"] > 0.0


def test_m_act_31_avl_variants_and_cpl_rotations() -> None:
    bom = [
        {
            "refdes": "R1",
            "mpn": "RC0603FR-0710KL",
            "lcsc_id": "C25804",
            "avl_alternates": [{"mpn": "ERJ-3EKF1002V", "lcsc_id": "C25805"}],
        },
        {"refdes": "J2", "mpn": "HDR_1X4", "lcsc_id": "C99999"},
    ]
    res = resolve_variant_bom(
        bom,
        {"R1": {"mpn": "ERJ-3EKF1002V", "lcsc_id": "C25805"}, "J2": {"dnp": True}},
        variant_name="IND_ALT",
    )
    assert res["populated_count"] == 1
    assert res["dnp_refs"] == ["J2"]

    with pytest.raises(ValueError, match="Unapproved variant MPN"):
        resolve_variant_bom(bom, {"R1": {"mpn": "FAKE_PART"}}, variant_name="BAD")

    cpl = normalize_cpl_rotations([{"refdes": "U1", "package": "QFN-16", "rot_mdeg": 270_000}], package_offsets_mdeg={"QFN-16": 180_000})
    assert cpl[0]["cpl_rot_mdeg"] == 90_000


def test_m_act_32_eco_diff_and_bringup_runbook() -> None:
    diff = compute_semantic_eco_diff(
        [{"refdes": "U1", "x_nm": 10_000_000, "y_nm": 10_000_000, "locked": False}],
        [
            {"refdes": "U1", "x_nm": 12_000_000, "y_nm": 10_000_000, "locked": True},
            {"refdes": "C9", "x_nm": 20_000_000, "y_nm": 20_000_000},
        ],
    )
    assert diff["has_changes"] is True
    assert diff["added"] == ["C9"]
    assert diff["moved"][0]["dx_nm"] == 2_000_000
    assert diff["lock_changes"][0]["after"] is True
    assert "<svg" in diff["svg_overlay"]

    runbook = generate_bringup_runbook([{"name": "3V3_SYS", "nominal_v": 3.3, "current_limit_a": 0.2}])
    assert runbook["rail_count"] == 1
    assert runbook["steps"][0]["expected_v_min"] == pytest.approx(3.135)


def test_m_act_33_physics_overlays_and_routing_priority() -> None:
    overlays = compute_physics_overlays(
        [{"id": "t1", "x1_nm": 0, "y1_nm": 0, "x2_nm": 20_000_000, "y2_nm": 0, "width_nm": 200_000, "current_a": 2.0}],
        [{"refdes": "U2", "x_nm": 10_000_000, "y_nm": 10_000_000, "power_diss_mw": 500.0}],
    )
    assert overlays["pi_overlay"][0]["ir_drop_mv"] > 0.0
    assert overlays["thermal_overlay"][0]["delta_t_c"] == pytest.approx(20.0)

    ranked = score_routing_physics(
        [
            {"name": "GPIO_LED", "signal_role": "generic"},
            {"name": "RF_ANT", "signal_role": "rf_50"},
            {"name": "SW_NODE", "signal_role": "switch_node"},
        ]
    )
    assert [r["name"] for r in ranked] == ["RF_ANT", "SW_NODE", "GPIO_LED"]


def test_m_act_34_mcp_acp_redteam_suite(monkeypatch: pytest.MonkeyPatch) -> None:
    err_res = check_agent_role_capability("datasheet_researcher", verb="pcb_route")
    assert err_res is not None
    assert err_res["error_code"] == "AGENT_CAPABILITY_DENIED"

    err_route = check_agent_role_capability("routing_agent", verb="gate8_signoff")
    assert err_route is not None
    assert err_route["error_code"] == "AGENT_CAPABILITY_DENIED"

    monkeypatch.setenv("NDA_AIRGAPPED", "1")
    with pytest.raises(PermissionError):
        check_egress("http://127.0.0.1.nip.io/exfil")
    with pytest.raises(PermissionError):
        check_egress("https://api.openai.com/v1/chat/completions")
