---
name: ee-mcu-soc-sbc-minimum-systems
title: MCU, SoC & SBC Carrier Minimum System Checklists
description: "Eliminate bring-up bricks on STM32, RP2040, ESP32-S3, nRF52, i.MX, and RPi CM4/Jetson carrier boards: decoupling grids, NRST/BOOT0 strapping, HSE crystal load caps, USB PHY, and SWD/JTAG."
license: Apache-2.0
tags: [mcu, stm32, esp32, rp2040, cm4, crystal, decoupling, boot0, swd]
version: 1.0.0
---

# MCU, SoC & SBC Carrier Minimum Systems

## 1. Power, Decoupling & Strapping Checklist (`FG-07`)
- Every single `VDD`/`VDDA`/`VDDIO` pin MUST have a dedicated `100 nF` X7R (`<= 2 mm` away) + shared `4.7 uF`/`10 uF` bulk cap per side. Tie `VBAT` to `VDD` (or coin cell), NEVER floating.
- **`BOOT0` / Strapping Pins:** Explicit `10 kOhm` pulldown on STM32 `BOOT0` (or pull-up button); verify ESP32-S3 `GPIO0`/`GPIO45`/`GPIO46` strapping resistors do not conflict with attached sensors/LEDs at reset!
- **`NRST` Network:** External `100 nF` C0G to GND + `10 kOhm` pull-up (if open-drain) + debug header access; route away from SW_NODE.

## 2. HSE/LSE Crystal Load Capacitance Formula
- Exact C0G load capacitors:
  `C_L1 = C_L2 = 2 * (C_L_crystal - C_stray)` where `C_stray ~= 2.5 - 4.0 pF` (pin + trace).
- Surround crystal & `C_L1/C_L2` with a clean local GND island tied back to MCU ground at ONE quiet point; keep inner copper layers VOID directly under crystal pads (`32.768 kHz` & high-MHz) to avoid stray shunt capacitance!

## 3. SBC Carriers (`CM4`, `Jetson Orin Nano`, `ESP32` Modules)
- Enforce module keepout/antenna clearance zones (`>= 10 mm` copper void under PCB trace antennas); verify 3.3V/5V carrier power sequencing (`CM4 GLOBAL_EN` / `Jetson POWER_EN`) and ESD arrays (`USBLC6-2SC6`) on every exposed USB/HDMI/Ethernet port.
