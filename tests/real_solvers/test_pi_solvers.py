"""Strict, zero-mock S8.02.a tests: honest PI probes + real NumPy AC PDN RLC sweep & DC IR-drop."""

from __future__ import annotations

import pathlib
import sys

import numpy as np
import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.pi_solvers import (  # noqa: E402
    probe_pi_solvers,
    solve_dc_ir_drop_nodes,
    solve_pdn_bank_impedance_ohm,
)


def test_pi_probes_are_honest() -> None:
    probes = probe_pi_solvers(allow_path_fallback=False)
    assert set(probes.keys()) == {"padne", "fasthenry2", "fastercap"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"


def test_ac_pdn_anti_resonance_and_target_z() -> None:
    freqs = np.logspace(4, 9, 400)
    # 1x bulk 10 uF (high ESL) in parallel with 10x 100 nF (low ESL) -> classic anti-resonance peak
    bank = [
        (1, 10e-6, 0.05, 5e-9),
        (10, 100e-9, 0.01, 0.5e-9),
    ]
    res = solve_pdn_bank_impedance_ohm(freqs, bank, plane_inductance_h=0.2e-9, target_z_ohm=0.5)
    assert res["z_mag_ohm"].shape == freqs.shape
    assert res["peak_z_ohm"] > 0.0
    assert res["passed"] == (res["peak_z_ohm"] <= 0.5)

    # Single ideal capacitor SRF check: f_srf = 1 / (2*pi*sqrt(L*C))
    c_val = 1e-6
    l_val = 1e-9
    expected_srf = 1.0 / (2.0 * np.pi * np.sqrt(l_val * c_val))
    srf_sweep = np.logspace(np.log10(expected_srf * 0.2), np.log10(expected_srf * 5.0), 500)
    srf_res = solve_pdn_bank_impedance_ohm(srf_sweep, [(1, c_val, 0.02, l_val)])
    min_idx = int(np.argmin(srf_res["z_mag_ohm"]))
    assert srf_sweep[min_idx] == pytest.approx(expected_srf, rel=0.03)
    assert srf_res["z_mag_ohm"][min_idx] == pytest.approx(0.02, rel=0.03)


def test_dc_ir_drop_exact_nodal_solution_and_singular_guard() -> None:
    # Chain: 0 --(0.01 ohm)--> 1 --(0.02 ohm)--> 2, load 2.0 A at node 2
    # V1 = 2.0 * 0.01 = 0.02 V, V2 = 2.0 * (0.01 + 0.02) = 0.06 V
    res = solve_dc_ir_drop_nodes(3, [(0, 1, 0.01), (1, 2, 0.02)], {2: 2.0}, max_allowed_drop_v=0.05)
    assert res["node_voltages_v"][1] == pytest.approx(0.02, abs=1e-12)
    assert res["node_voltages_v"][2] == pytest.approx(0.06, abs=1e-12)
    assert res["max_drop_v"] == pytest.approx(0.06, abs=1e-12)
    assert res["passed"] is False

    # Disconnected node 2 -> singular matrix fails closed
    with pytest.raises(AdapterError):
        solve_dc_ir_drop_nodes(3, [(0, 1, 0.1)], {2: 1.0})
