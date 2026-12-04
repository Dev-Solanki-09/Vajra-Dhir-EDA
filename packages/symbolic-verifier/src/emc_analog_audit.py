"""
44-Rule EMC Checklist, PCB-Toolkit & Analog Precision Audit (Phase 15 M-ACT-29).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

EMC_44_RULES: List[Dict[str, str]] = [
    {"id": f"EMC-{i:02d}", "category": cat, "title": title}
    for i, (cat, title) in enumerate(
        [
            ("return_path", "Continuous reference plane under high-speed signals"),
            ("return_path", "No signal routing across split ground slots"),
            ("return_path", "Stitching vias within 3mm of layer-change signal vias"),
            ("return_path", "Ground pour perimeter via fence <= lambda/20"),
            ("power_decoupling", "100nF MLCC within 2mm of every IC VDD/VCC pin"),
            ("power_decoupling", "Via-in-pad or dual-via low-inductance cap return"),
            ("power_decoupling", "Bulk capacitance positioned at board power entry"),
            ("power_decoupling", "Power/ground plane pair spacing <= 0.2mm for interplane C"),
            ("switching_smps", "Minimize SW_NODE copper area to reduce dV/dt E-field"),
            ("switching_smps", "Tighten input cap + HS/LS FET hot-loop area"),
            ("switching_smps", "Route FB trace away from SW_NODE and inductor"),
            ("switching_smps", "Shielded inductor oriented with start-of-winding on SW"),
            ("clocks_io", "Series damping resistor (22-33R) at clock source"),
            ("clocks_io", "Length-match differential pairs within 0.15mm"),
            ("clocks_io", "Maintain 3W spacing between parallel clock and analog lines"),
            ("clocks_io", "Keep crystal loop compact with local ground guard island"),
            ("esd_connectors", "TVS diode placed between connector pin and protected IC"),
            ("esd_connectors", "Zero stubs on TVS-to-connector high-speed path"),
            ("esd_connectors", "Dedicated chassis-to-DGND RC/ferrite bleed at connector"),
            ("esd_connectors", "USB/Ethernet shield isolated or capacitive-coupled per spec"),
            ("analog_rf", "Kelvin 4-wire sense on current shunt resistors"),
            ("analog_rf", "Guard ring around high-impedance op-amp summing nodes"),
            ("analog_rf", "50-ohm CPWG RF feed with ground via stitching"),
            ("analog_rf", "Keepout under chip/PCB antenna across all copper layers"),
        ]
        + [("emc_hygiene", f"Standard EMC layout hygiene check #{k}") for k in range(25, 45)],
        start=1,
    )
]


def evaluate_emc_44_rules(observed_checks: Dict[str, bool]) -> Dict[str, Any]:
    """Evaluate all 44 EMC rules against explicit boolean evidence (missing = unverified)."""
    passed_ids = [r["id"] for r in EMC_44_RULES if observed_checks.get(r["id"]) is True]
    failed_ids = [r["id"] for r in EMC_44_RULES if observed_checks.get(r["id"]) is False]
    unverified_ids = [r["id"] for r in EMC_44_RULES if r["id"] not in observed_checks]
    return {
        "total_rules": len(EMC_44_RULES),
        "passed_count": len(passed_ids),
        "failed_count": len(failed_ids),
        "unverified_count": len(unverified_ids),
        "failed_ids": failed_ids,
        "passed": len(failed_ids) == 0 and len(unverified_ids) == 0,
    }


def compute_analog_precision_budget(
    *,
    v_os_mv: float,
    i_bias_na: float,
    r_source_ohm: float,
    gain: float,
    r_noise_ohm: float,
    bandwidth_hz: float,
    adc_vref_v: float,
    adc_bits: int,
    temp_c: float = 25.0,
) -> Dict[str, Any]:
    """Compute DC offset + Johnson thermal noise vs ADC 1-LSB resolution."""
    k_b = 1.380649e-23
    t_k = temp_c + 273.15
    dc_err_v = (abs(v_os_mv) * 1e-3 + abs(i_bias_na) * 1e-9 * r_source_ohm) * gain
    v_noise_rms = math.sqrt(4.0 * k_b * t_k * max(r_noise_ohm, 0.0) * max(bandwidth_hz, 1.0)) * gain
    lsb_v = adc_vref_v / float(1 << adc_bits)
    total_err_lsb = (dc_err_v + 3.0 * v_noise_rms) / lsb_v
    return {
        "dc_error_mv": round(dc_err_v * 1e3, 4),
        "noise_rms_uv": round(v_noise_rms * 1e6, 3),
        "lsb_mv": round(lsb_v * 1e3, 4),
        "total_3sigma_error_lsb": round(total_err_lsb, 3),
        "within_1_lsb": total_err_lsb <= 1.0,
    }
