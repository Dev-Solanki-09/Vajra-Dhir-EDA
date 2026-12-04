---
name: ee-system-architecture-and-power-tree
title: EE System Architecture & Power Tree Engineering
description: Synthesize multi-rail power trees, rail sequencing, mixed-signal ground partitioning, quiescent sleep budgets, and connector pinout contracts from system requirements.
license: Apache-2.0
tags: [power-tree, architecture, sequencing, ldo, buck, inrush, blocks]
version: 1.0.0
---

# EE System Architecture & Power Tree Engineering

## 1. Quantitative Power Budget & Rail Tree Law
- Always sum **worst-case peak + steady-state currents** per rail: `I_rail_req = 1.25 * sum(I_max_load)` (25% thermal/transient headroom).
- Efficiency budget rule: Switching buck efficiency `eta >= 0.88` for step-downs `V_in >= 2 * V_out`; LDOs only when `(V_in - V_out) * I_load <= 0.35 W` or PSRR > 60 dB is mandatory (ADC/PLL/RF rails).
- Inrush & brownout margin: Soft-start capacitance charging `I_inrush = C_total * (dV / dt)` must stay `< 0.75 * I_OCL` of upstream converter or USB VBUS limit (`500 mA` SDP / `3.0 A` Type-C / `5.0 A` PD EPR).

## 2. Power Sequencing & Level-Shift Traps (Footguns)
- **Back-powering prevention (`FG-01`):** Never drive MCU GPIO or I2C lines into an unpowered IC before its `VDD_IO` rail exceeds `0.7 * VDD_nom` unless pins are certified fail-safe high-Z or isolated via series switches / dual-supply translators (SN74AXC4T774).
- **Rail Sequencing:** Core rail (`1.1V`–`1.8V`) before or tracked with IO (`3.3V`), controlled via `PGOOD -> EN` daisy-chaining or dedicated supervisor (TPS3840).

## 3. Vajra-Dhīr Execution Protocol
1. Model blocks & buses in `system.yaml` / `ArchitecturePlannerPanel` and materialize via `hw_patch` (`SYNC_PLAN_BLOCKS`).
2. Check power rollup utilization `< 80%` on every rail before generating `.ato` / schematics.
