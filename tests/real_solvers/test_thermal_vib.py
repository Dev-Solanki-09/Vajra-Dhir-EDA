"""Strict, zero-mock S8.03.b tests: Elmer/CalculiX probes + Steinberg fn>=290Hz screening."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.thermal_vib import probe_thermal_vib_solvers, steinberg_vibration_screen  # noqa: E402


def test_thermal_vib_probes_and_steinberg() -> None:
    probes = probe_thermal_vib_solvers(allow_path_fallback=False)
    assert set(probes.keys()) == {"elmer", "calculix"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"

    fail_low_fn = steinberg_vibration_screen(180.0, 6.0, 12.0)
    assert fail_low_fn["fn_ok"] is False and fail_low_fn["passed"] is False

    ok = steinberg_vibration_screen(420.0, 2.0, 5.0, max_3sigma_disp_mm=0.5)
    assert ok["fn_ok"] is True and ok["disp_ok"] is True and ok["passed"] is True

    with pytest.raises(AdapterError):
        steinberg_vibration_screen(0.0, 1.0, 1.0)
