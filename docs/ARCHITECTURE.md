# Architecture Overview — Vajra-Dhīr EDA (`v0.0.6`)

Vajra-Dhīr EDA is a local-first hardware and firmware co-design workspace combining a Rust geometry/state kernel, a Python neuro-symbolic verification layer, and a browser workstation UI served strictly on `127.0.0.1:41900` (with fallback across `41900..41950` and portable `launch.bat` / `launch.command` / `launch.sh` / Tauri desktop shell entrypoints).

## Core Layers

1. **Canonical Hardware IR (`packages/hw-ir`):**
   - Stores schematics, layouts, constraints, BOM variants, pinmux mappings, DRC waivers, and undo journals in SQLite WAL (`i64` nanometers, `i32` millidegrees, UUIDv7 entity identifiers) alongside separated PEC-IR schemas (`003_pec_ir.sql`).
   - Synchronizes deterministic plain-text `vajra.toml` + `locks.toml` Git truth manifests (`packages/vd-daemon/src/git_truth.py`) and enforces human-lock invariants at the SQLite trigger layer via `_tx_actor_ctx` (`KERNEL_LOCK_VIOLATION` on locked edits).
   - Emits compact `< 4 KB` `STATE_DELTA` WebSocket patches (`packages/vd-daemon/src/sync_propagator.py`) and clean isolated `.vdproj/` project directories (`settings_store.py`).
   - Supports deterministic CRDT sync projections and canonical `hw.lock` SHA-256 project digests (`packages/collab`, `packages/hw-ir/src/digest.rs`).

2. **Ring 1 Core Engines (`packages/*`, Apache-2.0 / MIT):**
   - Geometry, spatial indexing, boolean operations, arc offsets, triangulation, and 3D clearance bounds (`cad-geom`), plus multi-objective SA placement & overlap legalizer (`placement-router`).
   - Manufacturing and CAD translation (`panelizer`, `pcb-diff`, `wire-harness`, `cad-transcoder`, `cam-pnp`, `footprint-synth`).
   - Constraints, BOM variants, thermal/power integrity, and silicon/FPGA bridge contracts (`constraint-mgr`, `bom-analytics`, `pdn-solver`, `control-loop`, `silicon-pack`, `sim-compat`).
   - Wasmtime sandbox (`>= 51.0.0`), DLP airgap enforcement, and semantic 3-way HW-IR merge (`wasm-sandbox`, `hw-dlp`, `hw-merge`, `cas-store`).

3. **Python Solver, Verification, Standards & Agent Daemon (`packages/vd-daemon`, `packages/symbolic-verifier`, `packages/standards-engine`, `packages/dfm-dfa-safety`, `packages/kg-brain`, `packages/vajra-bench`):**
   - Exposes REST, SSE agent routes (`Connection: close`), schema-locked SQL queries (`db_queries.py`), epistemic truth gating (`evidence.py`, `UNKNOWN != PASS`), separate-process lock verification (`independent_auditor.py`), revision-bound approvals (`approval_ledger.py`), artifact freshness invalidation (`artifact_graph.py`), and scrypt+AES-GCM / OS keychain secret storage (`agent/vault.py`) exclusively on `127.0.0.1`.
   - Provides lossless KiCad 10 `.kicad_sch` / `.kicad_pcb` bridges (`kicad_sch_compiler.py`, `kicad_bridge.py`), topological HW-IR SPICE compilation (`spice_compiler.py`, `spice_synth.py`, `ngspice_runner.py`), clause-citing IEC 62368-1 / IEC 60664-1 / BIS mains & milled-slot creepage verification (`standards-engine`), silicon errata KB (`errata_kb.py`), conditional firmware co-sync (`firmware_cosync.py`), fail-closed external routing (`router_worker.py`), Pareto DSE / DFMEA / Sim-to-Real helpers (`dse_pareto.py`, `failure_debugger.py`, `sim_to_real.py`), and honest fabrication status (`fab_routes.py`, `NOT_FABRICATED_0_OF_3`).
   - Implements the hardened Hermes progressive `agentskills.io` `SKILL.md` loader (`hermes_bridge.py`), 7-layer closed-loop autonomous orchestrator (`autonomous_loop.py`), token-accurate `budget.json` accounting, child-process env scrubbing (`process_sandbox.py`), `defer_loading: True` plugin MCP tools (`mcp_live_server.py`), 5-repo verified `ecosystem.lock.json` bootstrap (`bootstrap_routes.py`), and `vajra-bench` Suites A–E qualification.

4. **Workstation UI (`apps/workstation`):**
   - React 19.3.1 + TypeScript 7.0.2 + `dockview-react` interface featuring a Canva-style `48px` `StudioDrawerRail.tsx` (`272px` drawer), 6 Affinity Personas (`Plan | Schematic | PCB | 3D | Lab & Sim | Make`), on-demand floating studio windows (`BespokeStudioWindows.tsx`), self-healing `vd.layout.v7` docking layout, WebGL2/Canvas2D KiCanvas Schematic & PCB canvases with Live Net Spotlight and Circuit X-Ray rings, singleton `threeRendererPool` 3D STEP/MCAD viewport (`0` WebGL on Home), `elkjs` schematic layout, `uPlot` waveform plotting, pure-MIT IEEE-1364 VCD viewer, RS-274X Gerber preview, offline Help Center (`F1` / `HelpCenterModal.tsx`), Shortcuts (`?`), and sub-16 ms cross-probing (`packages/crossprobe-bus`).

5. **Ring 2 Isolated Solvers (`WorkerContract` / OCI):**
   - Heavy external tools (`KiCad`, `KiKit`, `openEMS`, `Palace`, `ElmerFEM`, `CalculiX`, `LibreLane`, `Renode`) run out-of-process with `network_mode: none` isolation. See [LICENSE_EXCEPTIONS.md](LICENSE_EXCEPTIONS.md).
