"""
IPC-2221B Table 6-1 Electrical Conductor Clearance Calculator (Air / Laminate Spacing).

Note: This module computes *clearance* (shortest distance through air or internal dielectric
per IPC-2221B Table 6-1, columns B1-B4). Surface *creepage* is governed separately by
IEC 60664-1 (`iec60664_creepage.py` / `standards_engine.mains_clearance`).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

# Published IPC-2221B Table 6-1 (Electrical Conductor Spacing) in nanometers (1 mm = 1_000_000 nm).
# Voltage tiers represent DC or AC peak working voltage difference between conductors.
_IPC_2221B_VOLTAGE_BOUNDS_V: Tuple[float, ...] = (
    15.0,
    30.0,
    50.0,
    100.0,
    150.0,
    170.0,
    250.0,
    300.0,
    500.0,
)

IPC_2221B_B1_INTERNAL_NM: List[Tuple[float, int]] = [
    (15.0, 50_000),      # 0.05 mm
    (30.0, 50_000),      # 0.05 mm
    (50.0, 100_000),     # 0.10 mm
    (100.0, 100_000),    # 0.10 mm
    (150.0, 200_000),    # 0.20 mm
    (170.0, 200_000),    # 0.20 mm
    (250.0, 200_000),    # 0.20 mm
    (300.0, 200_000),    # 0.20 mm
    (500.0, 250_000),    # 0.25 mm
]

IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM: List[Tuple[float, int]] = [
    (15.0, 100_000),     # 0.10 mm
    (30.0, 100_000),     # 0.10 mm
    (50.0, 600_000),     # 0.60 mm
    (100.0, 600_000),    # 0.60 mm
    (150.0, 600_000),    # 0.60 mm
    (170.0, 1_250_000),  # 1.25 mm
    (250.0, 1_250_000),  # 1.25 mm
    (300.0, 1_250_000),  # 1.25 mm
    (500.0, 2_500_000),  # 2.50 mm
]

IPC_2221B_B3_EXTERNAL_UNCOATED_GT3050M_NM: List[Tuple[float, int]] = [
    (15.0, 100_000),      # 0.10 mm
    (30.0, 100_000),      # 0.10 mm
    (50.0, 600_000),      # 0.60 mm
    (100.0, 1_500_000),   # 1.50 mm
    (150.0, 3_200_000),   # 3.20 mm
    (170.0, 3_200_000),   # 3.20 mm
    (250.0, 12_500_000),  # 12.5 mm
    (300.0, 12_500_000),  # 12.5 mm
    (500.0, 12_500_000),  # 12.5 mm
]

IPC_2221B_B4_EXTERNAL_COATED_NM: List[Tuple[float, int]] = [
    (15.0, 50_000),      # 0.05 mm
    (30.0, 50_000),      # 0.05 mm
    (50.0, 130_000),     # 0.13 mm
    (100.0, 130_000),    # 0.13 mm
    (150.0, 400_000),    # 0.40 mm
    (170.0, 400_000),    # 0.40 mm
    (250.0, 400_000),    # 0.40 mm
    (300.0, 400_000),    # 0.40 mm
    (500.0, 800_000),    # 0.80 mm
]

# > 500 V incremental slopes in nm per volt over 500 V
_IPC_2221B_OVER_500V_SLOPE_NM_PER_V: Dict[str, Tuple[int, int]] = {
    "B1": (250_000, 2_500),       # + 0.0025 mm/V
    "B2": (2_500_000, 5_000),     # + 0.0050 mm/V
    "B3": (12_500_000, 25_000),   # + 0.0250 mm/V
    "B4": (800_000, 3_050),       # + 0.00305 mm/V
}

_TABLES_BY_CLASS: Dict[str, List[Tuple[float, int]]] = {
    "B1": IPC_2221B_B1_INTERNAL_NM,
    "B2": IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM,
    "B3": IPC_2221B_B3_EXTERNAL_UNCOATED_GT3050M_NM,
    "B4": IPC_2221B_B4_EXTERNAL_COATED_NM,
}

# Corrected legacy aliases
IPC_2221_EXTERNAL_UNCOATED_NM = IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM
IPC_2221_INTERNAL_NM = IPC_2221B_B1_INTERNAL_NM


def resolve_conductor_class(
    *,
    is_external: bool = True,
    altitude_m: float = 0.0,
    is_coated: bool = False,
    conductor_class: Optional[str] = None,
) -> str:
    if conductor_class is not None:
        cls = str(conductor_class).strip().upper()
        if cls not in _TABLES_BY_CLASS:
            raise ValueError(f"Unsupported IPC-2221B conductor_class '{conductor_class}'; expected B1..B4")
        return cls
    if not math.isfinite(float(altitude_m)) or float(altitude_m) < 0.0:
        raise ValueError(f"Invalid altitude_m={altitude_m!r}")
    if not is_external:
        return "B1"
    if is_coated:
        return "B4"
    if float(altitude_m) > 3050.0:
        return "B3"
    return "B2"


def get_required_clearance_nm(
    voltage_peak_v: float,
    is_external: bool = True,
    *,
    altitude_m: float = 0.0,
    is_coated: bool = False,
    conductor_class: Optional[str] = None,
    is_ac_rms: bool = False,
) -> int:
    """
    Returns required conductor clearance in nanometers per IPC-2221B Table 6-1 (B1-B4).
    Rejects negative or non-finite voltages fail-closed.
    """
    v_val = float(voltage_peak_v)
    if not math.isfinite(v_val) or v_val < 0.0:
        raise ValueError(f"Invalid non-finite or negative voltage_peak_v={voltage_peak_v!r}")
    v_peak = v_val * math.sqrt(2.0) if is_ac_rms else v_val

    cls = resolve_conductor_class(
        is_external=is_external,
        altitude_m=altitude_m,
        is_coated=is_coated,
        conductor_class=conductor_class,
    )
    table = _TABLES_BY_CLASS[cls]
    for v_max, clearance_nm in table:
        if v_peak <= v_max:
            return clearance_nm

    base_nm, slope_nm_per_v = _IPC_2221B_OVER_500V_SLOPE_NM_PER_V[cls]
    excess_v = v_peak - 500.0
    added_nm = math.ceil(excess_v * slope_nm_per_v)
    return int(base_nm + added_nm)


def verify_trace_clearance(
    actual_spacing_nm: int,
    voltage_a_v: float,
    voltage_b_v: float,
    is_external: bool = True,
    *,
    altitude_m: float = 0.0,
    is_coated: bool = False,
    conductor_class: Optional[str] = None,
    is_ac_rms: bool = False,
) -> Dict[str, Any]:
    """Checks conductor spacing compliance against IPC-2221B Table 6-1."""
    va = float(voltage_a_v)
    vb = float(voltage_b_v)
    if not (math.isfinite(va) and math.isfinite(vb)):
        raise ValueError(f"Non-finite net voltages: {voltage_a_v!r}, {voltage_b_v!r}")
    voltage_diff_v = abs(va - vb)
    cls = resolve_conductor_class(
        is_external=is_external,
        altitude_m=altitude_m,
        is_coated=is_coated,
        conductor_class=conductor_class,
    )
    required_nm = get_required_clearance_nm(
        voltage_diff_v,
        is_external=is_external,
        altitude_m=altitude_m,
        is_coated=is_coated,
        conductor_class=cls,
        is_ac_rms=is_ac_rms,
    )
    v_peak = voltage_diff_v * math.sqrt(2.0) if is_ac_rms else voltage_diff_v
    passes = int(actual_spacing_nm) >= required_nm
    return {
        "standard": "IPC-2221B Table 6-1",
        "conductor_class": cls,
        "actual_spacing_nm": int(actual_spacing_nm),
        "required_spacing_nm": required_nm,
        "voltage_difference_v": round(voltage_diff_v, 3),
        "peak_working_voltage_v": round(v_peak, 3),
        "is_ac_rms": bool(is_ac_rms),
        "altitude_m": float(altitude_m),
        "is_coated": bool(is_coated),
        "margin_nm": int(actual_spacing_nm) - required_nm,
        "is_compliant": passes,
    }
