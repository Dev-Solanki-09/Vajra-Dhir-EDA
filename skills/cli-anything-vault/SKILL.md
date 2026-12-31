---
name: cli-anything-vault
harness_tier: bespoke
backend_integrated: true
description: Agent-native CLI harness for Vajra-Dhir DuckDB Part Vault indexing, read-only part lookup, pin parity verification, and datasheet abs_max_mv electrical bounds.
---

# `cli-anything-vault`

PEP-420 Click harness (`cli_anything.vault`) bound directly to `packages/part-vault/src/vd_part_vault/`.

## Commands
- `cli-anything-vault seed --db <path> [--dry-run] [--json]`
- `cli-anything-vault search --db <path> [--query <text>] [--limit <N>] [--json]`
- `cli-anything-vault verify-pins --pins <p1,p2> --pads <p1,p2,EP1> [--json]`
- `cli-anything-vault check-voltage --applied-mv <mV> --abs-max-mv <mV> [--pin <name>] [--json]`
- `cli-anything-vault repl`
