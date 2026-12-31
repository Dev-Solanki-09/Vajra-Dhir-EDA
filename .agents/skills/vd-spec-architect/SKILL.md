---
name: vd-spec-architect
description: Author and validate HW-IR system specifications, multi-rail power trees, pinmux contracts, and formal Z3/SymPy invariants prior to PCB layout.
---

# Spec Architect (`vd-spec-architect`)

Use this skill when turning product requirements into verifiable Vajra-Dhīr HW-IR specifications (`system.yaml`, `board_pins.h`, `.ato`, and formal constraints).

## Workflow
1. Define supply rails, sequencing order, quiescent budgets, and worst-case thermal dissipation before selecting silicon.
2. Lock external mechanicals, mounting holes, and critical connector placements first (recorded as `locked = 1` human-owned entities in HW-IR).
3. Formalize electrical contracts for `symbolic-verifier` (Z3 SAT pinmux allocation, SymPy/Pint dimensional analysis, creepage/clearance margins).
4. Record architectural trade-offs and superseding decisions in `DECISIONS.md` and `design_decisions` via `broker.py`.

## Guardrails
- Store planar geometry strictly as signed `i64` nanometers (`1 mm = 1_000_000 nm`) and angles as `i32` millidegrees—never float geometry in SQLite/JSONL.
- Keep all entity IDs UUIDv7 and persist `mcp_task_handles` / `mcp_elicitation_handles` durably before returning `CreateTaskResult`.
- Keep physical fabrication claims honest (`NOT_FABRICATED_0_OF_3` in `docs/CLAIMS_REGISTER.md` without bench reports).
