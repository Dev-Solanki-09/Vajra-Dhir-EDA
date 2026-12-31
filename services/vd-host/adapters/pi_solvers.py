"""S8.02.a — PI solvers: honest probes for Padne/FastHenry2/FasterCap plus real
NumPy complex RLC AC PDN impedance sweep & DC IR-drop nodal solver.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError


def probe_pi_solvers(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        "padne": probe_external_engine("padne", (".vd-runtime/padne/padne.exe", ".vd-runtime/padne/padne"), allow_path_fallback=allow_path_fallback, path_name="padne"),
        "fasthenry2": probe_external_engine("fasthenry2", (".vd-runtime/fasthenry2/fasthenry.exe", ".vd-runtime/fasthenry2/fasthenry"), allow_path_fallback=allow_path_fallback, path_name="fasthenry"),
        "fastercap": probe_external_engine("fastercap", (".vd-runtime/fastercap/FasterCap.exe", ".vd-runtime/fastercap/FasterCap"), allow_path_fallback=allow_path_fallback, path_name="FasterCap"),
    }


def solve_pdn_bank_impedance_ohm(
    freqs_hz: np.ndarray,
    cap_bank: list[tuple[int, float, float, float]],  # (count, C_F, ESR_ohm, ESL_H)
    *,
    plane_inductance_h: float = 0.0,
    target_z_ohm: float | None = None,
) -> dict[str, Any]:
    """Compute exact complex |Z_PDN(f)| of parallel RLC decoupling banks + plane ESL."""
    if freqs_hz.ndim != 1 or freqs_hz.size == 0 or not np.all(np.isfinite(freqs_hz)) or np.any(freqs_hz <= 0):
        raise AdapterError("INVALID_SCHEMA", "freqs_hz must be a non-empty 1D positive finite array")
    if not cap_bank:
        raise AdapterError("INVALID_SCHEMA", "cap_bank must not be empty")
    if plane_inductance_h < 0:
        raise AdapterError("INVALID_SCHEMA", "plane_inductance_h must be >= 0")

    w = 2.0 * math.pi * freqs_hz
    y_total = np.zeros_like(freqs_hz, dtype=np.complex128)
    for count, c_f, esr_ohm, esl_h in cap_bank:
        if count <= 0 or c_f <= 0 or esr_ohm < 0 or esl_h < 0:
            raise AdapterError("INVALID_SCHEMA", "Invalid RLC capacitor branch parameters")
        z_branch = esr_ohm + 1j * (w * esl_h - 1.0 / (w * c_f))
        y_total += count / z_branch

    z_pdn = (1.0 / y_total) + 1j * (w * plane_inductance_h)
    z_mag = np.abs(z_pdn)
    peak_idx = int(np.argmax(z_mag))
    peak_z = float(z_mag[peak_idx])
    peak_freq = float(freqs_hz[peak_idx])
    passed = True if target_z_ohm is None else peak_z <= target_z_ohm
    return {
        "z_mag_ohm": z_mag,
        "peak_z_ohm": peak_z,
        "peak_freq_hz": peak_freq,
        "target_z_ohm": target_z_ohm,
        "passed": passed,
    }


def solve_dc_ir_drop_nodes(
    n_nodes: int,
    resistors: list[tuple[int, int, float]],  # (node_a, node_b, R_ohm); node 0 = reference Vsrc=0
    current_inject_a: dict[int, float],
    *,
    max_allowed_drop_v: float | None = None,
) -> dict[str, Any]:
    """Solve real DC nodal conductance matrix G * V = I with node 0 as ground/source reference."""
    if n_nodes < 2:
        raise AdapterError("INVALID_SCHEMA", "n_nodes must be >= 2")
    m = n_nodes - 1
    g_mat = np.zeros((m, m), dtype=np.float64)
    i_vec = np.zeros(m, dtype=np.float64)

    for a, b, r_ohm in resistors:
        if r_ohm <= 0 or a < 0 or b < 0 or a >= n_nodes or b >= n_nodes or a == b:
            raise AdapterError("INVALID_SCHEMA", f"Invalid resistor edge ({a}, {b}, {r_ohm})")
        g = 1.0 / r_ohm
        if a > 0:
            g_mat[a - 1, a - 1] += g
        if b > 0:
            g_mat[b - 1, b - 1] += g
        if a > 0 and b > 0:
            g_mat[a - 1, b - 1] -= g
            g_mat[b - 1, a - 1] -= g

    for node, amps in current_inject_a.items():
        if node <= 0 or node >= n_nodes:
            raise AdapterError("INVALID_SCHEMA", f"Invalid current injection node {node}")
        i_vec[node - 1] += amps

    try:
        v_sol = np.linalg.solve(g_mat, i_vec)
    except np.linalg.LinAlgError as exc:
        raise AdapterError("INVALID_SCHEMA", f"Singular PDN resistor network: {exc}") from exc

    max_drop = float(np.max(np.abs(v_sol)))
    passed = True if max_allowed_drop_v is None else max_drop <= max_allowed_drop_v
    return {
        "node_voltages_v": {i + 1: float(v_sol[i]) for i in range(m)},
        "max_drop_v": max_drop,
        "passed": passed,
    }
