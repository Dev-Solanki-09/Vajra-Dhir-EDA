---
name: ee-highspeed-si-stackup-and-impedance
title: High-Speed Signal Integrity, Stackup & Controlled Impedance
description: Engineer 4L/6L/8L stackups, Hammerstad/IPC microstrip & differential pair geometry (50 Ohm SE, 90 Ohm USB, 100 Ohm LVDS/Eth), intra-pair skew matching, reference plane continuity, and stitching vias.
license: Apache-2.0
tags: [si, impedance, stackup, usb, diff-pair, skew, via-stitching, return-path]
version: 1.0.0
---

# High-Speed Signal Integrity, Stackup & Controlled Impedance

## 1. Controlled Impedance Targets & Reference Continuity
- **Canonical Stackup Recommendation (4-Layer FR-4 `1.6 mm`):** `L1 (Signal/F.Cu)` — `0.1-0.2 mm prepreg` — `L2 (Solid GND)` — `1.06 mm core` — `L3 (PWR/GND)` — `0.1-0.2 mm prepreg` — `L4 (Signal/B.Cu)`. (Never swap L2/L3 away from tight `L1->L2` prepreg!).
- Target impedances & fab validation via `/api/v1/polish/fab-presets` + `trace-impedance-helper`:
  - `50 Ohm` Single-Ended (`RF`, `SPI_CLK >= 50 MHz`, `DDR`)
  - `90 Ohm +/-10%` Differential (`USB 2.0 HS D+/D-`)
  - `100 Ohm +/-10%` Differential (`Ethernet MDI`, `LVDS`, `MIPI CSI/DSI`)
  - `120 Ohm` Differential (`CAN-FD`, `RS-485`)

## 2. Return Path & Skew Discipline
- **Zero split-plane crossings (`FG-09`):** High-speed traces (`rise time <= 3 ns`) MUST have an uninterrupted continuous reference plane on the adjacent layer; crossing a split doubles loop inductance and creates instant EMI failure.
- **Layer transitions:** Every differential pair via transition MUST have two GND **return stitching vias** symmetrically within `1.0 mm` of the signal via pair (`L1 <-> L4`).
- **Intra-pair skew:** Keep `|L_p - L_n| <= 0.15 mm` (USB HS `<= 0.25 mm`, MIPI/HDMI `<= 0.10 mm`) tuned right near the source/mismatch point (never at the far receiver). Back-drill or minimize via stub `<= 0.3 mm` for `> 2 Gbps`.
