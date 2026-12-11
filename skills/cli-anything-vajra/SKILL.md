---
name: cli-anything-vajra
harness_tier: bespoke
backend_integrated: true
description: Agent-native CLI harness for Vajra-Dhir HW-IR SQLite boards, single-writer broker transactions, undo/redo, design decisions, and artifact magic verification.
---

# `cli-anything-vajra`

PEP-420 Click harness (`cli_anything.vajra`) bound directly to `packages/vd-daemon/src/board_store.py` and `broker.py`.

## Commands
- `cli-anything-vajra init-board --db <path> [--seed/--no-seed] [--json]`
- `cli-anything-vajra summary --db <path> [--base-rev <N>] [--dry-run] [--json]`
- `cli-anything-vajra commit --db <path> --ops-json <json> [--base-rev <N>] [--dry-run] [--json]`
- `cli-anything-vajra undo --db <path> [--json]` / `redo`
- `cli-anything-vajra decision add|list --db <path> [--json]`
- `cli-anything-vajra verify-artifact --path <file> --kind <gerber|excellon|step|kicad_pcb|kicad_sch|pdf|ipc2581|gds> [--json]`
- `cli-anything-vajra repl [--db <path>] [--dry-run]`
