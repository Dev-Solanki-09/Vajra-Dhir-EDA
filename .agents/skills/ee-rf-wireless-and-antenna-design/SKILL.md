---
name: ee-rf-wireless-and-antenna-design
title: RF Wireless Layout, Pi-Matching Networks & Antenna Keepouts
description: "Design 2.4 GHz BLE/Wi-Fi, Sub-GHz LoRa, and GNSS RF front ends: CPWG 50 Ohm feeds, Pi/L impedance matching pads, lambda/20 via fences, and strict copper keepouts."
license: Apache-2.0
tags: [rf, antenna, pi-match, ble, wifi, lora, gnss, cpwg, via-fence]
version: 1.0.0
---

# RF Wireless & Antenna Engineering

## 1. 50-Ohm Coplanar Waveguide (CPWG) & Via Fences
- All RF feeds (`IC RF_OUT` -> Pi-match -> U.FL/SMA/Chip Antenna) MUST be 50-Ohm CPWG referenced to adjacent `L2 GND` with ground flood gap `G >= 0.25 mm` and dual-row GND **via stitching** spaced `<= lambda / 20` (`<= 3.0 mm` at `2.4 GHz`, `<= 1.5 mm` at `5.8 GHz`).
- **Always populate a 3-element Pi-match (`C_shunt1 - L/C_series - C_shunt2`, `0402` C0G)** directly at the antenna feed (`R/C` placeholders DNP or `0 Ohm` jumper initially) so VNA tuning requires zero board re-spin.

## 2. Antenna Keepouts & Harmonic Suppression
- **Strict Keepout (`FG-10`):** Zero copper pours, zero ground planes, zero traces, zero silkscreen/soldermask over PCB Meander/IFA or under Chip antennas across ALL layers (`L1..Ln`), extending into enclosure clear zone (no metal screws/batteries within `15 mm`).
- **Module Placement:** Position ESP32/nRF52 antenna overhang off the PCB edge per datasheet footprint; avoid noisy buck inductors or USB traces within `10 mm` of GNSS L1 (`1575.42 MHz`) LNA input.
