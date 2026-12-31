# Changelog

All notable changes to Vajra-Dhīr EDA will be documented in this file.
The format is based on Keep a Changelog.

## [0.0.9] - 2026-12-31 (`v0.0.9-pre Alpha`)

> **Hardware Fabrication Status:** `NOT_FABRICATED_0_OF_3` (`S10.01` and `S10.02` remain strictly `PENDING` until physical PCBs are fabricated and bench-verified).

### Added
- **Unified Studio Shell, Editors & 3D Assembly (`S6.01 → S6.04`):** Pure zero-DOM-sink `apps/desktop/src/` modules (`shellModel.ts` 14 menus / 8 `Alt+1..8` keep-alive personas / 6 pie menus / Okabe-Ito WCAG themes, `hudGhosts.ts` 6 live exact-`bigint`-nm HUD ghosts & 1-drag=1-undo, `editorsAndWizards.ts` IPC-7351B/C & IPC-7525 QFN stencil & 9-tab PCB calc, `codeAndConstraintEngine.ts` Monaco LRU-8 & `<16 ms` 5k-net Constraint Manager in `1.20 ms`, `viewport3dAndAssembly.ts` single-renderer cap & `occt-import-js` 60 s idle kill & 4-domain PR diff & `SystemAssembly` DAG), plus live regenerated `cli/vd_cli/` hitting **`321/322` (`99.7%`)** release parity (`renode` honestly `UI_ONLY_PENDING_CLI` / `S8.04`).
- **Atopile, Pint/Z3/pypdfium2 EE Rules & Hybrid Routing (`S7.01 → S7.04`):** Honest `ATO_TELEMETRY=0` `adapters/atopile.py` with unidirectional `pinmap.json` reconciler, `services/vd-host/ee_rules/` (Pint electrical/MLCC DC-bias, thermal Arrhenius, ESD/Pre-EMC, `2^k` WCCA, Z3 `RSMRST# -> PLT_RST#`, bounded `pypdfium2` errata RAG — `18/18` poisoned boards caught, `0` FP on `5` clean boards), proposer-only `adapters/krt.py` + live `FreeRouting 2.6.0` / `KiCad 10.0.8 --refill-zones`, and Hammerstad-Bekkadal 2D copper roughness Z₀ correction (`vd-placer` + `vd-cad-geom`).
- **Multi-Physics, IDX, Z3 Pinmux & HIL Adapters (`S8.01 → S8.05`):** Honest fail-closed probes for unstaged optional external engines (`ENGINE_UNAVAILABLE`) paired with real local physics/math implementations: Touchstone SVD passivity/reciprocity, complex RLC AC PDN & DC IR-drop nodal solver, FDTD CFL stability, S2P IL/RL/group-delay/eye opening, RSS clash (`>= 0.292 mm`) & ProSTEP IDX XML round-trip, Steinberg `fn >= 290 Hz` screen, remote OpenFOAM `v2612` key-only guard, Renode/Verilator manifests, pogo Test-Jig pitch validator, and Z3 bijective pinmux → synchronized `board_pins.h` / `board_pins.rs`.
- **Manufacturing, Compliance, 100+20 Catalogs & EvalOps (`S9.01 → S9.03.c`):** 6 fab presets (`registry/fabs/`), IPC-2581 XML + `vd-ci` SHA-256 manifest, DOE A–D + SHA-256 hash-chained `EcoLedger` + exact `Cp`/`Cpk` + FA photo pinning, InvenTree `>= 1.8.0` CVE-2026-161174 guard + CycloneDX 1.5 SBOM + live Typst `0.15.1` BIS/WPC/TEC/CPCB/FCC/CE/UL checklist PDF, `100` blocks + `20` SBC/SoM templates (`CC0-1.0`, `NOT_FABRICATED_0_OF_3`), `14/14` EvalOps (`E01–E14`), `5,000`-pad SQLite WAL stress + backup/wipe/restore SHA-256 drill + `.vd-replay.zip`, `.github/workflows/release-installers.yml`, and headless Chrome 21-state darkroom matrix.

### Known Honest Gaps
- Staged `.vd-runtime/py314/Scripts/ato.exe` exits `-1073741795` (`0xC000001D` illegal instruction on host CPU) — reported honestly as `ENGINE_CRASHED`.
- Optional external Stage 8 binaries (`xyce`, `vacask`, `qucs-s`, `palace`, `openEMS`, `elmer`, `ccx`, `renode`, `verilator`, `yosys`, `sby`, `probe-rs`, `sigrok-cli`, `openocd`, `freecad`, `foamRun`) and `krt`/`kikit`/`ibom`/`2581check`/`wireviz` are not staged locally — all return `ENGINE_UNAVAILABLE`.
- License unified to `GPL-3.0-or-later` (`LICENSE`).

## [0.0.8] - 2026-12-07

### Added
- **Narad Agent `v0.0.1` (`packages/narad-core`, `narad_routes.py`):** Implemented `NaradLoop`, 3-layer `MemoryManager` (FTS5 + `/compress` + `MEMORY.md` approval gating), `SkillRegistry`, ICM 5-form context orchestration (`icm.py` + `walk_test()`), 6 specialized EE subagents (`ee_subagents.py` including ADR-005 isolated `Narad-Auditor`), parallel `.vd-worktrees/<thread_id>/` snapshots, `hw_merge` Violet Ghost lock preservation, and `ArtifactStore` inline comments.
- **Dual-Mode Workstation & 38-Module Command Palette (`apps/workstation`):** Unified `StudioWorkspace` (`vd.layout.v7`), shared `AppShell` (`TopBar`/`StatusBar`), Mode B `NaradMissionControl` (`MissionSidebar`, `ThreadFeed`, `ReviewWorkbench`, `WorktreeMergeBar`), `SpecialistModals.tsx`, Okabe-Ito tokens (`tokens.css`), and all 38 backend modules wired into `Ctrl+K` (`paletteRegistry.ts`, `commandBus.ts`).
- **7-Layer `.vd-board/` Digital Twins & Marketplace (`packages/vd-board-packs`, `board_pack_routes.py`, `BoardMarketplaceModal.tsx`):** Added bare-pad validator (`F.CrtYd`/`F.SilkS`/`F.Fab` + 1:1 pin-pad bijection), 20 SBC/MCU board packs (`Arduino UNO R3/Nano/Mega/Due`, `RPi 1/2/3/4/5 & HAT+`, `RPi Pico/W/2`, `ESP32/S3`, `STM32 Nucleo-64/BluePill`, `Teensy 4.1`, `BeagleBone Black`, `Jetson Orin Nano`), and lossless `.vdz` share bundles (`vdz_bundle.py`).
- **Extended Physics & Adversarial CI (`footgun_engine.py`, `cosim_engine.py`, `hardware_test_runner.py`, `test_poison_boards_ci.py`, `registry/fabs/oshpark.toml`):** Implemented `FG-11..25` rules, firmware-to-SPICE co-simulation, declarative `hardware_tests.yaml`, OSH Park fab profile, 38-case adversarial poison-board & `.vdz` CI suite, 16-gate Playwright + daemon signoff (`scripts/test-dual-mode-narad-complete.py`), and `scripts/verify-truth.py`.
- **Rust `vd kernel` Bridge, Tauri v2 Bootstrap & Portable Docker (`packages/cli`, `apps/tauri-shell`, `vd_kernel_bridge.py`, `docker/Dockerfile.portable`):** Added `vd kernel <op>` JSON stdin/stdout bridge with Python fallback and `get_daemon_bootstrap` (`HttpOnly` cookie exchange + Windows process-tree teardown).

### Changed & Fixed
- **Unified Schema, MCP Proxy & Read Concurrency (`001_init.sql`, `005_durable_control_plane.sql`, `packages/mcp-gateway/src/server.ts`, `daemon.py`, `yamlSync.ts`):** Consolidated migrations, replaced MCP gateway mock with stdio->HTTP proxy, added thread-local RO SQLite WAL connections (`get_ro_connection`), bounded WebSocket framing (`1 MiB`), strict fail-closed `yamlSync.ts`, scrubbed `X-Request-Id` logs, and removed `apps/prototype-gui/`, `apps/desktop/`, and `shims/zustand.ts`.

## [0.0.7] - 2026-12-04

### Added
- **Reactive Event Bus & KiCad 10 Bridge Decomposition (`reactive_bus.py`, `kicad/{sexpr,cst_store,pcb_sync,sch_sync,cli_runner}.py`):** Added bounded-queue pub/sub SSE streaming (`/api/v1/events/stream`, `tx.committed`, `drc.completed`), split the 2,380-line KiCad bridge into focused modules behind a `<190`-line facade, and enabled `--refill-all-zones` in `KiCad10Bridge.run_drc`.
- **Parasitic-Coupled SPICE & CAM-to-Netlist Parity (`spice_compiler.py`, `cam_parity.py`):** Added `i64` nm copper trace/via RL extraction (`extract_hwir_net_parasitics`) and RS-274X Gerber / Excellon drill parity verification (`verify_cam_netlist_parity`).
- **Zero-Hallucination KG Contract, Z3 Firmware Sync & Datasheet/3D Clash (`catalog_store.py`, `sync_pins.py`, `datasheet_quarantine.py`, `req_feasibility.py`, `clash_3d.py`):** Added fail-closed `verify_part_pin_contract`, Z3-verified `validate_and_reverse_sync_board_pins`, `pdfplumber` coordinate-preserving citations, `pint`+Z3 feasibility solving, and `i64` nm 3D enclosure clash detection.
- **Principal-EE Analysis, ECO Diffing & M1 Fab-Readiness (`wcca_engine.py`, `power_safety.py`, `emc_analog_audit.py`, `reliability_dru.py`, `avl_cpl.py`, `eco_diff.py`, `physics_overlays.py`, `m1_fab_readiness.py`):** Added EVA/RSS/Monte-Carlo WCCA, power sequencing & ESD back-powering checks, 44-rule EMC + analog noise budget, `.kicad_dru`/DFMEA/Arrhenius FIT, multi-variant AVL/CPL normalization, semantic ECO diffing + bring-up runbooks, 2D/3D SI/PI/Thermal overlays, and M1 `VD-BRD-001..003` software fab-readiness audits (`NOT_FABRICATED_0_OF_3`).

### Security & Hardening
- **Fail-Closed Auth, SQLite Serialization, Body Caps & Egress Guard (`auth_middleware.py`, `db_tx.py`, `egress_guard.py`, `hw-dlp`, `static_server.py`):** Enforced fail-closed `VD_SESSION_TOKEN` + single-use exchange-code auth, `RLock` + `BEGIN IMMEDIATE` `_tx_actor_ctx` transaction isolation, bounded request bodies (`413`), SSRF-resistant loopback egress checks, and removed `'unsafe-eval'` from `STEP_WORKER_CSP`.
- **Workstation Ergonomics & Accessibility (`ScrubInput.tsx`, `StudioDrawerRail.tsx`, `dataProvenance.ts`):** Added synchronous window-level pointer drag tracking in `ScrubInput`, `aria-pressed` state attributes on outliner lock/visibility controls, and 6-state data provenance isolation.

### Changed
- **Relicense Monorepo to `AGPL-3.0-only` (`LICENSE`, `package.json`, `Cargo.toml`, `pyproject.toml`, `README.md`):** Updated the repository license to GNU Affero General Public License v3.0 (`AGPL-3.0-only`) across root and workspace manifests.
- **Schema Unification & Repository Hygiene (`0004_unify.sql`, `.editorconfig`, `.github/dependabot.yml`, `.gitignore`):** Unified SQLite HW-IR migrations, added `.editorconfig`, Dependabot config, and feature-request form, and excluded generated `graphify-out/` artifacts from Git tracking.

## [0.0.6] - 2026-11-28

### Added
- **Plain-Text Git Truth & Lossless KiCad Compilers (`git_truth.py`, `kicad_sch_compiler.py`, `003_pec_ir.sql`):** Added deterministic `vajra.toml` + `locks.toml` manifest synchronization across all 3 reference boards (`designs/*`) and `fixtures/golden-buck-mcu/`, separated PEC-IR SQLite schemas (`packages/hw-ir/schema/003_pec_ir.sql`), and implemented a lossless S-expression schematic compiler (`kicad_sch_compiler.py`) alongside hardened Channel A/B PCB sync (`kicad_bridge.py`).
- **Topological SPICE Graph Compiler & Multi-Objective Placement (`spice_compiler.py`, `spice_synth.py`, `placer.rs`):** Replaced template-only fallbacks with circuit-graph SPICE compilation (`spice_compiler.py`), 5-tier model fidelity badges, real fault injection (`short` / `open` handling), and Rust simulated-annealing placement + overlap legalizer (`placer.rs`).
- **Standards Engine, Silicon Errata KB & Conditional Co-Sync (`standards-engine`, `errata_kb.py`, `firmware_cosync.py`):** Added clause-citing IEC 62368-1 / IEC 60664-1 / IPC-2221B / BIS tropical mains and milled-slot creepage evaluation (`packages/standards-engine`), silicon errata + tribal knowledge base (`packages/kg-brain/src/errata_kb.py`), and conditional firmware co-sync helpers (`firmware_cosync.py`).
- **Token-Accurate Accounting, Pareto DSE & Engineering Triage (`dse_pareto.py`, `failure_debugger.py`, `sim_to_real.py`, `runtime.py`):** Added single-source `budget.json` token/cost tracking, task decomposition helpers, Pareto design-space exploration, differential failure triage, Sim-to-Real scope correlation, and DFMEA/MTBF estimators.
- **Tauri v2 Desktop Shell, Ecosystem Lockfile & `vajra-bench` (`apps/tauri-shell`, `registry/ecosystem.lock.json`, `packages/vajra-bench`, `.github/workflows/ci-cross-platform-matrix.yml`):** Added Tauri v2 native wrapper scaffolding, SHA-256 pinned 5-repo companion `ecosystem.lock.json` manifest, `vajra-bench` Suites A–E (`runner.py`, `scripts/test-full-qualification.py`), `scripts/check-release-sync.mjs`, `capabilities.json` + `docs/FUTURE_VISION.md` honesty matrix, and 3-OS (`ubuntu-24.04`, `macos-latest`, `windows-latest`) GitHub Actions matrix.

### Security & Hardening
- **Fail-Closed Verification & Secret Protection (`db_queries.py`, `evidence.py`, `independent_auditor.py`, `approval_ledger.py`, `artifact_graph.py`, `process_sandbox.py`, `agent/vault.py`, `fs_pty_routes.py`):** Enforced schema assertions (`VD_INTERNAL_SCHEMA_ERROR` on missing tables/columns), strict `UNKNOWN != PASS` epistemic gating (`EPISTEMIC_INVARIANT_VIOLATION`), separate-process `?mode=ro` lock auditing, revision-bound SHA-256 approval chains, artifact freshness invalidation DAG, child subprocess secret scrubbing, OS keychain + `scrypt`/AES-GCM vault (`keyring_available()` probe), and default-disabled PTY (`403 PTY_DISABLED_BY_DEFAULT` unless `VD_ENABLE_PTY=1`).
- **Removed Fake Fallbacks & Retired `.vbs` (`router_worker.py`, `spice_synth.py`, `daemon.py`, `Vajra-Dhir-EDA.vbs`):** Deleted silent autorouter geometric fallbacks (`ROUTER_UNAVAILABLE` when native router is unavailable), removed SPICE/datasheet/PTY shortcuts, fixed Channel A locked import & via diameter handling, and retired `Vajra-Dhir-EDA.vbs`.

## [0.0.5] - 2026-11-28

### Added
- **Universal Semantic Hub & Live Circuit Feedback (`sync_propagator.py`, `Schematic2DPanel.tsx`, `Pcb2DPanel.tsx`, `Workspaces.tsx`):** Added `SYNC_PLAN_BLOCKS` deterministic HW-IR net/component materialization, Live Net Spotlight (`sch-wire-*`), Circuit X-Ray voltage/wattage rings (`sch-xray-*`), `spiceOverlay.xrayEnabled` PCB overlay wiring, and live `sim_lab` `uPlot` scope bindings.
- **Canva + Affinity Silicon Darkroom Workstation (`StudioDrawerRail.tsx`, `BespokeStudioWindows.tsx`, `WorkstationShell.tsx`, `usePolishStore.ts`):** Overhauled workstation ergonomics with a `48px` vertical rail (`parts | blocks | modules | outliner | files | plugins`) + `272px` collapsible drawer, 6 Affinity Personas (`Plan | Schematic | PCB | 3D | Lab & Sim | Make`), 9 on-demand floating studio windows, self-healing `vd.layout.v7` Dockview layout, `0` WebGL on Home return, hairline `4px` `.vd-scroll-slim` scrollbars, `F1` Help Center, `?` Shortcuts modal, and clean `Escape` window dismissal.
- **Hardened Hermes Progressive Skills & 7-Layer Closed-Loop Engine (`hermes_bridge.py`, `autonomous_loop.py`, `AgentDockPanel.tsx`):** Integrated progressive `agentskills.io` `SKILL.md` discovery (Stage-1 metadata index + Stage-2 lazy body load) with OWASP ASI01/ASI03 approval defaults (`skills_write_approval`, `memory_write_approval`), full `L1 -> L7` closed-loop autonomous engineering flow with `>=3` oscillation detection and mandatory Gate-8 human hold, and `defer_loading: True` plugin tools in `mcp_live_server.py`.
- **20 Master-of-Electronics `SKILL.md` Library & 5-Repo Companion Readiness:** Authored 20 `agentskills.io` hardware engineering & orchestration skills (`res-ee-skills`), updated `vendor/MANIFEST.json`, wired `/api/v1/libraries/*` and `/api/v1/sbc-modules` companion endpoints (`kg_routes.py`, `daemon.py`), and verified 5-repo `.tar.zst`/`.sha256` bootstrap flows.
- **Multi-OS Custom Emblem Icons (`assets/icons/`, `apps/workstation/public/icons/`, `BootstrapSplash.tsx`):** Generated custom vector/ICO/ICNS/PNG icon sets and polished the bootstrap splash.

### Changed & Fixed
- **Daemon Latency, Hotkeys & Jargon Cleanup (`daemon.py`, `kg_routes.py`, `WorkstationShell.tsx`, `BespokeStudioWindows.tsx`):** Fixed missing `_REPO_ROOT` in `kg_routes.py`, hoisted `/api/v1/agent/` and `/api/v1/tx/` routes above unrelated lazy imports, aligned SPICE simulation route to `/api/v1/sim/run`, and removed internal database jargon from user-facing UI labels.
- **Repository Hygiene & Archive Organization (`.gitignore`, `.archive/`, `audit-secrets-and-paths.py`, `check-spdx-firewall.mjs`):** Relocated legacy root planning notes, superseded docs, old handoff scripts, prompt archives, and stale test caches into gitignored `.archive/` without altering tracked package/app paths.

### Fixed
- **Windows Launcher Python Auto-Detection (`scripts/launch.mjs`):** Resolved Windows App Execution Alias / host Python paths (`python` / `py`, `%LOCALAPPDATA%\Python`, `%LOCALAPPDATA%\Programs\Python`) and raised `hasCoreDeps` timeout to `15000 ms` so `vd-daemon` boots with `duckdb`, `z3`, `sympy`, `pint`, and `control` loaded (`boot_ms=346`).
- **Tokenized Browser URL & Public App Icons (`scripts/launch.mjs`, `packages/vd-daemon/src/daemon.py`):** Printed the full authenticated `http://127.0.0.1:<port>/?token=<hex>` URL on startup and permitted `/favicon.svg`, `/icon-192.png`, and `/icon-512.png` publicly while keeping API/workbench routes fail-closed (`401`).

## [0.0.4] - 2026-11-27

### Added
- **Portable Desktop Launch & Runtime Packaging:** Added silent Windows `Vajra-Dhir-EDA.vbs` launcher, `scripts/create-shortcut.mjs` desktop shortcut installer, `scripts/launch.mjs` (`--portable`, `--offline`, `--headless-check`), `docker/docker-compose.portable.yml`, `bootstrap_routes.py` resumable Tier-1/Tier-2 pack downloads + offline `.tar.zst` import + `gc`, `BootstrapSplash.tsx`, and `scripts/check-repo-size.mjs`.
- **Single-Renderer 3D & Bidirectional Workspace Sync:** Added `threeRendererPool.ts` singleton WebGL renderer, `sessionContextBus.ts`, 8 Smart Circuit Blocks in `kg_routes.py` (`/api/v1/blocks/catalog`, `/api/v1/blocks/drop`), `cosim_engine.py` live HW-IR pin macro generation, and `ArchitecturePlannerPanel` <-> HW-IR materialization.
- **Unified CAD Canvas Ergonomics:** Added `useUnifiedViewport.ts` (cursor coordinate emit, grid snap, alignment guides, `Alt+Hover` redlines) wired into `Schematic2DPanel.tsx` and `Pcb2DPanel.tsx`, pin wiring, rubber-band move, mid-route vias (`V`), copper pour fill (`B`), octilinear `X` routing, flip (`Shift+F`), Net Spotlight, and pure-MIT octilinear autorouter fallback in `router_worker.py`.
- **Verifier, Live SPICE Synthesis & Honest Fab Companion:** Added HW-IR SQLite -> SPICE compiler (`spice_synth.py`) with 3-tier behavioral models, cached KiCad/ngspice discovery (`ngspice_runner.py`), isolated `KICAD_CONFIG_HOME` DRC execution (`kicad_bridge.py`), live `/api/v1/diagnostics` + `/api/v1/diagnostics/waive` handlers (`ee_audit_routes.py`), real async job execution (`job_runner.py`), Schematic X-Ray thermal/DC overlay (`spiceSimStore.ts`), live `Z3` pinmux & `python-control` SMPS Bode routes (`daemon.py`), and `GET /api/v1/fab/status` + Bring-Up Companion (`fab_routes.py`, `FabReleasePanel.tsx`).
- **Hermes-Core BYOK Agent Runtime:** Added `packages/vd-daemon/src/agent/{vault,providers,runtime}.py` with encrypted BYOK API key storage (`OpenAI`, `Anthropic`, `Gemini`, `DeepSeek`, `OpenRouter`, `Groq`, `Local Ollama`), loopback airgap enforcement (`NDA_AIRGAPPED` -> HTTP 403), SQLite FTS5 memory, 6 built-in EE skills, `@board`/`@drc`/`@spice` context mentions, `/rollback` checkpoint rewind, and Dual-Context lock auditing.
- **App Icons, Offline User Guides & Help Center:** Added multi-OS icons (`assets/icons/`, `apps/workstation/public/`), PWA `manifest.webmanifest`, 10 offline markdown guides (`docs/guides/01..06-*.md`, `docs/{FAQ,TROUBLESHOOTING,KEYMAP,PACKS_AND_STORAGE}.md`), and interactive `HelpCenterModal.tsx` (`Shift+F1`).
- **Stage 7 E2E Verification Gates:** Added `scripts/test-{cross-integration,canvas-ergonomics,verifier-and-lab,hermes-agent-byok,product-polish}-e2e.mjs` and `scripts/test-final-torture-gate.mjs`.

### Changed & Fixed
- **Clean Project Lifecycle & Delta Sync:** Stopped auto-seeding repo fixture boards on empty launch (`settings_store.py`), isolated `.vdproj/` create/open/close workspaces, emitted compact `< 4 KB` `STATE_DELTA` patches (`sync_propagator.py`), and wired `daemon.py` `/api/v1/components/search` directly to DuckDB (`starter_kg.duckdb` column mapping).
- **Schema Idempotence & Cold-Boot Responsiveness:** Added `KERNEL_LOCK_VIOLATION` triggers to `001_v001_init.sql`, added `IF NOT EXISTS` guards to `002_manual_perfection.sql`, moved `/api/v1/jobs` outside `DB_LOCK`, and avoided eager heavy imports on `/stitch/physics/smps-bode`.
- **KiCanvas Sub-Symbol Null Safety & Performance:** Guarded missing `lib_symbol` in `packages/kicanvas-core`, removed idle cursor pointermove React re-renders (`cursorWorldMmRef` + `emitLiveCursorCoords`), cleaned status/drawer jargon, and unified `usePolishStore.ts` workflows.

## [0.0.3] - 2026-11-26

### Added & Changed
- **Workstation Shell & Desktop Polish (`apps/workstation`):** Rebuilt 6-zone UI with `MenuBar`, `TransportBar`, `ToolShelf`, `BottomDrawer`, `Ctrl+K` Command Palette, `Space` cursor context menu, `FileBrowserModal`, persistent settings (`.vd-cache/user-settings.json`), `job_runner.py`, and vendored `@tracespace/*` (`packages/tracespace-vendor`).
- **Daemon & CI Hardening:** Added Windows MIME map, gzip, lazy solver loading, SQLite WAL tuning, `.github/actions-pins.lock.json`, and verified green cross-platform CI.

## [0.0.2] - 2026-11-26 (Human Release Signoff Pending)

### Added & Hardened
- **Canonical Workstation (`apps/workstation`):** React 19.3.1 + TypeScript 7.0.2 + `dockview-react` 8.9.x MIT docking workspace served strictly on `127.0.0.1:41900` (`vd studio`), Matte Industrial Precision chrome, code-split entry JS (`< 400 KB`), WebGL2/Canvas2D PCB rendering with KiCanvas RAF lifecycle guard, `elkjs` schematic auto-layout, `uPlot` waveform plotting, pure-MIT IEEE-1364 VCD viewer (no EUPL `surfer`), MIT `tracespace` 15-layer RS-274X Gerber inspector, and `< 16 ms` `CrossProbeBus` with `zustand` omnidirectional `rev_id` sync.
- **Live MCP v2, ACP & 2-Tier Plugin Host (`packages/vd-daemon`, `packages/mcp-gateway`):** Unified 12-verb MCP v2 (`--stdio` + Streamable HTTP `/mcp`), `/ws/ui-control` bridge, ACP broker (`OFF`/`COPILOT`/`AUTONOMOUS`) with dual checkpoints, `Wasmtime 51` Code Mode, and capability-gated plugin host (`requested ∩ policy_granted`).
- **Physics, Fab Pack & Engineering Dossier:** 2.5D DC Power Integrity (`padne`), 3D MCAD thermal (`CadQuery` + `Gmsh`/`ElmerFEM`), IPC-2581 validation & fab bundle builder with fail-closed Gate-8 signoff (`403`), and Typst 3-page bring-up PDF dossier (`pypdfium2` validated).
- **Constraint & BOM Intelligence:** Added pure-MIT Rust crates `packages/constraint-mgr` (`vd-constraint-mgr`, `i64` nm netclass/skew/delay rules) and `packages/bom-analytics` (`vd-bom-analytics`, DNP assembly variants, Extended feeder fees, stock/lifecycle scoring), plus unified DFM/DFA/PI scorecard (`packages/dfm-dfa-safety/src/scorecard.py`).
- **CRDT Collab & Project Digests:** Added `@vajradhir/collab` (`packages/collab`, offline `yjs@13.6.33` enforcing fail-closed `KERNEL_LOCK_VIOLATION` across peers/agents + canonical `vd.hw.lock.v1` SHA-256 digests) and `packages/hw-ir/src/digest.rs` (`vd.hw.lock.projection.v1`).
- **Simulation, Silicon & 3D Clearances:** Added lockstep co-simulation contracts (`packages/sim-compat/src/cosim_contract.rs`), Ring-2 `network_mode: none` enforcement (`packages/vd-daemon/src/x3_routes.py`, `x4_routes.py`), `packages/silicon-pack` (LibreLane Pack-2C C2P2B bridge), `packages/cad-transcoder/src/skidl_netlist.rs`, and integer `i64` nm MCAD 3D clearance DRC (`packages/cad-geom/src/mcad_clearance.rs`).
- **Clean-Room Manufacturing & Persistence:** Added Rust `panelizer`, `rs274x`, `eagle_xml`, `wire-harness`, `pcb-diff`, `i_triangle` `i64` copper pour, `occt-import-js` isolated Web Worker, `cas-store` zstd compression, WAL checkpointing, transactional Undo/Redo, Win64/POSIX child supervision, and SSE agent proposal endpoints.
- **License, Docs & Verification Hygiene:** Unified root `LICENSE` under Apache License 2.0 (with `NOTICE` & `docs/LICENSE_EXCEPTIONS.md`), adaptive dark/light SVG branding, hardened `Spec & Security CI`, and verified offline SPDX firewall, secret scanning, and verification harness (`0/3` PCBs physically fabricated).

[Unreleased]: https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/compare/v0.0.6...HEAD
[0.0.6]: https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/compare/v0.0.5...v0.0.6
[0.0.5]: https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/compare/v0.0.4...v0.0.5
[0.0.4]: https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/releases/tag/v0.0.2
