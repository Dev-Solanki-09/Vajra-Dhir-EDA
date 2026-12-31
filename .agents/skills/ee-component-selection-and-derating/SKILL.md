---
name: ee-component-selection-and-derating
title: Component Selection, MLCC DC-Bias & Voltage/Thermal Derating
description: "Enforce AEC-Q200 / commercial derating rules: MLCC DC-bias capacitance collapse (X5R/X7R/C0G), resistor pulse/power derating, TVS clamping margin, and Basic vs Extended EMS feeder cost minimization."
license: Apache-2.0
tags: [derating, mlcc, dc-bias, bom, jlcpcb, basic-feeder, tvs, resistor]
version: 1.0.0
---

# Component Selection & Quantitative Derating Rules

## 1. Capacitor DC-Bias & Ripple Derating (`FG-02`)
- **NEVER trust nameplate MLCC uF at rated DC bias:**
  - Class 2 X5R/X7R in `0402`/`0603`: At `V_DC = 0.5 * V_rated`, effective capacitance drops **40%–70%** (`C_eff <= 0.45 * C_nom`). Use voltage rating `>= 2.0 * V_max_rail` (`50V` for `12V-20V` USB-PD VBUS; `16V`/`25V` for `5V`; `10V`+ for `3.3V`) or move up to `0805`/`1206` case.
  - Compensation loops, RC timing, oscillators, and RF matching MUST use **C0G/NP0** (`<= +/-30 ppm/°C`, 0% DC-bias loss).
- Electrolytic/Polymer Bulk: Ripple current `I_rms_applied <= 0.7 * I_rms_rated`, temperature `T_ambient + dT_ripple <= T_max - 20°C` (105°C cap -> max 85°C ambient).

## 2. Resistor & Semiconductor Stress Floors
- Resistors (`FG-08`): Steady dissipation `P = I^2 * R = V^2 / R <= 0.50 * P_rated` (`<= 0.05 W` on `0603` `0.1W`, `<= 0.03 W` on `0402`). Peak working voltage `<= 0.7 * V_max_elem` (`50V` for `0402`, `75V` for `0603`, `150V` for `0805`).
- MOSFET/Diode switching margin: `V_DS(max) >= 1.5 * (V_in_max + V_ring)`, `I_D(cont) >= 2.0 * I_RMS`, `T_j <= 115°C` (`0.75 * 150°C`).
- TVS Clamp Selection: `V_RWM >= 1.1 * V_bus_max_tol`, `V_CLAMP_max < 0.85 * V_abs_max_downstream`.

## 3. Production Cost & Availability Optimization
- Prefer JLCPCB/India EMS **Basic** library passives (`$0` feeder setup fee vs `$3.00` Extended per unique reel), active lifecycle (`not NRND/EOL`), stock `>= 10x` build volume, and `>= 1` pin-compatible alternate.
