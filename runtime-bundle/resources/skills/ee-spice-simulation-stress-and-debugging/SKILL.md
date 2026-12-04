---
name: ee-spice-simulation-stress-and-debugging
title: SPICE Simulation, Monte Carlo, SOA Stress & Circuit X-Ray Debugging
description: Translate hardware schematics to converging ngspice circuits, run OP/AC/TRAN/Monte-Carlo/Fault sweeps, inspect node voltages & resistor wattage X-Ray overlays, and resolve convergence issues cleanly.
license: Apache-2.0
tags: [spice, ngspice, simulation, xray, monte-carlo, convergence, bode]
version: 1.0.0
---

# SPICE Simulation, Stress & Circuit X-Ray Debugging

## 1. Simulation Discipline & Convergence
- Always check DC Operating Point (`.op`) FIRST to verify bias voltages, quiescent currents, and steady resistor/regulator power dissipation BEFORE trusting long transient runs.
- Convergence hygiene: Ensure every node has a DC path to `0` (GND) — add `1 GOhm` (`1e9`) bleeder to isolated floating nodes or AC-coupled stages; give realistic `ESR` (`10-50 mOhm`) on ideal bulk capacitors and `1 mOhm` series resistance on ideal inductors to prevent singular matrices.
- Apply **X7R DC-bias derating** explicitly in `.param C_EFF = ...` during AC stability and `.tran` load-step sweeps (`0.1 -> I_max` in `5 us` edge).

## 2. Fault Injection & X-Ray Stress Verification
- Run fault-injection sweeps (`short_circuit`, `overvoltage`, `brownout_dip`, `reverse_polarity`) and inspect `Schematic2DPanel` / `Pcb2DPanel` **Circuit X-Ray** (`xrayEnabled`) to catch overloaded resistors (`> 0.5 * P_rated`) or sagging rails (`< 0.95 * V_nom`) visually before layout.
