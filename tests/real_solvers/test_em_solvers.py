"""Strict, zero-mock S8.02.b tests: honest EM probes + FDTD CFL stability + Palace schema."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.em_solvers import (  # noqa: E402
    check_fdtd_cfl_stability,
    probe_em_solvers,
    validate_palace_config,
)


def test_em_probes_and_cfl_stability() -> None:
    probes = probe_em_solvers(allow_path_fallback=False)
    assert set(probes.keys()) == {"palace", "openems"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"

    # Cubic 0.1 mm cell in vacuum: dt_max = dx / (c * sqrt(3)) ≈ 192.58 fs
    ok = check_fdtd_cfl_stability(1e-4, 1e-4, 1e-4, 1.5e-13)
    assert ok["stable"] is True
    assert 1.90e-13 < ok["dt_max_s"] < 1.95e-13

    bad = check_fdtd_cfl_stability(1e-4, 1e-4, 1e-4, 2.0e-13)
    assert bad["stable"] is False and bad["courant_number"] > 1.0

    with pytest.raises(AdapterError):
        check_fdtd_cfl_stability(0.0, 1e-4, 1e-4, 1e-13)


def test_palace_config_validation() -> None:
    valid = {
        "Problem": {"Type": "Driven"},
        "Model": {"Mesh": "board.msh"},
        "Domains": {},
        "Boundaries": {},
        "Solver": {},
    }
    assert validate_palace_config(valid) == []
    missing = validate_palace_config({"Problem": {}})
    assert "MISSING_SECTION:Model" in missing
    assert "MISSING_MODEL_MESH" in missing
