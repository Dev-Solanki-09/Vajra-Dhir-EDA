---
name: ee-motor-control-inductive-and-high-power
title: BLDC/Stepper Motor Drivers, Flyback Protection & High-Power Switching
description: "Design robust inductive load & 3-phase inverter stages: bootstrap gate drivers, dead-time shoot-through prevention, TVS/flyback clamping, thick copper/busbar current density, and snubbers."
license: Apache-2.0
tags: [motor, bldc, mosfet, gate-driver, flyback, inductive, snubber, high-power]
version: 1.0.0
---

# Motor Control, Inductive & High-Power Switching

## 1. Inductive Clamp & Flyback Law (`FG-05`)
- **Mandatory energy recovery/clamp:** Every relay, solenoid, valve, or motor winding MUST have reverse flyback diode (ultrafast Schottky `I_F >= I_peak`) or bidirectional Zener/TVS across coil/drain (`V_clamp < 0.8 * BV_DSS`), preventing `V = L * dI/dt` avalanche failure.

## 2. Half/H-Bridge & 3-Phase Gate Drive
- Gate loop inductance minimization: Place `R_gate_on`/`R_gate_off` (`2-22 Ohm` + anti-parallel Schottky) `<= 5 mm` from MOSFET gate, return driver GND via dedicated Kelvin trace directly to low-side MOSFET **source** (not power busbar!).
- Bootstrap Cap (`C_boot`): Size `C_boot >= 20 * Q_g(total) / dV_boot_allow` using `>= 25V` X7R/C0G with low-Vf `100V` ultrafast bootstrap diode.
- Dead-time (`t_dead`): Enforce `t_dead >= t_off_max + Q_gd_delay + 150 ns` in hardware/PWM timer to prevent fatal shoot-through (`FG-06`).
- DC Bus Bulk Bank: Low-ESR film/polymer + MLCC bank sized to absorb regenerative braking `dV = 0.5 * L_motor * I^2 / C_bus` without exceeding FET `V_DS_max`. Use `2 oz` (`70 um`) copper or parallel inner pours + via stitching (`>= 1 A / 0.3 mm via`).
