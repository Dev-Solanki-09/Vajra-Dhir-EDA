---
name: ee-emc-emi-esd-and-safety-isolation
title: EMC/EMI Mitigation, ESD Clamping & High-Voltage Safety Isolation
description: Prevent radiated/conducted EMC failures, apply IEC 61000-4-2 ESD protection at every external connector, and enforce IEC 60664 / 62368-1 mains/HV creepage and clearance.
license: Apache-2.0
tags: [emc, emi, esd, tvs, creepage, clearance, isolation, iec60664, choke]
version: 1.0.0
---

# EMC/EMI, ESD & High-Voltage Safety Isolation

## 1. Connector ESD & Common-Mode Chokes
- Every off-board port (`USB`, `CAN`, `RS-485`, `GPIO headers`) MUST have low-capacitance TVS/ESD protection placed **within `<= 5 mm` of the connector pin** BEFORE any series resistor or IC (`C_ESD <= 1 pF` for USB HS, `<= 15 pF` for CAN). Route signal **through** the TVS pad (`flow-through`), never on a long T-stub!
- Place common-mode chokes (`90/120 Ohm` @ 100 MHz) at `USB`/`CAN`/`RS-485` ingress; use ferrite beads only where `I_dc * R_dc` + saturation current (`I_sat > 2 * I_max`) and anti-resonance (`Z_max` damped with parallel `1-2 uF` + `1 Ohm` ESR) are verified.

## 2. High-Voltage Creepage & Clearance (IEC 60664-1 / 62368-1)
- Minimum Pollution Degree 2 PCB spacing (`CTI >= 400V` FR-4):
  - `<= 50 Vrms / 60 VDC` (SELV): Clearance `>= 0.2 mm`, Creepage `>= 0.4 mm`
  - `120-250 VAC` Basic Insulation: Clearance `>= 2.0 mm`, Creepage `>= 2.5 mm`
  - `250 VAC` Reinforced / Mains-to-User SELV: Clearance `>= 4.0 mm`, **Creepage `>= 5.0 mm–6.4 mm`** (add `>= 1.5 mm` milled FR-4 slots where physical spacing is tight).
- Zero floating copper islands anywhere on PCB (tie pours cleanly to GND or remove!).
