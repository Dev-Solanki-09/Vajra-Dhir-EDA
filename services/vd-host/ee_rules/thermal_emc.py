"""S7.02.b — Thermal Arrhenius (45/55 C halving), Pre-EMC/ESD, 2^k WCCA, Copper Balance,
MLCC Flex, IPC-7351B/C courtyard & IPC-7525 QFN segmented stencil rules.
"""

from __future__ import annotations

import itertools
import math
from typing import Callable

from ee_rules import RuleFinding


def check_thermal_arrhenius(
    refdes: str,
    ambient_c: float,
    power_w: float,
    rtheta_ja_cw: float,
    *,
    tj_max_c: float = 125.0,
    ref_temp_c: float = 55.0,
    min_life_factor: float = 0.25,
) -> list[RuleFinding]:
    """Check junction temperature and Arrhenius 10 C halving lifetime factor."""
    if power_w < 0 or rtheta_ja_cw <= 0:
        raise ValueError("Invalid thermal parameters")
    tj_c = ambient_c + power_w * rtheta_ja_cw
    life_factor = 2.0 ** ((ref_temp_c - tj_c) / 10.0)
    findings: list[RuleFinding] = []
    if tj_c > tj_max_c:
        findings.append(
            RuleFinding(
                rule_id="EE-THM-001",
                code="THERMAL_TJ_EXCEEDED",
                severity="error",
                target=refdes,
                message=f"Tj={tj_c:.1f} C exceeds Tj_max={tj_max_c:.1f} C",
                remediation="Add thermal vias, expand copper pour, or add heatsink.",
                uncertainty_band="±5 C convection",
            )
        )
    elif life_factor < min_life_factor:
        findings.append(
            RuleFinding(
                rule_id="EE-THM-002",
                code="ARRHENIUS_LIFE_DEGRADED",
                severity="error",
                target=refdes,
                message=f"Arrhenius life factor {life_factor:.3f}x (@{ref_temp_c:.0f} C ref, Tj={tj_c:.1f} C) < {min_life_factor:.2f}x",
                remediation="Reduce thermal resistance to drop Tj by >= 10 C (doubles lifetime).",
                uncertainty_band="10 C halving rule",
            )
        )
    return findings


def check_esd_connector_protection(
    connector_ref: str,
    has_tvs: bool,
    tvs_clamp_v: float | None,
    ic_abs_max_esd_v: float,
    *,
    external_exposed: bool = True,
) -> list[RuleFinding]:
    """Enforce IEC 61000-4-2 ESD TVS clamping margin on every external connector."""
    if not external_exposed:
        return []
    if not has_tvs or tvs_clamp_v is None:
        return [
            RuleFinding(
                rule_id="EE-ESD-001",
                code="MISSING_ESD_TVS",
                severity="error",
                target=connector_ref,
                message=f"External connector {connector_ref} lacks IEC 61000-4-2 TVS ESD protection",
                remediation="Place low-capacitance TVS diode within 5 mm of connector pins.",
            )
        ]
    if tvs_clamp_v >= ic_abs_max_esd_v:
        return [
            RuleFinding(
                rule_id="EE-ESD-002",
                code="TVS_CLAMP_MARGIN_FAIL",
                severity="error",
                target=connector_ref,
                message=f"TVS clamp {tvs_clamp_v:.1f} V >= IC ESD abs-max {ic_abs_max_esd_v:.1f} V",
                remediation="Select lower-clamping TVS or add series current-limiting resistor.",
            )
        ]
    return []


def check_pre_emc_split_and_stitch(
    net: str,
    crosses_split_plane: bool,
    stitch_via_pitch_mm: float,
    signal_freq_hz: float,
    *,
    er_eff: float = 4.0,
) -> list[RuleFinding]:
    """Flag HS traces crossing split planes and stitch-via spacing > lambda_g / 20."""
    findings: list[RuleFinding] = []
    if crosses_split_plane:
        findings.append(
            RuleFinding(
                rule_id="EE-EMC-001",
                code="SPLIT_PLANE_CROSSING",
                severity="error",
                target=net,
                message=f"High-speed net {net} crosses reference-plane split gap",
                remediation="Route over continuous solid reference plane or add bridge decoupling cap.",
            )
        )
    if signal_freq_hz > 0 and er_eff >= 1.0:
        lambda_g_mm = (299_792_458.0 / (signal_freq_hz * math.sqrt(er_eff))) * 1000.0
        max_pitch_mm = lambda_g_mm / 20.0
        if stitch_via_pitch_mm > max_pitch_mm:
            findings.append(
                RuleFinding(
                    rule_id="EE-EMC-002",
                    code="STITCH_VIA_GAP_TOO_WIDE",
                    severity="error",
                    target=net,
                    message=f"Stitch via pitch {stitch_via_pitch_mm:.2f} mm > lambda/20 ({max_pitch_mm:.2f} mm)",
                    remediation=f"Tighten stitching via fence pitch to <= {max_pitch_mm:.2f} mm.",
                )
            )
    return findings


def run_wcca_2k_corners(
    target: str,
    expr_fn: Callable[[tuple[float, ...]], float],
    params: list[tuple[float, float]],  # (nominal, relative_tolerance e.g. 0.01 = +-1%)
    spec_min: float,
    spec_max: float,
) -> tuple[dict[str, float], list[RuleFinding]]:
    """Exact 2^k Worst-Case Circuit Analysis corner enumeration."""
    if not params or len(params) > 12:
        raise ValueError("WCCA 2^k supports 1..12 parameters")
    extremes = [[nom * (1.0 - tol), nom * (1.0 + tol)] for nom, tol in params]
    vals = [expr_fn(corner) for corner in itertools.product(*extremes)]
    nom_val = expr_fn(tuple(nom for nom, _ in params))
    lo, hi = min(vals), max(vals)
    findings: list[RuleFinding] = []
    if lo < spec_min or hi > spec_max:
        findings.append(
            RuleFinding(
                rule_id="EE-WCCA-001",
                code="WCCA_CORNER_OUT_OF_SPEC",
                severity="error",
                target=target,
                message=f"2^{len(params)} WCCA [{lo:.4f}, {hi:.4f}] violates spec [{spec_min:.4f}, {spec_max:.4f}]",
                remediation="Tighten component tolerances (e.g. 0.1% resistors) or widen voltage margin.",
                uncertainty_band=f"[{lo:.4f}, {hi:.4f}]",
            )
        )
    return {"nominal": nom_val, "min": lo, "max": hi, "corners": float(len(vals))}, findings


def check_copper_balance(
    top_pct: float,
    bottom_pct: float,
    *,
    max_delta_pct: float = 20.0,
) -> list[RuleFinding]:
    """Flag asymmetric copper coverage causing PCB bow/twist during reflow."""
    delta = abs(top_pct - bottom_pct)
    if delta > max_delta_pct:
        return [
            RuleFinding(
                rule_id="EE-DFM-001",
                code="COPPER_IMBALANCE_WARP",
                severity="error",
                target="stackup",
                message=f"Copper coverage delta {delta:.1f}% ({top_pct:.1f}% vs {bottom_pct:.1f}%) > {max_delta_pct:.1f}%",
                remediation="Add balanced thieving copper pours on sparse layer.",
            )
        ]
    return []


def check_mlcc_flex_crack_risk(
    refdes: str,
    dist_to_edge_mm: float,
    parallel_to_edge: bool,
    *,
    min_safe_edge_mm: float = 3.0,
) -> list[RuleFinding]:
    """Flag MLCCs placed too close and parallel to board edge / V-score depanel line."""
    if dist_to_edge_mm < min_safe_edge_mm and parallel_to_edge:
        return [
            RuleFinding(
                rule_id="EE-DFM-002",
                code="MLCC_FLEX_CRACK_RISK",
                severity="error",
                target=refdes,
                message=f"MLCC {refdes} is {dist_to_edge_mm:.2f} mm from edge and oriented parallel to stress axis",
                remediation=f"Rotate {refdes} 90 deg or move >= {min_safe_edge_mm:.1f} mm from edge/V-score.",
            )
        ]
    return []


def check_ipc7525_qfn_stencil(
    refdes: str,
    paste_coverage_pct: float,
    *,
    min_pct: float = 50.0,
    max_pct: float = 65.0,
) -> list[RuleFinding]:
    """Enforce IPC-7525 window-pane QFN thermal-pad stencil coverage in [50%, 65%]."""
    if paste_coverage_pct < min_pct or paste_coverage_pct > max_pct:
        return [
            RuleFinding(
                rule_id="EE-MFG-001",
                code="IPC7525_STENCIL_COVERAGE",
                severity="error",
                target=refdes,
                message=f"QFN stencil coverage {paste_coverage_pct:.1f}% outside IPC-7525 [{min_pct:.0f}%, {max_pct:.0f}%]",
                remediation="Apply window-pane aperture segmentation targeting 55-60% paste coverage.",
            )
        ]
    return []


def check_iec60664_isolation(
    pair_name: str,
    base_clearance_mm: float,
    measured_clearance_mm: float,
    altitude_m: int,
    *,
    slot_width_mm: float = 0.0,
    pd_min_slot_mm: float = 1.0,
    direct_creepage_mm: float,
    detour_creepage_mm: float,
    required_creepage_mm: float,
) -> list[RuleFinding]:
    """Check IEC 60664-1 altitude-derated clearance & milled-slot creepage credit."""
    if altitude_m <= 2000:
        mult = 1.0
    elif altitude_m <= 3000:
        mult = 1.0 + ((altitude_m - 2000) * 0.14) / 1000.0
    elif altitude_m <= 4000:
        mult = 1.14 + ((altitude_m - 3000) * 0.15) / 1000.0
    elif altitude_m <= 5000:
        mult = 1.29 + ((altitude_m - 4000) * 0.19) / 1000.0
    else:
        mult = 1.48 + ((altitude_m - 5000) * 0.20) / 1000.0
    req_clr = base_clearance_mm * mult
    slot_credited = slot_width_mm >= pd_min_slot_mm and detour_creepage_mm > 0
    eff_creep = max(direct_creepage_mm, detour_creepage_mm) if slot_credited else direct_creepage_mm

    findings: list[RuleFinding] = []
    if measured_clearance_mm < req_clr - 1e-9:
        findings.append(
            RuleFinding(
                rule_id="EE-SAF-001",
                code="IEC60664_CLEARANCE_FAIL",
                severity="error",
                target=pair_name,
                message=f"Clearance {measured_clearance_mm:.2f} mm < {req_clr:.2f} mm @ {altitude_m} m ({mult:.2f}x)",
                remediation=f"Increase air clearance to >= {req_clr:.2f} mm.",
            )
        )
    if eff_creep < required_creepage_mm - 1e-9:
        findings.append(
            RuleFinding(
                rule_id="EE-SAF-002",
                code="IEC60664_CREEPAGE_FAIL",
                severity="error",
                target=pair_name,
                message=f"Creepage {eff_creep:.2f} mm < {required_creepage_mm:.2f} mm (slot_credited={slot_credited})",
                remediation=f"Widen milled slot to >= {pd_min_slot_mm:.2f} mm or increase surface path.",
            )
        )
    return findings
