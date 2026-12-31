"""Strict, zero-mock S8.02.c tests: honest skrf/PyChOpMarg probes + exact analytical group delay & eye."""

from __future__ import annotations

import math
import pathlib
import sys

import numpy as np
import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.channel_si import analyze_two_port_channel, probe_channel_si_packages  # noqa: E402
from adapters.common import AdapterError  # noqa: E402


def test_channel_si_probes_are_honest() -> None:
    probes = probe_channel_si_packages()
    assert set(probes.keys()) == {"scikit-rf", "pychopmarg"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] in ("ENGINE_UNAVAILABLE", "TOOL_VERSION_MISMATCH")


def test_analytical_group_delay_insertion_loss_and_eye_opening() -> None:
    # Exact transmission line: tau = 200 ps, -0.5 dB/GHz attenuation, -20 dB RL
    freqs = np.linspace(1e8, 10e9, 200)
    tau_s = 200e-12
    s_mats = np.zeros((freqs.size, 2, 2), dtype=np.complex128)
    s21_mag = 10.0 ** ((-0.5 * freqs / 1e9) / 20.0)
    s_mats[:, 1, 0] = s21_mag * np.exp(-1j * 2.0 * math.pi * freqs * tau_s)
    s_mats[:, 0, 1] = s_mats[:, 1, 0]
    s_mats[:, 0, 0] = 0.1  # -20 dB RL
    s_mats[:, 1, 1] = 0.1

    # 10 Gbps -> Nyquist = 5 GHz -> IL = 2.5 dB, group delay == 200.0 ps!
    res = analyze_two_port_channel(freqs, s_mats, data_rate_bps=10e9, max_nyquist_il_db=6.0, min_rl_db=12.0)
    assert res["passed"] is True
    assert res["nyquist_hz"] == 5e9
    assert res["nyquist_il_db"] == pytest.approx(2.5, abs=0.05)
    assert res["worst_rl_db"] == pytest.approx(20.0, abs=0.01)
    assert res["mean_group_delay_ps"] == pytest.approx(200.0, abs=0.2)
    assert res["eye_height_mv"] > 500.0

    # Stricter IL limit fails cleanly
    fail = analyze_two_port_channel(freqs, s_mats, data_rate_bps=10e9, max_nyquist_il_db=2.0, min_rl_db=12.0)
    assert fail["passed"] is False

    # Non-monotonic frequency rejected
    with pytest.raises(AdapterError):
        analyze_two_port_channel(freqs[::-1], s_mats, data_rate_bps=10e9)
