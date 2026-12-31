---
name: ee-precision-analog-and-sensor-afe
title: Precision Analog, Op-Amp Stability, ADC Driving & Sensor AFEs
description: "Architect low-noise sensor analog front ends: op-amp GBWP & phase margin with capacitive loads, Kelvin 4-wire shunts, anti-aliasing filters, VREF decoupling, and guard rings."
license: Apache-2.0
tags: [analog, opamp, adc, afe, shunt, kelvin, vref, noise]
version: 1.0.0
---

# Precision Analog & Sensor AFE Engineering

## 1. Signal Conditioning & Op-Amp Stability Laws
- **GBWP Rule:** Closed-loop bandwidth `f_-3dB <= GBWP / (10 * NoiseGain)` for `< 0.5%` gain error at max signal frequency.
- **Capacitive Load Isolation:** Never connect an op-amp output directly to `C_L > 50 pF` without out-of-loop `R_iso` (`10-100 Ohm`) + feedback zero `C_f`, otherwise phase lag causes ringing/oscillation.
- **SAR ADC Charge-Kick Driver:** RC charge bucket `R_flt * C_flt`: `C_flt >= 20 * C_sample` (COG/NP0), settled within `<= 0.5 LSB` inside `t_acq` (`k_settle = (N + 1) * ln(2) * R_flt * C_flt <= t_acq`).

## 2. Current Sensing & Reference Integrity
- Low-ohm shunts (`<= 50 mOhm`): MUST use 4-terminal **Kelvin sense routing** from inside copper pads (`R_sense` solder joint drop dominates at `>1 A`). Filter differential sense inputs (`10 Ohm` + `100 nF` diff + `1 nF` CM C0G).
- `VREF` & Analog VDD: Star-tap or ferrite/LDO-isolated `AVDD`, local `100 nF + 4.7 uF` close to pin, solid `AGND/DGND` single reference plane unless `>16-bit` split star-point is justified. Keep high `dV/dt` digital clocks `>= 3 * H_dielectric` away from high-impedance nodes (`>100 kOhm`) or enclose with driven guard rings.
