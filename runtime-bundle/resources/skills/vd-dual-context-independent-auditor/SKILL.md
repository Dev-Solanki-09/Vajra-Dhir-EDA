---
name: vd-dual-context-independent-auditor
title: Dual-Context Independent Hardware Auditor Discipline
description: Run unbiased fresh-context hardware verification against active database state, footgun rules, SPICE ratings, and human locks to catch confirmation bias or hidden regressions.
license: Apache-2.0
tags: [auditor, dual-context, verification, footguns, locks, review]
version: 1.0.0
---

# Dual-Context Independent Hardware Auditor

## 1. Fresh-Context Verification Rules
- Never judge design correctness solely from authoring conversation memory — always read fresh canonical SQLite state (`hw_inspect` / `collect_unified_diagnostics`), latest SPICE metrics, and actual file artifacts (`board_pins.h`, `.kicad_pcb`, `ipc2581.xml`).
- Verify EVERY item quantitatively:
  1. Count of `locked = 1` human entities untouched by agent writes (`0` lock bypasses).
  2. Count of critical EE footgun errors (`== 0`: I2C pull-ups, buck hot-loop, MLCC derating, resistor wattage `<= 0.5*P_rated`, crystal strays).
  3. Trace/clearance against active fab preset & IPC-2581 structure validity.
  4. Honest hardware status (`NOT_FABRICATED_0_OF_3` unless physical lab reports exist).
