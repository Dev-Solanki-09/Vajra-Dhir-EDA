---
name: ee-power-electronics-smps-and-usbc-pd
title: SMPS Buck/Boost Design, Stability Loops & USB-C PD Negotiation
description: Design non-isolated buck/boost/LDO converters with exact inductor sizing, Bode phase/gain margin verification (>=45 deg / >=10 dB), tight SW_NODE hot-loops, and USB-C PD Sink/Source CC1/CC2 compliance.
license: Apache-2.0
tags: [smps, buck, boost, bode, phase-margin, usbc-pd, ch224k, tps54302, inductor]
version: 1.0.0
---

# Power Electronics: SMPS & USB-C PD Engineering

## 1. Inductor, Saturation & Switching Node Laws
- Inductor sizing target ripple ratio `r = dI_L / I_out_max` in `0.25 .. 0.40`:
  `L = V_out * (V_in - V_out) / (V_in * f_sw * r * I_out_max)`
- **Saturation Margin (`FG-03`):** `I_sat(L) >= 1.35 * (I_out_max + dI_L / 2)` at `100°C` core temperature (ferrite `I_sat` drops ~15-20% hot). Prefer shielded ferrite/metal-alloy cores to contain EMI.
- **Hot-Loop Geometry:** `C_in` -> `U_SW` (`VIN`/`GND` pins) loop perimeter MUST be `<= 3.0 mm` on the same top/bottom layer with `>= 3` return GND vias directly under input/IC ground pads. Never place vias in high `di/dt` loop unless paralleled cleanly.

## 2. Control-Loop Stability & Output Ripple
- Verify SMPS Type-II/Type-III or COT ripple injection via `/api/v1/smps/bode-calc` and `ngspice` `.tran`+`.ac`:
  - Crossover `f_c <= f_sw / 6` (typical `f_sw / 10`).
  - Phase Margin **`PM >= 45 deg`** (ideal `55-70 deg`), Gain Margin **`GM >= 10 dB`**.
  - Account for effective X7R `C_eff` (NOT nameplate `C_nom`!) inside stability calculations.

## 3. USB-C PD Sink / Source Contract (`FG-04`)
- Sink-only 5V legacy: Dedicated **`5.1 kOhm +/-1%` Rd resistor on EACH** of `CC1` and `CC2` separately to GND (NEVER tie CC1 and CC2 to one shared 5.1k resistor — violates cable orientation / VCONN).
- USB-PD (`CH224K`, `TPS25750`, `STUSB4500`): `CC1`/`CC2` clamp diodes tolerant to 24V VBUS short-to-adjacent-pin fault; `VBUS` bidirectional TVS rated for negotiated PDO max voltage (`V_RWM >= 22V` for 20V PD; `>= 55V` for 48V EPR).
