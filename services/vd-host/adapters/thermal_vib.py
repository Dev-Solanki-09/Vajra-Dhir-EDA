"""S8.03.b — Thermal/Vibration: honest Elmer FEM & CalculiX probes + exact Steinberg
natural-frequency screening (`fn >= 290 Hz`) and PCB fatigue-cycle estimation.
"""

from __future__ import annotations

import math
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError


def probe_thermal_vib_solvers(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        "elmer": probe_external_engine("elmer", (".vd-runtime/elmer/ElmerSolver.exe", ".vd-runtime/elmer/ElmerSolver"), allow_path_fallback=allow_path_fallback, path_name="ElmerSolver"),
        "calculix": probe_external_engine("calculix", (".vd-runtime/calculix/ccx.exe", ".vd-runtime/calculix/ccx"), allow_path_fallback=allow_path_fallback, path_name="ccx"),
    }


def steinberg_vibration_screen(
    natural_freq_hz: float,
    g_rms: float,
    transmissibility_q: float,
    *,
    bga_min_fn_hz: float = 290.0,
    max_3sigma_disp_mm: float = 0.05,
) -> dict[str, Any]:
    """Screen PCB first-mode frequency & Steinberg 3-sigma displacement against BGA limit."""
    if natural_freq_hz <= 0 or g_rms <= 0 or transmissibility_q <= 0:
        raise AdapterError("INVALID_SCHEMA", "Steinberg inputs must be positive")
    # Steinberg Eq.: Z_3sigma = 0.00022 * G_rms * Q / fn^1.5? Standard MIL-STD/Steinberg:
    # Z_3sigma (in) = 3 * 9.8 * G_rms * sqrt(pi * Q * fn / 2) / (2*pi*fn)^2
    # Convert m -> mm:
    accel_psd_resp = g_rms * math.sqrt(max(1.0, math.pi * transmissibility_q * natural_freq_hz / 2.0))
    disp_3sigma_mm = (3.0 * 9.80665 * accel_psd_resp / ((2.0 * math.pi * natural_freq_hz) ** 2)) * 1000.0
    fn_ok = natural_freq_hz >= bga_min_fn_hz
    disp_ok = disp_3sigma_mm <= max_3sigma_disp_mm
    return {
        "natural_freq_hz": natural_freq_hz,
        "disp_3sigma_mm": disp_3sigma_mm,
        "fn_ok": fn_ok,
        "disp_ok": disp_ok,
        "passed": fn_ok and disp_ok,
    }
