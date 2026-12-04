"""
3D Creepage/Slot .kicad_dru Generator, SPICE DFMEA & Arrhenius/FIT (Phase 16 M-ACT-30).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List


def generate_kicad_dru_rules(netclass_rules: List[Dict[str, Any]]) -> str:
    """Emit KiCad 10 `.kicad_dru` custom design rules for HV clearance & milled slots."""
    lines = ["(version 1)"]
    for rule in netclass_rules:
        name = str(rule["name"])
        nc = str(rule["netclass"])
        clr_mm = float(rule["clearance_mm"])
        creep_mm = float(rule.get("creepage_mm", clr_mm))
        slot_mm = float(rule.get("slot_width_mm", 1.2))
        lines.extend(
            [
                f'(rule "{name}_clearance"',
                f'  (condition "A.NetClass == \'{nc}\' || B.NetClass == \'{nc}\'")',
                f"  (constraint clearance (min {clr_mm:.3f}mm))",
                ")",
                f'(rule "{name}_creepage_slot"',
                f'  (condition "A.NetClass == \'{nc}\' && B.hasLayer(\'Edge.Cuts\')")',
                f"  (constraint hole_clearance (min {max(creep_mm * 0.5, slot_mm):.3f}mm))",
                ")",
            ]
        )
    return "\n".join(lines) + "\n"


def compute_dfmea_rpn(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute Risk Priority Number (RPN = Severity * Occurrence * Detection) for SPICE DFMEA."""
    scored: List[Dict[str, Any]] = []
    max_rpn = 0
    for it in items:
        s = max(1, min(10, int(it["severity"])))
        o = max(1, min(10, int(it["occurrence"])))
        d = max(1, min(10, int(it["detection"])))
        rpn = s * o * d
        max_rpn = max(max_rpn, rpn)
        scored.append({"id": str(it["id"]), "failure_mode": str(it["failure_mode"]), "rpn": rpn, "action_required": rpn >= 100})
    return {"items": scored, "max_rpn": max_rpn, "passed": max_rpn < 100}


def estimate_arrhenius_fit(
    *,
    base_fit_per_1e9_h: float,
    t_use_c: float,
    t_stress_c: float,
    ea_ev: float = 0.7,
) -> Dict[str, float]:
    """Compute Arrhenius acceleration factor and temperature-derated FIT / MTBF."""
    k_b_ev = 8.617333262e-5
    t_use_k = t_use_c + 273.15
    t_stress_k = t_stress_c + 273.15
    af = math.exp((ea_ev / k_b_ev) * ((1.0 / t_use_k) - (1.0 / t_stress_k)))
    effective_fit = max(base_fit_per_1e9_h * max(af, 0.01), 0.1)
    mtbf_hours = 1e9 / effective_fit
    return {
        "acceleration_factor": round(af, 4),
        "effective_fit": round(effective_fit, 3),
        "mtbf_hours": round(mtbf_hours, 1),
    }
