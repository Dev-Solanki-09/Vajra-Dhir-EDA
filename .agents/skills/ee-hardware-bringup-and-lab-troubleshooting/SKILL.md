---
name: ee-hardware-bringup-and-lab-troubleshooting
title: First-Power-On Bring-Up Protocol & Bench Fault Isolation
description: "Execute safe smoke-free board bring-up: rail short checks, current-limited bench PSU ramp, ripple/ringing probing with spring ground, thermal camera hot-spot triage, and SWD/WebSerial flashing."
license: Apache-2.0
tags: [bringup, troubleshooting, psu, oscilloscope, short, ripple, thermal, webserial]
version: 1.0.0
---

# Hardware Bring-Up & Bench Troubleshooting Protocol

## 1. Zero-Smoke First Power-On Sequence (Mandatory)
1. **Visual & Continuity Pre-Check (Power OFF):** Inspect QFN/USB-C pins under microscope for solder bridges; measure resistance across EVERY rail to GND (`+3V3`, `+5V`, `VBUS`, `VBAT`). Reject `< 50 Ohm` before applying voltage (account for expected bulk cap charging slope).
2. **Current-Limited Ramp:** Set bench PSU to nominal `V_in` with strict **`100 mA` current limit** (for logic/low-power boards). Watch current draw — an idle buck + unprogrammed MCU should draw `< 25 mA`; immediate CC limiting indicates reversed diode/IC, solder bridge, or backwards TVS.
3. **Thermal & Rail Verification:** Check IR camera / finger-safe touch on LDOs, shunts, and TVS diodes; verify every `TP_*` rail within `+/-3%` before connecting USB host or programming probe.

## 2. Clean Probing & Lab Fix Capture
- Measure SMPS ripple/SW ringing ONLY with **short spring ground clip** on passive 10x probe (`20 MHz` BW limit for ripple, full BW for SW overshoot `< V_abs_max`); long alligator ground leads add `~150 nH` fake ringing!
- Record bench measurements (`DMM`, `Scope`, `Logic Analyzer`, thermal plot) as immutable lab evidence before updating `CLAIMS_REGISTER.md` from `NOT_FABRICATED_0_OF_3`.
