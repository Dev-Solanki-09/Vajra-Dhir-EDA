---
name: cli-anything-kicad
harness_tier: bespoke
backend_integrated: true
description: Agent-native CLI harness for KiCad 10 3-channel bridge status, Windows Named Pipe PCB-Editor IPC discovery, headless ERC/DRC, and verified STEP export.
---

# `cli-anything-kicad`

PEP-420 Click harness (`cli_anything.kicad`) bound directly to `packages/vd-daemon/src/kicad/cli_runner.py`.

## Commands
- `cli-anything-kicad status [--cas-dir <dir>] [--json]`
- `cli-anything-kicad probe-ipc [--timeout-ms <ms>] [--json]`
- `cli-anything-kicad erc --sch <file> [--cas-dir <dir>] [--json]`
- `cli-anything-kicad drc --pcb <file> [--cas-dir <dir>] [--json]`
- `cli-anything-kicad export-step --pcb <file> [--out <step>] [--cas-dir <dir>] [--json]`
- `cli-anything-kicad repl`
