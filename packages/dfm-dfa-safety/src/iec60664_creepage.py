"""
IEC 60664-1 Surface Creepage Distance Calculator (Basic / Supplementary / Reinforced).

Kept strictly distinct from IPC-2221B air clearance (`ipc2221_clearance.py`) because
surface creepage depends on RMS working voltage, Pollution Degree (PD1..PD3),
and Comparative Tracking Index Material Group (I, II, IIIa/IIIb), not peak clearance alone.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

# IEC 60664-1 Table F.4 excerpt: RMS working voltage (V) -> basic insulation minimum creepage in mm
# Keys: (v_rms_max, {pollution_degree: {material_group: mm}})
_IEC_60664_1_BASIC_MM: List[Tuple[float, Dict[int, Dict[str, float]]]] = [
    (50.0,  {1: {"I": 0.04, "II": 0.04, "IIIA": 0.04, "IIIB": 0.04}, 2: {"I": 0.60, "II": 0.85, "IIIA": 1.20, "IIIB": 1.20}, 3: {"I": 1.50, "II": 1.70, "IIIA": 1.90, "IIIB": 1.90}}),
    (100.0, {1: {"I": 0.10, "II": 0.10, "IIIA": 0.10, "IIIB": 0.10}, 2: {"I": 0.70, "II": 1.00, "IIIA": 1.40, "IIIB": 1.40}, 3: {"I": 1.80, "II": 2.00, "IIIA": 2.20, "IIIB": 2.20}}),
    (125.0, {1: {"I": 0.12, "II": 0.12, "IIIA": 0.12, "IIIB": 0.12}, 2: {"I": 0.75, "II": 1.05, "IIIA": 1.50, "IIIB": 1.50}, 3: {"I": 1.90, "II": 2.10, "IIIA": 2.40, "IIIB": 2.40}}),
    (160.0, {1: {"I": 0.16, "II": 0.16, "IIIA": 0.16, "IIIB": 0.16}, 2: {"I": 0.80, "II": 1.10, "IIIA": 1.60, "IIIB": 1.60}, 3: {"I": 2.00, "II": 2.20, "IIIA": 2.50, "IIIB": 2.50}}),
    (200.0, {1: {"I": 0.25, "II": 0.25, "IIIA": 0.25, "IIIB": 0.25}, 2: {"I": 1.00, "II": 1.40, "IIIA": 2.00, "IIIB": 2.00}, 3: {"I": 2.50, "II": 2.80, "IIIA": 3.20, "IIIB": 3.20}}),
    (250.0, {1: {"I": 0.56, "II": 0.56, "IIIA": 0.56, "IIIB": 0.56}, 2: {"I": 1.25, "II": 1.80, "IIIA": 2.50, "IIIB": 2.50}, 3: {"I": 3.20, "II": 3.60, "IIIA": 4.00, "IIIB": 4.00}}),
    (320.0, {1: {"I": 0.75, "II": 0.75, "IIIA": 0.75, "IIIB": 0.75}, 2: {"I": 1.60, "II": 2.20, "IIIA": 3.20, "IIIB": 3.20}, 3: {"I": 4.00, "II": 4.50, "IIIA": 5.00, "IIIB": 5.00}}),
    (400.0, {1: {"I": 1.00, "II": 1.00, "IIIA": 1.00, "IIIB": 1.00}, 2: {"I": 2.00, "II": 2.80, "IIIA": 4.00, "IIIB": 4.00}, 3: {"I": 5.00, "II": 5.60, "IIIA": 6.30, "IIIB": 6.30}}),
    (500.0, {1: {"I": 1.30, "II": 1.30, "IIIA": 1.30, "IIIB": 1.30}, 2: {"I": 2.50, "II": 3.60, "IIIA": 5.00, "IIIB": 5.00}, 3: {"I": 6.30, "II": 7.10, "IIIA": 8.00, "IIIB": 8.00}}),
    (630.0, {1: {"I": 1.80, "II": 1.80, "IIIA": 1.80, "IIIB": 1.80}, 2: {"I": 3.20, "II": 4.50, "IIIA": 6.30, "IIIB": 6.30}, 3: {"I": 8.00, "II": 9.00, "IIIA": 10.0, "IIIB": 10.0}}),
]


def get_required_creepage_nm(
    voltage_rms_v: float,
    *,
    pollution_degree: int = 2,
    material_group: str = "IIIA",
    reinforced: bool = False,
) -> int:
    """
    Returns minimum PCB surface creepage distance in nanometers per IEC 60664-1.
    Fails closed on invalid inputs or voltage > 630 Vrms unless extended table supplied.
    """
    v_rms = float(voltage_rms_v)
    if not math.isfinite(v_rms) or v_rms < 0.0:
        raise ValueError(f"Invalid voltage_rms_v={voltage_rms_v!r}")
    if pollution_degree not in (1, 2, 3):
        raise ValueError(f"Unsupported pollution_degree={pollution_degree}; expected 1, 2, or 3")
    mg = str(material_group).strip().upper()
    if mg not in ("I", "II", "IIIA", "IIIB"):
        raise ValueError(f"Unsupported material_group={material_group!r}; expected I, II, IIIA, IIIB")

    mult = 2 if reinforced else 1
    for v_max, pd_map in _IEC_60664_1_BASIC_MM:
        if v_rms <= v_max:
            base_mm = pd_map[pollution_degree][mg]
            return int(round(base_mm * mult * 1_000_000))

    raise ValueError(
        f"Voltage {v_rms} Vrms exceeds 630 Vrms IEC 60664-1 Table F.4 lookup range; supply high-voltage insulation rule explicitly"
    )


def verify_surface_creepage(
    actual_creepage_nm: int,
    voltage_rms_v: float,
    *,
    pollution_degree: int = 2,
    material_group: str = "IIIA",
    reinforced: bool = False,
) -> Dict[str, Any]:
    required_nm = get_required_creepage_nm(
        voltage_rms_v,
        pollution_degree=pollution_degree,
        material_group=material_group,
        reinforced=reinforced,
    )
    return {
        "standard": "IEC 60664-1 Table F.4",
        "actual_creepage_nm": int(actual_creepage_nm),
        "required_creepage_nm": required_nm,
        "voltage_rms_v": float(voltage_rms_v),
        "pollution_degree": pollution_degree,
        "material_group": str(material_group).upper(),
        "reinforced": bool(reinforced),
        "margin_nm": int(actual_creepage_nm) - required_nm,
        "is_compliant": int(actual_creepage_nm) >= required_nm,
    }
