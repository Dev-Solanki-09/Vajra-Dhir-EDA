"""S8.02.c — Channel SI analyzer (Insertion Loss, Return Loss, Group Delay, Nyquist
loss & eye-opening estimate) + honest probes for scikit-rf and PyChOpMarg >= 3.4.0.
"""

from __future__ import annotations

import importlib.metadata
import math
from typing import Any

import numpy as np

from adapters.common import AdapterError


def probe_channel_si_packages() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for pkg, min_ver in (("scikit-rf", None), ("pychopmarg", (3, 4, 0))):
        try:
            ver = importlib.metadata.version(pkg)
            ok = True
            err = None
            if min_ver is not None:
                parts = tuple(int(x) for x in ver.split(".")[:3] if x.isdigit())
                if parts < min_ver:
                    ok = False
                    err = "TOOL_VERSION_MISMATCH"
            out[pkg] = {"available": ok, "version": ver, "error_code": err}
        except importlib.metadata.PackageNotFoundError:
            out[pkg] = {"available": False, "version": None, "error_code": "ENGINE_UNAVAILABLE"}
    return out


def analyze_two_port_channel(
    freqs_hz: np.ndarray,
    s_params: np.ndarray,
    *,
    data_rate_bps: float,
    max_nyquist_il_db: float = 12.0,
    min_rl_db: float = 10.0,
) -> dict[str, Any]:
    """Compute IL, RL, group delay, Nyquist loss & conservative PAM2 eye margin from real S2P data."""
    if freqs_hz.ndim != 1 or freqs_hz.size < 2 or not np.all(np.isfinite(freqs_hz)):
        raise AdapterError("INVALID_SCHEMA", "freqs_hz must have >= 2 finite samples")
    if np.any(np.diff(freqs_hz) <= 0):
        raise AdapterError("INVALID_SCHEMA", "freqs_hz must be strictly increasing")
    if s_params.shape != (freqs_hz.size, 2, 2) or not np.all(np.isfinite(s_params)):
        raise AdapterError("INVALID_SCHEMA", "s_params must be finite array of shape (N, 2, 2)")
    if data_rate_bps <= 0 or not math.isfinite(data_rate_bps):
        raise AdapterError("INVALID_SCHEMA", "data_rate_bps must be positive")

    s21_mag = np.maximum(np.abs(s_params[:, 1, 0]), 1e-15)
    s11_mag = np.maximum(np.abs(s_params[:, 0, 0]), 1e-15)
    il_db = -20.0 * np.log10(s21_mag)
    rl_db = -20.0 * np.log10(s11_mag)

    # Unwrapped phase -> exact group delay = -d(phi)/d(omega)
    phase_rad = np.unwrap(np.angle(s_params[:, 1, 0]))
    omega = 2.0 * math.pi * freqs_hz
    group_delay_s = -np.gradient(phase_rad, omega)

    f_nyquist = data_rate_bps / 2.0
    nyquist_in_band = bool(freqs_hz[0] <= f_nyquist <= freqs_hz[-1])
    if nyquist_in_band:
        nyquist_il_db = float(np.interp(f_nyquist, freqs_hz, il_db))
        worst_rl_db = float(np.min(rl_db[freqs_hz <= f_nyquist]))
    else:
        nyquist_il_db = float(il_db[-1])
        worst_rl_db = float(np.min(rl_db))

    # Conservative PAM2 800 mVpp eye opening scaled by Nyquist insertion loss & reflection penalty
    att = 10.0 ** (-nyquist_il_db / 20.0)
    refl = 10.0 ** (-worst_rl_db / 20.0)
    eye_height_mv = max(0.0, 800.0 * att * max(0.0, 1.0 - refl))

    passed = nyquist_il_db <= max_nyquist_il_db and worst_rl_db >= min_rl_db
    return {
        "nyquist_hz": f_nyquist,
        "nyquist_in_band": nyquist_in_band,
        "nyquist_il_db": nyquist_il_db,
        "worst_rl_db": worst_rl_db,
        "mean_group_delay_ps": float(np.mean(group_delay_s) * 1e12),
        "eye_height_mv": eye_height_mv,
        "passed": passed,
    }
