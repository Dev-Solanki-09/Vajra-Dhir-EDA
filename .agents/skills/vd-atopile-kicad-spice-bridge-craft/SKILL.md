---
name: vd-atopile-kicad-spice-bridge-craft
title: "Universal Semantic Hub: atopile <-> KiCad 10 <-> SPICE Bridge Craft"
description: Author clean surgical atomic TX_COMMIT patches keeping atopile `.ato` source, KiCad 10 `.kicad_pcb`/`.kicad_sch`, SQLite `i64` nm tables, Firmware headers, and SPICE netlists synchronized.
license: Apache-2.0
tags: [atopile, kicad10, tx-commit, sync-propagator, uuidv7, i64-nm]
version: 1.0.0
---

# Universal Semantic Hub Bridge Craft

## 1. Single Source of Truth Rules
- Represent ALL coordinates strictly as signed **`i64` nanometers** (`1 mm = 1_000_000 nm`) and angles as signed **`i32` millidegrees** (`0 .. 360000`) with RFC 9562 **UUIDv7** identifiers.
- Mutate geometry, values, pins, and plan blocks ONLY through atomic `commit_tx` (`/api/v1/tx/commit`) with explicit `_tx_actor_ctx` (`human` / `agent` / `cubo`), preserving full undo/redo snapshots and 5-second echo suppression against external KiCad edits.
- When editing `.ato` or `system.yaml`, ensure `sync_propagator` propagates value/pin changes deterministically to `.kicad_pcb`, `.kicad_sch`, `firmware/include/board_pins.h`, `sim/wiring.json`, and SPICE synthesis with zero stale artifacts.
