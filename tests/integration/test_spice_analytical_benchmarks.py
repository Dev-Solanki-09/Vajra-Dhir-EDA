#!/usr/bin/env python3
"""
Phase 3.4.1 integration tests:
1. Validates machine-readable SPICE simulation evidence payload contract in ngspice_runner.py.
2. Executes real ngspice-wasm (packages/sim-worker + eecircuit-engine via Node) on 4 analytical
   circuits (RC transient step, RLC resonance, diode rectifier, averaged buck DC steady-state)
   and verifies simulated results match analytical closed-form theory within strict bounds.
"""

from __future__ import annotations

import json
import math
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "vd-daemon" / "src"))

import ngspice_runner  # noqa: E402


def _run_ngspice_wasm(netlist: str) -> dict:
    if not (ROOT / "packages" / "sim-worker" / "node_modules" / "eecircuit-engine").exists():
        import pytest

        pytest.skip("eecircuit-engine node_modules not installed in Python-only runner")
    script = """
import { Simulation } from 'eecircuit-engine';
let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', async () => {
  const sim = new Simulation();
  await sim.start();
  sim.setNetList(input);
  const res = await sim.runSim();
  process.stdout.write(JSON.stringify(res));
});
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=netlist,
        cwd=str(ROOT / "packages" / "sim-worker"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"node failed rc={proc.returncode} stderr={proc.stderr}"
    return json.loads(proc.stdout)


def _get_vec(sim_res: dict, name_sub: str) -> list[float]:
    for entry in sim_res.get("data", []):
        if str(entry.get("name", "")).lower() == name_sub.lower():
            return [float(v["real"] if isinstance(v, dict) else v) for v in entry["values"]]
    for entry in sim_res.get("data", []):
        if name_sub.lower() in str(entry.get("name", "")).lower():
            return [float(v["real"] if isinstance(v, dict) else v) for v in entry["values"]]
    raise KeyError(f"Vector '{name_sub}' not found in {[d.get('name') for d in sim_res.get('data', [])]}")


def _get_complex_mag(sim_res: dict, name_sub: str) -> list[float]:
    for entry in sim_res.get("data", []):
        if name_sub.lower() in str(entry.get("name", "")).lower():
            out = []
            for v in entry["values"]:
                if isinstance(v, dict):
                    out.append(math.hypot(float(v.get("real", 0.0)), float(v.get("img", 0.0))))
                else:
                    out.append(abs(float(v)))
            return out
    raise KeyError(f"Vector '{name_sub}' not found")


def test_spice_simulation_evidence_schema_contract() -> None:
    netlist = "* Buck Test\n.model D_SS34 D(IS=22u BV=40)\nVin in 0 12\nR1 in out 1k\n.tran 1u 1m uic\n.end\n"
    ev = ngspice_runner.build_simulation_evidence(
        netlist,
        engine="ngspice-wasm",
        engine_version="eecircuit-engine-1.9.0",
        result_status="PASS",
        ladder_step=1,
        ladder_label="gmin_stepping",
    )
    required = {
        "engine",
        "engine_version",
        "model_hash",
        "netlist_hash",
        "analysis_type",
        "solver_settings",
        "initial_conditions",
        "convergence_recovery",
        "warnings",
        "result_status",
        "applicability_domain",
    }
    assert required.issubset(ev.keys())
    assert ev["analysis_type"] == "TRAN"
    assert ev["convergence_recovery"]["recovered"] is True
    assert ev["initial_conditions"]["uic_used"] is True
    assert len(ev["model_hash"]) == 64 and len(ev["netlist_hash"]) == 64

    offline_res = ngspice_runner.run_ngspice_with_recovery(netlist)
    assert "evidence" in offline_res
    assert offline_res["evidence"]["result_status"] in ("PASS", "UNAVAILABLE", "CONVERGENCE_FAILED")


def test_ngspice_wasm_rc_transient_analytical() -> None:
    # V0 = 5V, R = 1k, C = 1uF -> tau = 1ms. V(t) = 5 * (1 - exp(-t/1ms))
    netlist = """* RC Step Analytical Benchmark
Vin in 0 DC 5
R1 in out 1k
C1 out 0 1u IC=0
.tran 20u 5m uic
.end
"""
    res = _run_ngspice_wasm(netlist)
    times = _get_vec(res, "time")
    vout = _get_vec(res, "v(out)")
    # Value closest to t = 1.0 ms (1 tau -> 5*(1 - e^-1) = 3.1606V)
    idx_tau = min(range(len(times)), key=lambda i: abs(times[i] - 1e-3))
    expected_tau = 5.0 * (1.0 - math.exp(-times[idx_tau] / 1e-3))
    rel_err_tau = abs(vout[idx_tau] - expected_tau) / expected_tau
    assert rel_err_tau < 0.02, f"t=1ms error {rel_err_tau:.4f} (got {vout[idx_tau]}, expected {expected_tau})"

    # Steady state at 5ms -> 5*(1 - e^-5) = 4.9663V
    expected_ss = 5.0 * (1.0 - math.exp(-times[-1] / 1e-3))
    rel_err_ss = abs(vout[-1] - expected_ss) / expected_ss
    assert rel_err_ss < 0.01, f"steady-state error {rel_err_ss:.4f}"


def test_ngspice_wasm_rlc_resonance_analytical() -> None:
    # Series/bandpass RLC: L = 100uH, C = 100nF -> f0 = 1/(2*pi*sqrt(LC)) = 50,329.2 Hz
    f0_exact = 1.0 / (2.0 * math.pi * math.sqrt(100e-6 * 100e-9))
    netlist = """* Series RLC Resonance Peak Benchmark
Vin in 0 AC 1
R1 out 0 50
L1 in n1 100u
C1 n1 out 100n
.ac dec 80 10k 200k
.end
"""
    res = _run_ngspice_wasm(netlist)
    freqs = _get_vec(res, "frequency")
    mags = _get_complex_mag(res, "v(out)")
    peak_idx = max(range(len(mags)), key=lambda i: mags[i])
    f_peak = freqs[peak_idx]
    rel_err = abs(f_peak - f0_exact) / f0_exact
    assert rel_err < 0.05, f"RLC f0 error {rel_err:.4f} (got {f_peak} Hz, expected {f0_exact:.1f} Hz)"
    # At series resonance v(out) ~= 1.0 V (within 2%)
    assert abs(mags[peak_idx] - 1.0) < 0.02


def test_ngspice_wasm_diode_rectifier_and_buck_dc() -> None:
    diode_deck = """* Half-Wave Silicon Rectifier Benchmark
Vin in 0 SIN(0 10 1k)
D1 in out D1N4148
R1 out 0 1k
.model D1N4148 D(IS=2.52n RS=0.568 N=1.752)
.tran 20u 2m
.end
"""
    res_d = _run_ngspice_wasm(diode_deck)
    v_rect = _get_vec(res_d, "v(out)")
    assert 8.8 <= max(v_rect) <= 9.6, f"Unexpected diode peak {max(v_rect)}"
    assert min(v_rect) >= -0.05, f"Diode failed reverse blocking: {min(v_rect)}"

    # Averaged Buck DC steady-state: Vin=12V, D=0.275 -> Vout_ideal = 3.30V
    buck_deck = """* Buck Averaged DC Steady-State Benchmark
Vin vin 0 DC 12
Bsw sw 0 V = 12 * 0.275
L1 sw vout 4.7u
Rl vout 0 3.3
Cout vout 0 22u
.tran 10u 500u
.end
"""
    res_b = _run_ngspice_wasm(buck_deck)
    v_buck = _get_vec(res_b, "v(vout)")
    assert abs(v_buck[-1] - 3.30) / 3.30 < 0.02, f"Buck Vout={v_buck[-1]} != 3.30V"
