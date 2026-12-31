---
name: ee-dfm-dfa-dft-and-fab-release
title: DFM, DFA, DFT Test Points & Fail-Closed Fab Release Checklist
description: "Prepare bulletproof PCB manufacturing packs: acid traps, solder-mask bridges, BGA/QFN paste apertures, DFT pogo-pin test points, global/India fab capabilities, IPC-2581 verification, and Gate-8 sign-off."
license: Apache-2.0
tags: [dfm, dfa, dft, gerber, ipc2581, panel, jlcpcb, pcbpower, gate8]
version: 1.0.0
---

# DFM, DFA, DFT & Fail-Closed Fab Release Engineering

## 1. Fabrication & Assembly Rules (India + Global EMS)
- Standard 4L capability floor (`JLCPCB`, `PCBWay`, `PCB Power India`, `LionCircuits`):
  - Min trace/space `>= 0.127 mm` (`5 mil`; safe `>= 0.15 mm`), min drill `>= 0.30 mm` (`0.20 mm` surcharge), annular ring `>= 0.125 mm`, board outline clearance `>= 0.35 mm` (`0.50 mm` V-score).
- **DFM / DFA Traps:**
  - `0201`/`0402` tombstoning prevention: Symmetrical copper pad thermal reliefs! NEVER connect one pad of an `0402`/`0603` directly to a massive plane while the other connects to a thin trace!
  - Soldermask sliver: Maintain `>= 0.08–0.10 mm` solder mask web between `0.5 mm`-pitch QFN/TQFP pads (`solder_mask_expansion <= 0.05 mm`).
  - Stencil paste reduction: Split QFN exposed thermal pad paste into 50–65% windowpane grid so solder outgassing doesn't float the IC.

## 2. DFT & Mandatory Gate-8 Sign-Off
- Expose every power rail (`+3V3`, `+5V`, `VBUS`, `GND` loop clip) and `SWD`/`UART`/`BOOT0` on `>= 1.0 mm` test pads on bottom/top accessible side.
- Verify `2581check` validity (`ipc2581_valid == True`), Gerbers (`F.Cu/B.Cu/In*/Mask/Silk/Edge/Drill`), `BOM` + `CPL` rotation parity, panelized fiducials (3 global, 2 local), and **ALWAYS stop fail-closed at Gate-8** (`NOT_FABRICATED_0_OF_3`, human engineer explicit confirmation only).
