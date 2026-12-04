"""
Pint unit-normalized + Z3 SMT living-requirements feasibility verifier (Phase 7 M-ACT-21).
"""

from __future__ import annotations

from typing import Any, Dict, List
import pint
import z3

_UREG = pint.UnitRegistry()


def normalize_to_si(expr: str, target_unit: str) -> float:
    """Parse a physical quantity string with pint and convert to target SI unit."""
    qty = _UREG.Quantity(expr)
    return float(qty.to(target_unit).magnitude)


def verify_requirements_feasibility(
    requirements: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Verify living-requirements feasibility using pint unit normalization + Z3 SMT
    with trackable assertion labels for exact unsat_core extraction.
    """
    solver = z3.Solver()
    solver.set(unsat_core=True)

    variables: Dict[str, Any] = {}
    normalized_values: Dict[str, float] = {}

    for req in requirements:
        req_id = str(req["id"])
        var_name = str(req["param"])
        unit = str(req["unit"])

        if var_name not in variables:
            variables[var_name] = z3.Real(var_name)
        var = variables[var_name]

        if "actual" in req and req["actual"] is not None:
            val = normalize_to_si(str(req["actual"]), unit)
            normalized_values[f"{var_name}:{req_id}"] = val
            solver.assert_and_track(var == val, f"{req_id}_actual")
        if "min" in req and req["min"] is not None:
            min_v = normalize_to_si(str(req["min"]), unit)
            solver.assert_and_track(var >= min_v, f"{req_id}_min")
        if "max" in req and req["max"] is not None:
            max_v = normalize_to_si(str(req["max"]), unit)
            solver.assert_and_track(var <= max_v, f"{req_id}_max")

    sat = solver.check() == z3.sat
    if sat:
        return {
            "sat": True,
            "normalized_values": normalized_values,
            "unsat_core": [],
        }
    return {
        "sat": False,
        "normalized_values": normalized_values,
        "unsat_core": [str(c) for c in solver.unsat_core()],
    }
