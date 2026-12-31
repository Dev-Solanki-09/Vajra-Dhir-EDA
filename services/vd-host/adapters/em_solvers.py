"""S8.02.b — EM solver probes (Palace 0.20, openEMS v0.37.0) plus strict FDTD CFL
stability validator and Palace JSON deck schema verifier.
"""

from __future__ import annotations

import math
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError

SPEED_OF_LIGHT_MPS = 299_792_458.0


def probe_em_solvers(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        "palace": probe_external_engine("palace", (".vd-runtime/palace/palace.exe", ".vd-runtime/palace/palace"), allow_path_fallback=allow_path_fallback, path_name="palace"),
        "openems": probe_external_engine("openems", (".vd-runtime/openems/openEMS.exe", ".vd-runtime/openems/openEMS"), allow_path_fallback=allow_path_fallback, path_name="openEMS"),
    }


def check_fdtd_cfl_stability(
    dx_m: float,
    dy_m: float,
    dz_m: float,
    dt_s: float,
    *,
    er_min: float = 1.0,
) -> dict[str, Any]:
    """Verify 3D FDTD Courant-Friedrichs-Lewy stability condition."""
    if min(dx_m, dy_m, dz_m, dt_s) <= 0 or er_min < 1.0:
        raise AdapterError("INVALID_SCHEMA", "FDTD cell sizes and timestep must be positive (er_min >= 1.0)")
    c_medium = SPEED_OF_LIGHT_MPS / math.sqrt(er_min)
    dt_max = 1.0 / (c_medium * math.sqrt((1.0 / dx_m**2) + (1.0 / dy_m**2) + (1.0 / dz_m**2)))
    courant = dt_s / dt_max
    return {
        "stable": dt_s <= dt_max,
        "dt_max_s": dt_max,
        "courant_number": courant,
    }


def validate_palace_config(cfg: dict[str, Any]) -> list[str]:
    """Validate mandatory Palace 0.20 configuration sections fail-closed."""
    errors: list[str] = []
    for section in ("Problem", "Model", "Domains", "Boundaries", "Solver"):
        if section not in cfg or not isinstance(cfg[section], dict):
            errors.append(f"MISSING_SECTION:{section}")
    mesh = cfg.get("Model", {}).get("Mesh") if isinstance(cfg.get("Model"), dict) else None
    if not isinstance(mesh, str) or not mesh.strip():
        errors.append("MISSING_MODEL_MESH")
    return errors
