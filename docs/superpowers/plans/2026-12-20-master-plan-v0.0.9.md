# Vajra-Dhīr EDA `v0.0.9` Unified Master Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close Phase 3 (`3.4C`), stabilize persistence/security/real-solver wiring (`3.5A–3.5C`), and ship the cross-platform **Windows + Linux + macOS** Core `v0.0.9` frontier PCB EDA workbench (`4.1–12.4`) with dual human/agent parity and zero contradictions.

**Architecture:** Single-writer SQLite WAL (`broker.py`) + two-tier propagator (`propagator.py`) + single multiplexed `/ws/session` + stateless MCP `2026-07-28` (`mcp_protocol_2026.py`) + cross-platform Hardware-Adaptive Resource Governor (`hardware_governor.py`) + standalone isolated `Narad` dual-provider LLM worker (`narad-core`) + platform-resolved native KiCad `10.0.8` & `ngspice` shared-lib (`ngspice.dll` / `libngspice.so` / `libngspice.dylib`) subprocess workers.

**Tech Stack:** Windows (`x64`) + Linux (`x86_64`/`arm64`) + macOS (`arm64`/`x86_64`); Rust 1.100 (35 crates, MSVC / `cc`+`lld` / Xcode `clang`), Python 3.14.7 (`uv.lock`, `mcp>=2.3.0,<3`, `build123d 0.14.0`, `cadquery-ocp-novtk 8.0.1.1.0`), KiCad `10.0.8` (`kicad-cli` + `ngspice`), Typst `0.15.1`, Renode `1.17.1`, React 19 + Dockview + Monaco + Three.js, Tauri (`.msi`/`.AppImage`/`.deb`/`.dmg`), `@modelcontextprotocol/{server,client,core,node}@^2`, `ext-apps@^2.0.4`, `zod@^4.2.0`.

**Spec:** [ARCHITECTURE_LOCK.md](../../../ARCHITECTURE_LOCK.md) (source of truth for `L-01`–`L-13`, hardware targets, and `PROVISIONAL_DEFAULT` markers).

## Global Constraints
- `feat/v0.0.9-frontier`; `0.1–3.3`, `0A`, `0B`, `3.4A` (`df8cadd`), `3.4B` (`1274ba9`) are `DONE`; execution resumes strictly at **`3.4C`**.
- Never touch `projects/*` (including `projects/rpi5-library-kiosk/`) or untracked personal files; test strictly on `fixtures/`.
- Planar coordinates: signed `i64` nm (`1 mm = 1_000_000 nm`), angles `i32` millidegrees, entity IDs `UUIDv7` (`0` `Uuid::new_v4()`).
- Zero deprecated MCP `SEP-2577` (Sampling/Roots/Logging), zero unverified `SEP-3415`, zero silent env API-key exfiltration, zero mock `passed=True`, zero duplicate pure-Python geometry mirrors.
- **Tier-1 3-OS Support:** All Core modules, tests, solvers, and installers must work natively on **Windows, Linux, and macOS** (zero hardcoded `C:\`/`D:\` paths, `.exe`-only assumptions, or Windows-only syscalls without POSIX equivalents; CI matrix `windows-latest`, `ubuntu-latest`, `macos-latest`).
- `ULTRA_LIGHT` host (`4 GB` RAM + GeForce 210 `0.5 GB` VRAM): `0` WebGL, 2D Canvas only, `CARGO_BUILD_JOBS=2`, `deterministic_offline` LLM only; `STANDARD` (`16 GB` + RX 9060 XT / Apple Silicon): `<= 2` WebGL ctx, `CARGO_BUILD_JOBS <= 4`, `1` heavy solver at a time, local LLM via Vulkan/ROCm (Win/Linux) or **Metal** (macOS).
- Physical status remains `NOT_FABRICATED_0_OF_3` in `docs/CLAIMS_REGISTER.md` until 1 real fabricated + bench-tested 4-layer board unlocks `v1.0.0`.
- Sign all commits with `git commit -s` and pass `pwsh/powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1` before closing any task.

## Review Focus
- `ULTRA_LIGHT` host booting 3D/Playwright: must never fall into SwiftShader CPU OOM (`ETIMEDOUT`) — auto-downgrades to 2D Canvas with explicit banner.
- Global BYOK API key configured + opening an `NDA_AIRGAPPED` project: `project.privacy_tier` must hard-block outbound LLM TLS without erasing the global key.
- KiCad decimal-mm round-trip changing raw bytes by whitespace or `< 100 nm`: canonical quantized semantic SHA-256 must prevent wiping `G2..G8` receipts.
- Human hitting `Ctrl+Z` while an async Padne/FreeRouting/SPICE job runs: `base_rev` generation-token fencing must drop stale output cleanly.
- Crash mid-Tier-2 propagation: `tx_intent` (`PENDING → STAGED → COMMITTED`) startup reconciliation must recover SQLite + disk consistently.

---

### Task 3.4C: Strangler-Fig Deletion & Phase 3 Master Exit Gate
**Files:** Delete `packages/vd-daemon/src/{db_tx,sync_propagator,mcp_live_server}.py`; rewire callers in `packages/vd-daemon/src/`, `packages/narad-core/narad_core/ee_subagents.py`, `packages/vd-daemon/tests/`; update `artifact_graph.py`, `feature_list.json`, `PROGRESS.md`, `.vd-cache/v5_execution_ledger.json`.
- [ ] Write failing `test_facade_deleted_and_phase3_hygiene` in `test_broker_and_propagator.py` (RED).
- [ ] Port `build_canonical_state` + `preview_tx_impact` to `propagator.py`, rewire 7 `src` + 12 test callers, `git rm` the 3 facades.
- [ ] Run Phase 3 Master Exit Gate (pytest, Node suite, 3 validators, `verify.ps1`) → GREEN → update ledger (`3.4 -> DONE`) → `git commit -s`.

### Task 3.5A: Spec Singularity, Scaffold Purge & Persistence Hardening
- Archive obsolete drafts (`PLAN-1..3.md`, old `AI AGENT EXECUTION DRIVER.md`, concatenated `implementation_plan.md`) into `.archive/plans-v1-to-v5/`.
- Build & persist `part_vault.duckdb` from `fixtures/starter-kg/` + KiCad 10 symbols/footprints, plus per-project `project.parts.lock.json` snapshot writer.
- Purge 210 `backend_integrated: false` scaffolds from MCP/agent discovery (`vd harness convert` stays opt-in dev only).
- Delete duplicate pure-Python geometry/DRC mirrors (`_native_bridge.py` fallbacks); verify native `cargo test --workspace` on Win (MSVC), Linux (`cc`/`lld`), and macOS (Xcode `clang`).
- Add `PRAGMA user_version` forward/backward guards, pre-migration `.vd.db.bak` snapshots, `tx_intent` two-phase crash recovery, LRU `.vd-cache` GC (`max_cache_gb`), `>= 500 MB` free-disk preflight, and cross-OS path handling (`\\?\` long-path on Windows, `pathlib`/UTF-8 NFC normalization on Linux/macOS).
- **Gate:** `cargo test --workspace`, `test_persistence_crash_recovery.py`, `test_part_vault_lockfile.py`, `verify.ps1` → `git commit -s`.

### Task 3.5B: Hardware-Adaptive Resource Governor, Daemon Security, Canonical Hashing & Fencing
- Implement `packages/vd-daemon/src/hardware_governor.py` (`ULTRA_LIGHT`, `LIGHT`, `STANDARD`, `HEAVY_LAB` from `psutil.virtual_memory().available` + GPU/GL probe; enforces `CARGO_BUILD_JOBS`, solver slots, WebGL cap, DuckDB cap, LSP idle kill, and `deterministic_offline` / Vulkan-ROCm guidance).
- Replace hardcoded `41900` assumptions with `.vd-cache/instances.json` registry + mandatory `project_id` scoping on HTTP & `/ws/session`.
- Enforce strict `Host:` pinning + per-boot random bearer token (`0600` / owner-only DACL) across every mutating route & WS handshake.
- Replace raw-byte `current_artifact_sha256` with `100 nm`-quantized canonical semantic hashing.
- Add `base_rev` generation-token fencing to all async jobs (`if job.base_rev != current_rev: drop_and_mark_stale()`).
- Add `_meta` OTel `traceparent`, `SEP-2549` `ttlMs`/`cacheScope`, and `subscriptions/listen` change streams to `mcp_protocol_2026.py` (zero `SEP-2577`, zero `SEP-3415`).
- **Gate:** `test_hardware_governor.py`, `test_daemon_security_and_crash_recovery.py`, `test_canonical_hash_roundtrip.py`, `test_async_job_fencing.py`, `test_mcp_2026_protocol.py`, `verify.ps1` → `git commit -s`.

### Task 3.5C: Cross-OS Real-Solver Bootstrap (`ngspice`, `Typst 0.15.1`, `Renode 1.17.1`, `build123d 0.14.0`, Playwright) & Frozen Oracle
- Implement `packages/vd-daemon/src/physics/ngspice_dll_worker.py` dynamically loading platform `ngspice` (`ngspice.dll` on Windows, `libngspice.so` on Linux, `libngspice.dylib` on macOS) via `ctypes` in disposable subprocesses with RAM + wall-clock kill limits.
- Extend `scripts/provision-workspace-tools.py` with OS/arch-aware SHA-256 checksummed, resumable downloads for `typst 0.15.1`, `renode 1.17.1`, `padne`, `FreeRouting`, and Playwright Chromium (with DOM-only `--disable-gpu` path for `ULTRA_LIGHT` hosts).
- Install `build123d 0.14.0` + `cadquery-ocp-novtk 8.0.1.1.0` into `.vd-runtime/py314/` across Win/Linux/macOS (verifying `arm64`/`x86_64` wheels in `.github/workflows/phase3-cross-os.yml`).
- Freeze golden & poison fixtures into CI-protected `tests/frozen-oracle/` and wire `scripts/verify-ci-real.ps1` (cross-OS via `pwsh`; zero `TOOL_MISSING_UNVERIFIED` allowed on `STANDARD`/`HEAVY_LAB`/CI).
- **Gate:** Real `kicad-cli 10.0.8` ERC/DRC + real `ngspice` `.OP`/`.TRAN` + real `typst 0.15.1` PDF + real `build123d 0.14.0` STEP smoke test → `verify.ps1` → `git commit -s`.

### Phase 4 (`4.1–4.5`): Human-Native Workbench, KiCad 10 Native Primitives & `SystemAssembly`
- **4.1:** `Schematic2DPanel` (hierarchical sheet-instance UUID unfolding, multi-unit, `project.parts.lock.json`) + pragmatic `Pcb2DPanel` (zones, keepouts, net-ties `is_net_tie`, 45° edits, Violet Ghosts, trackpad pinch/pan, KiCad/Altium keymaps) + exclusive `kipy` companion write lease.
- **4.2:** `Viewport3DPanel` (disabled w/ banner in `ULTRA_LIGHT`; `<= 1..3` WebGL contexts by governor; `occt-import-js` worker w/ `60s` idle terminate; `0.000 mm` parity).
- **4.3:** XSS-safe `tracespace` Gerber CAM (`DOMParser`, `0` `.innerHTML`) + `kiri` visual Git ECO diff.
- **4.4:** Parent `SystemAssembly` IR + `@xyflow/react` planner + offline Monaco (shared instance, max 8 LRU models, idle LSPs) + `xterm.js`.
- **4.5:** Migration `007_constraints_flex_variants.sql` + `ConstraintManagerPanel` + `creepage.rs` + `flex_drc.rs` + native KiCad `10.0.8` Design Variants + geographical RefDes re-annotation + Z3 pin-swap (`pinmap.json` override) + `room_cloner.py`.

### Phase 5 (`5.1–5.2`): Unidirectional `atopile` Compiler & High-Precision EE Physics Engine
- **5.1:** Vault-bound `atopile` (`py314`, `ATO_TELEMETRY=0`) + strict unidirectional ownership (`pinmap.json` / parameter override tables, zero AST splicing into computed expressions) + `cli-anything-compiler`.
- **5.2:** `80–120` verified physics checks with `Pint` units & explicit `uncertainty_band` metadata + series-passive DC voltage propagation + copper balance (reflow warpage) & MLCC strain orientation + `cli-anything-audit`. Gate: `14/14` broken caught, `0` false positives on `5` frozen reference boards.

### Phase 6 (`6.1–6.2`): Multi-Layer Autorouting, Outside-Pad GND Fanout, `±2 ps` Tuning & HDI
- **6.1:** Plane pours, outside-pad GND fanouts (`>= 250 µm`), PowerPAD `3×3` vias, lock-preserving batch router (`base_rev`-fenced), 3-pass zone-refill DRC closure.
- **6.2:** `±2.0 ps` serpentine tuning, IPC-4761 VIPPO/backdrill, `cavalier_contours` teardrops, `<= \lambda/20` RF fences, `cli-anything-router`.

### Phase 7 (`7.1–7.3`): Isolated Physics Lab (`ngspice.dll`, `Padne`/`faer`, `build123d` & IDX)
- **7.1:** Browser WASM SPICE + disposable `ngspice.dll` 5-bench runner + honest `coarse_heuristic` tag on single-segment `L` + `G3_VIRTUAL_LAB` receipt + `cli-anything-sim`.
- **7.2:** Rust `faer` 2.5D IR-drop + `Padne` FEM (`25°C`/`45°C` India) heatmaps (`base_rev`-fenced).
- **7.3:** In-process `build123d 0.14.0` MCAD + tolerance-inflated guard envelopes (`clearance_mm >= rss_tolerance_mm`) + incremental ECAD-MCAD IDX (EDMD) XML.

### Phase 8 (`8.1–8.2`): Multi-Rate Event-Driven Digital Twin
- **8.1:** Multi-rate event-driven `SimFabric` (`ngspice.dll` on pin transitions/capture bursts) + `Renode 1.17.1` + Velxio + Linux `<100 ms` `Host-Shim` + 1 pinned QEMU RPi4/5 image (`ipc_sidecar_only`) + `~25` register-exact peripherals.
- **8.2:** Z3 pinmux SAT contract, C/Rust/Zephyr/DTS/Python emitters, `CIRCUIT_BUG`/`FIRMWARE_BUG` classifier, `probe-rs`/`PyVISA`/`libsigrok` bench calibration.

### Phase 9 (`9.1–9.2`): Production Fab Pack, IPC-D-356A, EMS BOM, Draftsman, `008` Reviews & `vd-ci`
- **9.1:** 5-fab jobsets (`kicad-cli 10.0.8`), **IPC-D-356A** netlist-vs-Gerber connectivity diff, EMS BOM attrition/MOQ/parametric equivalence, `KiKit` V-score MLCC DRC, fail-closed `0°` CPL auditor.
- **9.2:** Offline `Typst 0.15.1` dossier, Draftsman ISO/ASME PDFs/DXF, Migration `008_spatial_reviews_and_snapshots.sql`, `vd-ci` SARIF 2.1.0 + JUnit XML + Gate-8 URL signoff, `cli-anything-mfg`.

### Phase 10 (`10.1–10.3`): Wide-Audience Dual-Provider `Narad`, Safety Rails & EvalOps
- **10.1:** Isolated `narad-core` worker process + **3-Tile Mode Picker** (`No AI / Local Offline` default w/ 1-click scan supporting Vulkan/ROCm on Win/Linux, **Metal** on macOS, CUDA on NVIDIA; `Online API BYOK` w/ OS keychain — Win Credential Manager / macOS Keychain / Linux Secret Service — + explicit env-key opt-in; `NDA Airgapped` hard socket block) + per-project `project.privacy_tier` override + `airgap_compact_mode` + frozen system prompt prefix + partitioned immutable standards vs. project ADRs.
- **10.2:** `6–8` live-backend `cli-anything-*` harnesses, promote 7 `.archive/vd-*` skills (`eval-skill-triggers.py >= 96%`), 6-role adversarial `Narad` + 4 safety rails + partial-state salvage commit.
- **10.3:** `E01–E10` offline real-solver EvalOps + freeze `schemas/domain-pack-abi.v1.json`.

### Phase 12 (`12.0–12.4`): Tiered Stress, Tolerance Replay, First-Run UX, Polish, Rescue Sweep & `v0.0.9` Release
- **12.0:** Tiered 5k-pad stress budgets (`ULTRA_LIGHT`..`HEAVY_LAB`), local zero-egress OTel joined with MCP `_meta.traceparent` + `.vd-replay.zip` (bit-exact HW-IR vs. tolerance-bounded solver replay), First-Run Bootstrap Wizard + `vd doctor --fix`.
- **12.1:** Welcome Launcher, 6 Calm Personas, `LOCAL OFFLINE` / `ONLINE LLM (Host)` / `NDA AIRGAPPED` status pill, live MCP/plugin/VS Code/Tauri gate.
- **12.2:** Silicon Darkroom UI polish (`21` states, Okabe-Ito `>= 4.5:1`, delete duplicate 26-byte `tokens.css`, `impeccable` 62-rule audit, Playwright multi-viewport).
- **12.3:** `scripts/rescue_audit.py` sweep (`0` stubs/`eval`/`shell=True`/`.innerHTML`/`new_v4()`/telemetry/silent `except: pass`).
- **12.4:** Atomic `0.0.8 → 0.0.9` release bump (keeping `NOT_FABRICATED_0_OF_3` until `v1.0.0` physical board proof, documenting `cosign` provenance ≠ Authenticode/Apple notarization), cross-OS Tauri packaging dry-run (`.msi`/`.AppImage`/`.deb`/`.dmg`), `verify-ci-real.ps1` + `verify-truth.py` + `verify.ps1` + `pack-review.ps1` → fresh-session `hostile-diff-reviewer` → `git tag -s v0.0.9` → **STOP before `git push`**.

## Self-Review Check
- All Dec 2026 version pins verified verbatim (`build123d 0.14.0`, `cadquery-ocp-novtk 8.0.1.1.0`, `KiCad 10.0.8`, `Typst 0.15.1`, `Renode 1.17.1`, zero `SEP-3415`).
- Patch A (`hardware_governor.py` 4 profiles) and Patch B (3-Tile Narad UX + per-project `project.privacy_tier` + explicit env-key consent) wired across `ARCHITECTURE_LOCK.md`, `3.5B`, `10.1`, `12.0`, and `12.1`.
- Every `PROVISIONAL_DEFAULT` item remains clearly marked so the user can override any before `3.5A`.
