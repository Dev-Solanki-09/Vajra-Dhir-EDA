---
name: ee-battery-bms-and-ultralow-power
title: Li-Ion/LiFePO4 Battery BMS, Protection & Ultra-Low-Power Design
description: "Design safe battery systems: CC/CV chargers, DW01/BQ protection FETs (OV/UV/OC/NTC), reverse polarity MOSFETs, power-path ideal diodes, and sub-10 uA deep-sleep leakage budgeting."
license: Apache-2.0
tags: [battery, bms, lipo, ntc, sleep, ultralow-power, reverse-polarity, charger]
version: 1.0.0
---

# Battery BMS & Ultra-Low-Power Engineering

## 1. Safety First: Protection & Thermal Cutoffs
- **Never connect Li-Ion/LiPo without 2-layer protection:** IC supervisor (`DW01`/`BQ2970`) + back-to-back N-MOSFETs (`OVP <= 4.25V +/-25mV`, `UVP >= 2.8V-3.0V`, `OCP`, short-circuit) AND JEITA **NTC 10k thermistor** thermally bonded to cell (`0°C–45°C` charge window; NEVER charge Li-Ion below `0°C`!).
- Input reverse-polarity protection (`<= 20V`): Low-`R_DS(on)` P-MOSFET high-side (`V_GS` protected with `12V-15V` Zener + `100k` if `V_in > V_GS_max`) or ideal diode controller (`LM74700`). Avoid Schottky drops on low-voltage battery paths where thermal dissipation wastes capacity.

## 2. Sub-10 uA Sleep Leakage Budget
- Sum EVERY quiescent path across sleep domain:
  - Voltage dividers: `R_top + R_bottom >= 1 MOhm` OR gated via high-side P-FET enable (`< 0.1 uA` off).
  - Pull-up/pull-down leakage & GPIO states: Ensure MCU firmware parks unused pins as `ANALOG` (Schmitt triggers disabled) and avoids external pull-ups fighting opposite sleep levels.
  - Check capacitor leakage current on high-value electrolytics (can dominate `5-20 uA` in `100uF` Al caps -> use X5R/X7R or Tantalum Polymer for low `I_leak`).
