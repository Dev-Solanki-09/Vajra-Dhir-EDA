"""Fail-closed IPC-2152 power trace width sizing and routing telemetry reports."""

from __future__ import annotations

import math
import pathlib
import sys
from typing import Any, Callable, Optional

_ROOT = pathlib.Path(__file__).resolve().parents[4]
_SV_SRC = str(_ROOT / "packages" / "symbolic-verifier" / "src")
if _SV_SRC not in sys.path:
    sys.path.insert(0, _SV_SRC)

try:
    from physics_derating import calculate_ipc2152_trace_temp_rise as _DEFAULT_IPC2152_SOLVER
except ImportError:
    _DEFAULT_IPC2152_SOLVER = None  # type: ignore[assignment]

_CANDIDATE_WIDTHS_MM = (
    0.15,
    0.20,
    0.25,
    0.30,
    0.40,
    0.50,
    0.65,
    0.80,
    1.00,
    1.25,
    1.50,
    2.00,
    2.50,
    3.00,
    4.00,
    5.00,
    6.00,
    8.00,
    10.00,
)

# IPC-2152 (2009) universal chart validated domain bounds
_IPC2152_MIN_AREA_MIL2 = 10.0
_IPC2152_MAX_AREA_MIL2 = 1000.0
_IPC2152_MIN_DELTA_T_C = 10.0


class IPC2152SizingError(RuntimeError):
    """Raised when fail-closed IPC-2152 trace sizing cannot certify a safe width."""

    def __init__(self, error_code: str, message: str, detail: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.detail = detail or {}


def compute_ipc2152_power_width_result(
    current_a: float,
    max_delta_t_c: float,
    *,
    thickness_nm: int = 35_000,
    is_external: bool = True,
    ambient_temp_c: float = 25.0,
    max_candidate_width_mm: float = 10.0,
    solver: Optional[Callable[..., float]] = _DEFAULT_IPC2152_SOLVER,
) -> dict[str, Any]:
    """
    Queries P9 IPC-2152 thermal solver and returns a structured, fail-closed sizing result.
    Never substitutes synthetic 0.5mm or 1.0mm fallback widths when the solver is missing
    or thermal budget exceeds maximum supported conductor width.
    """
    base: dict[str, Any] = {
        "model_version": "IPC-2152-2009-interp-v1",
        "current_a": current_a,
        "max_delta_t_c": max_delta_t_c,
        "thickness_nm": int(thickness_nm),
        "is_external": bool(is_external),
        "ambient_temp_c": ambient_temp_c,
        "max_candidate_width_mm": float(max_candidate_width_mm),
        "width_mm": None,
        "width_nm": None,
        "delta_t_c_achieved": None,
        "area_mil2": None,
        "extrapolated_chart_region": False,
        "uncertainty_margin_pct": 10.0,
    }

    if (
        not isinstance(current_a, (int, float))
        or isinstance(current_a, bool)
        or not math.isfinite(current_a)
        or current_a <= 0.0
    ):
        return {**base, "status": "UNSUPPORTED", "reason": f"Invalid non-positive or non-finite current_a={current_a!r}"}

    if (
        not isinstance(max_delta_t_c, (int, float))
        or isinstance(max_delta_t_c, bool)
        or not math.isfinite(max_delta_t_c)
        or max_delta_t_c < 1.0
    ):
        return {
            **base,
            "status": "UNSUPPORTED",
            "reason": f"max_delta_t_c={max_delta_t_c!r} below minimum supported rise (>= 1.0 C)",
        }

    if thickness_nm <= 0 or not math.isfinite(ambient_temp_c) or max_candidate_width_mm <= 0.0:
        return {
            **base,
            "status": "UNSUPPORTED",
            "reason": "Invalid negative/non-finite thickness_nm, ambient_temp_c, or max_candidate_width_mm",
        }

    if solver is None:
        return {
            **base,
            "status": "UNKNOWN",
            "reason": "IPC-2152 thermal solver unavailable (physics_derating could not be imported)",
        }

    candidates = [w for w in _CANDIDATE_WIDTHS_MM if w <= max_candidate_width_mm + 1e-9]
    if not candidates:
        return {
            **base,
            "status": "UNSUPPORTED",
            "reason": f"max_candidate_width_mm={max_candidate_width_mm} below smallest candidate width",
        }

    thickness_mils = thickness_nm / 25_400.0
    for w_mm in candidates:
        w_nm = round(w_mm * 1_000_000)
        area_mil2 = (w_nm / 25_400.0) * thickness_mils
        dt = float(
            solver(
                current_amps=float(current_a),
                width_nm=w_nm,
                thickness_nm=int(thickness_nm),
                is_external=bool(is_external),
            )
        )
        if not math.isfinite(dt):
            continue
        extrapolated = (
            area_mil2 < _IPC2152_MIN_AREA_MIL2
            or area_mil2 > _IPC2152_MAX_AREA_MIL2
            or max_delta_t_c < _IPC2152_MIN_DELTA_T_C
        )
        uncertainty_pct = 20.0 if extrapolated else 10.0
        effective_max_dt = max_delta_t_c * (1.0 - uncertainty_pct / 100.0) if extrapolated else max_delta_t_c
        if dt <= effective_max_dt:
            return {
                **base,
                "status": "PASS",
                "width_mm": float(w_mm),
                "width_nm": int(w_nm),
                "delta_t_c_achieved": round(dt, 3),
                "area_mil2": round(area_mil2, 3),
                "extrapolated_chart_region": extrapolated,
                "uncertainty_margin_pct": uncertainty_pct,
                "reason": "PASS",
            }

    return {
        **base,
        "status": "EXCEEDS_MAX_WIDTH",
        "reason": (
            f"Current {current_a}A exceeds thermal limit max_delta_t_c={max_delta_t_c}C "
            f"even at max_candidate_width_mm={candidates[-1]}mm (thickness_nm={thickness_nm}, external={is_external})"
        ),
    }


def compute_ipc2152_power_width_mm(
    current_a: float,
    max_delta_t_c: float,
    *,
    thickness_nm: int = 35_000,
    is_external: bool = True,
    ambient_temp_c: float = 25.0,
    max_candidate_width_mm: float = 10.0,
) -> float:
    """Strict wrapper returning width_mm on PASS or raising IPC2152SizingError cleanly."""
    res = compute_ipc2152_power_width_result(
        current_a=current_a,
        max_delta_t_c=max_delta_t_c,
        thickness_nm=thickness_nm,
        is_external=is_external,
        ambient_temp_c=ambient_temp_c,
        max_candidate_width_mm=max_candidate_width_mm,
    )
    if res["status"] != "PASS" or res["width_mm"] is None:
        code_map = {
            "UNKNOWN": "IPC2152_SOLVER_UNAVAILABLE",
            "EXCEEDS_MAX_WIDTH": "IPC2152_EXCEEDS_MAX_WIDTH",
            "UNSUPPORTED": "IPC2152_UNSUPPORTED_PARAMS",
        }
        raise IPC2152SizingError(code_map.get(res["status"], "IPC2152_SIZING_FAILED"), str(res["reason"]), res)
    return float(res["width_mm"])
