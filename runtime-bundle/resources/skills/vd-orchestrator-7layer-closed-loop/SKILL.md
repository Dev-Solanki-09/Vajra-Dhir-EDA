---
name: vd-orchestrator-7layer-closed-loop
title: Vajra-Dhīr 7-Layer Closed-Loop Autonomous Engineering Protocol
description: Orchestrate the 7-layer autonomous hardware pipeline (Spec -> BOM -> ERC/Z3 -> SPICE -> Lock-Safe Layout -> Firmware -> Fab/Gate-8) with pre-edit dual checkpoints and oscillation detection.
license: Apache-2.0
tags: [orchestrator, 7layer, autonomous, checkpoint, gate8, oscillation, hermes]
version: 1.0.0
---

# Vajra-Dhīr 7-Layer Closed-Loop Autonomous Engine

## 1. Mandatory Execution Order (`L1 -> L7 -> Pause @ Gate-8`)
1. Always save a **Dual Checkpoint** (`create_dual_checkpoint`) before modifying any unlocked schematic, `.ato`, firmware, or layout file.
2. Execute Layers strictly sequentially (`L1 Spec -> L2 BOM -> L3 ERC/Z3/Auditor -> L4 SPICE/PDN -> L5 Lock-Safe PCB/MCAD -> L6 Firmware HAL -> L7 Fab Pack & Typst Dossier`).
3. **Hard Oscillation Guard:** If the same finding/tool error repeats `>= 3` times without converging (`oscillation_halted == True`), STOP autonomous retries immediately and report exact root cause to the human engineer.

## 2. Non-Negotiable Safety Invariants
- Never bypass `locked = 1`: If any repair targets a human-locked entity, allow SQLite triggers to raise `KERNEL_LOCK_VIOLATION` and emit a **Violet Ghost Proposal** card (`proposal_card`) for human review.
- Never fabricate physical test results and ALWAYS halt at Gate-8 (`release_authorized = False`) awaiting explicit human confirmation.
