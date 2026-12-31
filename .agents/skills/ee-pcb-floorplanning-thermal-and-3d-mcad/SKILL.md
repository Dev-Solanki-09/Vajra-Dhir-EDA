---
name: ee-pcb-floorplanning-thermal-and-3d-mcad
title: PCB Floorplanning, Thermal Vias, Heat Spreading & 3D MCAD Co-Design
description: "Execute clean mechanical-first PCB floorplanning: human lock critical connectors/mounts, size thermal via arrays for QFN/DPAK dissipation, avoid mechanical 3D collisions, and respect courtyard spacing."
license: Apache-2.0
tags: [pcb, floorplanning, thermal, vias, mcad, step, courtyard, lock]
version: 1.0.0
---

# PCB Floorplanning, Thermal & 3D MCAD Engineering

## 1. Mechanical-First & Human Lock Workflow
1. Place mounting holes (`M2.5`/`M3` with `>= 2.5x` annular keepout for screw head), USB/power/IO connectors along board edges FIRST, then immediately lock them (`L` -> `locked = 1`) so automated routers/placers cannot shift mechanical datums.
2. Partition board into clean functional rooms: **Power Input/SMPS** (isolated in corner near DC input), **Digital/MCU Core**, **Sensitive Analog/RF** (shielded away from SW_NODE), **High-Speed Connectors**.

## 2. Thermal Dissipation & Via Arrays
- Exposed thermal pads (`QFN-EP`, `DPAK`, `TO-252`, `SOIC-EP`) MUST have a gridded array of `0.30 mm` drill / `0.60 mm` pad thermal vias (`1.0-1.2 mm` pitch) tented on opposite side (`GND`) into solid internal/bottom copper planes (`~12-15°C/W` per 9-via array in `1.6mm` 4L PCB).
- Keep temperature-sensitive components (crystals, `VREF`, Li-Ion NTC, `V_out` caps) **`>= 8 mm` away** from power inductors, shunts, and LDO heat zones; confirm via `/api/v1/thermal/fem` + `/api/v1/pdn/solve`.

## 3. 3D Clearance & Enclosure Verification
- Maintain minimum component courtyard-to-courtyard spacing `>= 0.25 mm` (`>= 0.5 mm` around tall connectors/electrolytics for pick-and-place nozzle head) and run `/api/v1/mcad/clearance-drc` (`>= 0.5 mm` Z-clearance to enclosure lid & walls).
