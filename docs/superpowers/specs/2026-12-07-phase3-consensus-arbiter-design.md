# Phase 3 Multi-AI Consensus Arbiter & Post-Fix Verification Gate

> **HISTORICAL / COMPLETED (`M-ACT-01..25` DONE):** Kept for audit history only. Active authority is [ARCHITECTURE_LOCK.md](../../../ARCHITECTURE_LOCK.md) and [2026-12-20-master-plan-v0.0.9.md](../plans/2026-12-20-master-plan-v0.0.9.md).

**Date:** 2026-12-07  
**Baseline:** `v0.0.7` (`4ebf75af`) + live repo verification  
**Inputs Arbitrated (in sequence):**
1. `.archive/PHASE-3-OF-VD-EDA/ai-review-1.md`
2. `.archive/PHASE-3-OF-VD-EDA/ai-review-2.md`
3. `.archive/PHASE-3-OF-VD-EDA/ai-review-3.md`
4. `.archive/PHASE-3-OF-VD-EDA/GUI-Redesign.md`
5. `.archive/PHASE-3-OF-VD-EDA/improvement-1.md`
6. `.archive/PHASE-3-OF-VD-EDA/improvement-2.md`

---

## 1. High-Confidence Consensus Flaws (`M-CRIT-01..18`)

Issues independently caught by 2+ audits (verified live in-repo where applicable):

| Unified ID | Severity | Root Cause | Sources | Concise Root-Cause Diagnosis & Evidence |
| :--- | :---: | :---: | :--- | :--- |
| **`M-CRIT-01`** | `P0` | `RC-03` | `ai-review-1` (`CRIT-13`), `ai-review-2` (`CRIT-14`, `CRIT-27`), `improvement-2` | **All-Zero Ed25519 Trust Root:** `packages/vd-daemon/src/bootstrap_routes.py:131` (`OFFICIAL_COMPANION_TRUST_ROOTS["vd-release-2026-v1"]`) and `packages/cubo-engine/src/verifier.py:20` (`OFFICIAL_CUBO_TRUST_ROOT_HEX[0]`) pin `3b6a27bcceb6a42d62a3a8d02a6f0d73653215771de243a63ac048a18b59da29` (`Ed25519(b"\x00"*32).public_key()`), allowing arbitrary signature forgery for companion packs and Open-CUBO blocks. |
| **`M-CRIT-02`** | `P0` | `RC-04` | `ai-review-1` (`CRIT-05`), `ai-review-2` (`CRIT-01`), `improvement-1` | **Mid-Batch Partial SQLite Commit Corruption:** `packages/vd-daemon/src/db_tx.py:13-20` (`reset_actor_ctx` calls `con.commit()`), `daemon.py:429-433` (`finally: reset_actor_ctx(self.con)`), and `core_routes.py:571` / `sync_propagator.py:561` (catching only `sqlite3.IntegrityError`) persist partial mutations on `KeyError`/`ValueError` without incrementing `rev_lamport` or logging `hardware_patches`. |
| **`M-CRIT-03`** | `P0` | `RC-02` | `ai-review-1` (`CRIT-14`, `CRIT-15`, `CRIT-16`, `CRIT-30`), `ai-review-2` (`CRIT-02`, `CRIT-28`), `GUI-Redesign` | **Server-Side Principal & Lock Bypass:** `sync_propagator.py:295` defaults missing `_auth_principal` to `"human"`; `mcp_live_server.py:269-279` (`hw_patch`) omits `_auth_principal`; `fab_routes.py:178` & `fab_pack_engine.py:650` trust caller `actor_role`/`human_confirmed` on Gate-8 signoff; `/undo`, `/redo`, `/agent/policy`, `/agent/settings`, `/system/shutdown` lack `require_human_principal`. |
| **`M-CRIT-04`** | `P0` | `RC-05` | `ai-review-1` (`CRIT-21`), `ai-review-2` (`CRIT-20`, `CRIT-22`), `improvement-1` | **Denial-of-Wallet Trap & Ephemeral Spend Caps:** `agent_routes.py:419-460` executes `call_byok_chat()`, discards the response, and returns `501`; `providers.py:251-264` checks `per_turn_cost_cap_usd` post-call; Gemini omits `maxOutputTokens`; `_SESSION_SPENT_USD` (`agent/vault.py:25`) resets to `$0.00` on restart. |
| **`M-CRIT-05`** | `P0` | `RC-05` | `ai-review-1` (`CRIT-07`), `ai-review-3` (`A.1..A.4`, `Track 2`), `improvement-1` | **Midpoint-Only DRC Passes Physical Shorts & Colliding Footprints:** `board_store.py:611-628` uses `math.hypot(mx1-mx2, my1-my2)`, passing crossing shorted copper traces, 5 mm LEDs at 2.54 mm pitch, split `GND1`/`GND2` nets, and bare-pad footprints lacking `F.CrtYd`/`F.SilkS`. |
| **`M-CRIT-06`** | `P0` | `RC-04` | `ai-review-1` (`CRIT-06`), `improvement-1` | **Independent Auditor Blind to Stale Approvals:** `independent_auditor.py:37` queries `WHERE status = 'active'`, which is impossible under `approval_ledger.py:27`'s `CHECK(status IN ('pending','accepted','rejected','expired','invalidated_rev_drift'))` constraint. |
| **`M-CRIT-07`** | `P0` | `RC-06` | `ai-review-1` (`CRIT-22`), `improvement-1`, `improvement-2` | **Flagship Launcher Crash (`launch.mjs --headless-check` exit 1):** `scripts/launch.mjs:79` enforces a 15s cold import timeout across `duckdb`, `z3`, `sympy`, `pint`, `control`, `cryptography`, failing on cold Windows hosts; `daemon.py:168,178-179` parses integer env vars with unguarded `int()`. |
| **`M-CRIT-08`** | `P0` | `RC-05` | `ai-review-1` (`CRIT-25`), `ai-review-3` (`D`), `improvement-1` | **Broken Core AI & Sim UI Contracts + Deceptive Fallbacks:** `AgentDockPanel.tsx:108-117` hits `403` on `/autonomous` (missing `agent_role`) and masks `/chat` `501` with a fake `Shift U2 +1.00 mm X` card; `Lab & Sim` (`Sim F6`) renders a hardcoded buck-converter mock while `POST /api/v1/sim/tran` crashes `500` looking for native `ngspice.dll` instead of `eecircuit-engine` WASM, and `POST /api/v1/kicad/erc` returns `404`. |
| **`M-CRIT-09`** | `P1` | `RC-01` | `ai-review-1` (`CRIT-01`), `ai-review-2` (`CRIT-04`), `improvement-1` | **Split-Brain SQLite Schemas & `schema_migrations` Collision:** `001_init.sql` (`outline_polygon_nm`, `mcu_component_id`) vs `001_v001_init.sql` (`width_nm`, `mcu_refdes`), and `0004_unify.sql` (2-column `schema_migrations`) vs `db_queries.py:63-73` (4-column `schema_migrations`). |
| **`M-CRIT-10`** | `P1` | `RC-01` | `ai-review-1` (`CRIT-02`, `CRIT-26`), `ai-review-2` (`CRIT-05`, `CRIT-29`), `GUI-Redesign` | **Dual-Everything Sprawl & Mock MCP:** Twin daemons (`daemon.py` vs `main.rs`), mock `packages/mcp-gateway/src/server.ts:140-191` vs `mcp_live_server.py` (5/12 verbs returning `501`), dual undo stacks (`hardware_patches` vs `_UNDO_STACK`), dual plugin schemas (`hw-plugin.v1.json` vs `vd-plugin.json`), 3 React shells (`workstation`, `prototype-gui`, `desktop`), `shims/zustand.ts`. |
| **`M-CRIT-11`** | `P1` | `RC-06` | `ai-review-1` (`CRIT-03`, `CRIT-24`), `ai-review-2` (`CRIT-03`), `improvement-1` | **Ephemeral RAM State & Global `DB_LOCK` Stall:** `_LAST_BUNDLE_LOCK_STATE`, `_PROPOSAL_STORE`, `_DLP_TIER`, `_JOBS`, `_SESSIONS` live in RAM; global `DB_LOCK` (`daemon.py:246..396`) serializes all GETs behind heavy solver POSTs + 1.5s `_watch_external_files` + full `load_snapshot()` on `/health`. |
| **`M-CRIT-12`** | `P1` | `RC-05` | `ai-review-1` (`CRIT-08`, `CRIT-10`), `ai-review-2` (`CRIT-11`, `CRIT-29`), `improvement-1` | **Fraudulent Outputs & Benchmark Substring Cheating:** `core_routes.py:185` stamps Python DRC as `"kicad-cli pcb drc v10.0.8"`, `/stackup` & `/netclasses` return static JSON, `sync_propagator.py:639` computes `len * 0.42` BOM cost, and `autonomous_loop.py:147-255` hardcodes `"LID_HEIGHT_MM = 2.0"` and `"0x49"`. |
| **`M-CRIT-13`** | `P1` | `RC-02` | `ai-review-1` (`CRIT-17`), `ai-review-2` (`CRIT-17`) | **Gerber SVG XSS, Port-Blind CORS & XML XXE:** `GerberInspectorPanel.tsx:319` uses raw `dangerouslySetInnerHTML`; `auth_middleware.py:104-113` ignores port on CORS with credentials; `fab_pack_engine.py:138` falls back to stdlib `xml.etree.ElementTree`; `X-Content-Type-Options: nosniff` & auth rate-limits missing. |
| **`M-CRIT-14`** | `P1` | `RC-03` | `ai-review-1` (`CRIT-18`), `ai-review-2` (`CRIT-19`), `improvement-1`, `improvement-2` | **License Contradiction & Version Rot:** `LICENSE`/`Cargo.toml`/`pyproject.toml`/`package.json` declare `AGPL-3.0-only` while `ARCHITECTURE.md`/`RELEASE_NOTES.md`/`LICENSE_EXCEPTIONS.md` claim `Apache-2.0 / MIT`; `README.md:24` is truncated; `cli/src/main.rs:67` & `board_store.py` print `0.0.1`. |
| **`M-CRIT-15`** | `P1` | `RC-05` | `ai-review-1` (`CRIT-28`), `ai-review-2` (`CRIT-25`), `improvement-1`, `improvement-2` | **Test Theater, DuckDB Contention & False Completion:** `starter_kg.duckdb` opened RW in `test_p9_ee_audit.py:123` (`IOException`), `_FakeHandler` mocks in `test_m_act_08_honest_stubs.py`, and `PROGRESS.md` marking `M-ACT-01..34` complete while P0s fail (`CRIT-31`). |
| **`M-CRIT-16`** | `P1` | `RC-03` | `ai-review-1` (`CRIT-19`, `CRIT-20`), `ai-review-2` (`CRIT-18`) | **Broken Portable Docker, Missing `.dockerignore` & CI Gaps:** `docker-compose.portable.yml` lacks Python deps, `docker-compose.workers.yml` pins `:0.0.6`, unpinned `debian:bookworm-slim`/`pip3`, no `.dockerignore`, CI `mypy` skips 4 Python packages, ruff skips `S`/`BLE`, TS lacks `noUncheckedIndexedAccess`. |
| **`M-CRIT-17`** | `P2` | `RC-04` | `ai-review-1` (`CRIT-11`, `CRIT-12`, `CRIT-23`), `ai-review-2` (`CRIT-13`, `CRIT-21`, `CRIT-26`) | **3× WS Parsers (OOM DoS), Silent Exception Swallows & God Files:** `fs_pty_routes.py:534` & `mcp_live_server.py:160` lack `MAX_WS_PAYLOAD_BYTES`; 81 Python `except: pass` + 46 TS `catch {}`; 9 `.unwrap()` in `nine-gates/src/pipeline.rs`; `yamlSync.ts` Golden Buck fallback; God files (`WorkstationShell.tsx` 1,924 LOC, `Pcb2DPanel.tsx` 1,627 LOC, `Viewport3DPanel.tsx` 1,555 LOC). |
| **`M-CRIT-18`** | `P2` | `RC-04` | `ai-review-1` (`CRIT-09`, `CRIT-29`), `improvement-1` | **Permissive JSON Ingress, Unhashed Idempotency & Blind Logging:** `daemon.py:222-227` coerces malformed JSON to `{}`; `core_routes.py:584-618` omits `body_sha256` from idempotency cache; `DaemonHandler.log_message` is `pass` with no `X-Request-Id` and dead `opentelemetry-*` deps. |

---

## 2. Unique High-Signal Catches (Gold Nuggets)

1. **Broken Tauri v2 Desktop IPC (`ai-review-2` `CRIT-24`, `improvement-2` Gap 3):** `apps/tauri-shell/src-tauri/src/main.rs` spawns `daemon.py` with ephemeral `VD_PORT` and `VD_SESSION_TOKEN` without passing them to the WebView (`workstation/dist`). Verified present (`tauri_main: True`). Fix: `get_daemon_bootstrap()` Tauri command + `/api/v1/auth/exchange` `HttpOnly` cookie + OS Job Object/process-group teardown.
2. **Untracked `designs/arduino-uno-rgb-blinker/` Physical & App-Bypass Forensic Proof (`ai-review-3`):** Exposed that `POST /api/v1/sim/tran` crashed `500` looking for native `ngspice.dll` instead of `eecircuit-engine` WASM, `POST /api/v1/kicad/erc` returned `404`, `Lab & Sim` rendered a hardcoded buck demo, and the generated PCB had 5 mm LEDs at 2.54 mm pitch, split `GND1`/`GND2`, bare-pad footprints, missing `PWR_FLAG`, `#PWR*` in BOM, UUIDv5, and invalid `vajra.toml` enums.
3. **38-Module Zero-Orphan Hub-and-Spoke `artifact_graph` Spine (`improvement-1`):** Identified that 38+ existing backend modules (`wcca_engine`, `power_safety`, `emc_analog_audit`, `reliability_dru`, `standards-engine`, `errata_kb`, `avl_cpl`, `cam_parity`, `dse_pareto`, `sim_to_real`, `wire-harness`, `panelizer`, etc.) lack a reactive dependency DAG (`artifact_graph.py`) and UI navigation homes.
4. **33 Rust Crates Unreachable Without MSVC (`improvement-2` Gap 3):** Compiling one `vd-kernel` binary in 3-OS GitHub Actions (`Vajra-Dhir-Tools`) with JSON stdin/stdout + offline Python fallback unlocks all 33 Rust crates on end-user Windows laptops without MSVC.
5. **5-Repo Companion Governance & `.gitattributes` Linguist Fix (`improvement-2` Gaps 2 & 9):** Explicit split across `Vajra-Dhir-{Dependencies,Tools,Libraries,Packs,Resources}`, moving `starter_kg.duckdb` (6.26 MiB) out of main Git, and marking vendored/fixture trees in `.gitattributes`.
6. **Chromium Dockview & WebGL Memory Discipline (`GUI-Redesign` §0):** Banning `defaultRenderer="onlyWhenVisible"`, enforcing `renderer: 'always'` on `ui://` plugins, 1 shared `THREE.WebGLRenderer` across `Studio ⇄ Narad`, and 1 multiplexed `WS /ws/sync` stream.

---

## 3. Rejected Noise, Hallucinations & Over-Engineering

1. **Full Rebuild / 6–9 Month Rearchitecture Estimate (`ai-review-2` Part 6):** Rejected. The core daemon, SQLite HW-IR, symbolic verifier, and 38 backend modules already exist; targeted surgical fixes + vertical slices (`Phases 0–3` -> `Phase 20`) are far faster and safer than a rewrite.
2. **Rewriting `daemon.py` into Starlette/ASGI or Rust Axum Mid-Stabilization (`ai-review-1` §5B):** Rejected. Hardening `ThreadingTCPServer` with thread-local read-only SQLite WAL connections (`?mode=ro`) and moving heavy compute outside `DB_LOCK` achieves `<30 ms` GET p95 without breaking existing routes or Windows packaging.
3. **Cloud Collaboration / Yjs / Temporal / Kubernetes / Kafka / Event Sourcing (`ai-review-1` §5B, `ai-review-2` Tier 3):** Rejected. Violates local-first `$0` `laptop_8gb` and `NDA_AIRGAPPED` constraints; Git-native `hw-merge` + `.vd-worktrees/` is the right offline model.
4. **3 SPICE Engines, 4 EM Field Solvers, ADSPICE, 7B VLM, MCP v3, 32-Layer "Toddler -> NVIDIA" Magic (`ai-review-1` §5B, `ai-review-2` Tier 3):** Rejected. Replaced by verified Parametric Smart Blocks + `PCBRouteAgent` corridor/executor + `eecircuit-engine` + `avr8js`/`rp2040js` + `DEVICES` datasheet citations.
5. **`DatasheetProofPanel` (`GUI-Redesign` §0.4):** Explicitly dropped per owner rule; replaced by multimodal vision + deterministic datasheet page citations inside `Diagnostics` / `Inspector` / `Artifacts`.
6. **Stale Phase-2 Findings Repeated Without Verification (`ai-review-2` `CRIT-06..10`, `CRIT-15..16`):** Items like `auth_middleware.py` fail-open, `mcad_thermal_worker.py` `exec()`, `pty_win.py` `os.environ` leak, and `_parse_resistance_ohm` `'m'` vs `'M'` must be verified/regression-tested in `Phase 0` rather than blindly re-implemented if already patched in Phase 2.

---

## 4. Architectural Disagreements Resolved

1. **License Model (`AGPL-3.0-only` vs `Apache-2.0 / MIT` Ring-1):**
   - **Resolution (Owner Decision Locked in `improvement-2` Gap 1):** **Unified `AGPL-3.0-only`** across the entire repository (`LICENSE`, `package.json`, `Cargo.toml`, `pyproject.toml`, `README.md`, `docs/ARCHITECTURE.md`, `docs/RELEASE_NOTES.md`, `docs/LICENSE_EXCEPTIONS.md`), dropping the contradictory "Apache-2.0 / MIT Ring-1" wording and enforcing parity in `scripts/check-spdx-firewall.mjs`.
2. **UI Shell Architecture (`WorkstationShell` vs Dual-Mode `Studio ⇄ Narad`):**
   - **Resolution:** Adopt `GUI-Redesign.md` v4.0 **Dual-Mode (`Studio Mode` ⇄ `Narad Mission Control`, `Ctrl+Shift+A`)** inside `apps/workstation` ONLY (deleting `apps/prototype-gui` and `apps/desktop`), sharing one `THREE.WebGLRenderer`, one `monaco-editor`, and mounted `ui://` plugins (`renderer: 'always'`).
3. **Agentic Runtime (`autonomous_loop.py` vs `packages/narad-core`):**
   - **Resolution:** Delete `autonomous_loop.py` substring hacks and extract/harden MIT `NousResearch/hermes-agent` into `packages/narad-core` (stripping chat/VPS bots, enforcing `_auth_principal = "agent"`, `skills.write_approval = True`, `memory.write_approval = True`, OS Keychain / `.vault.enc`, pre-call `budget.json`, and 6 deterministic EE subagents over the 12+4 MCP v2 verbs).
4. **Rust↔Python Interop (PyO3 Wheels vs `vd-kernel` CLI):**
   - **Resolution:** Build ONE `vd-kernel` binary in 3-OS CI (`Vajra-Dhir-Tools`) invoked by Python via JSON stdin/stdout with transparent offline Python fallbacks when absent—zero MSVC requirement on user laptops.
5. **38-Module Integration Pattern (Point-to-Point vs Hub-and-Spoke DAG):**
   - **Resolution:** `improvement-1`'s 6-Layer Hub-and-Spoke spine (`SQLite WAL HW-IR`, `git_truth.py`, `artifact_graph.py`, `evidence.py`, `reactive_bus.py` + `WS /ws/sync`, `approval_ledger.py` + `independent_auditor.py` + `nine-gates`).

---

## 5. Single Unified Execution Backlog (`Phase 0` -> `Phase 20`, `M-ACT-01..25`)

- **Session A — Emergency Containment & Unified Spine (`Phase 0` -> `Phase 4`):**
  - **Phase 0:** `M-ACT-01` Purge All-Zero Ed25519 Trust Roots & Harden Signature Overrides (`M-CRIT-01`)
  - **Phase 0:** `M-ACT-02` Central `require_human_principal` Guard Across Privileged Routes & MCP (`M-CRIT-03`)
  - **Phase 0:** `M-ACT-03` Strict SQLite Atomicity (`db_tx.py`), Strict JSON Ingress, Idempotency Hash & Auditor `'accepted'` Fix (`M-CRIT-02`, `M-CRIT-06`, `M-CRIT-18`)
  - **Phase 0:** `M-ACT-04` Exact Geometric DRC (`drc_geometry.py`), Honest `/drc/full`/`/stackup`/`/netclasses` & Real BOM Cost (`M-CRIT-05`, `M-CRIT-12`)
  - **Phase 0:** `M-ACT-05` Kill `/agent/chat` Wallet Burn, Durable Pre-Call Spend Caps, Fix `AgentDockPanel` `403/501`, Fix `launch.mjs` Cold-Boot & DuckDB RO (`M-CRIT-04`, `M-CRIT-07`, `M-CRIT-08`, `M-CRIT-15`)
  - **Phase 1:** `M-ACT-06` Unify License to `AGPL-3.0-only`, Fix CORS/SVG XSS/XML XXE/`nosniff`/Rate-Limit & Remove `pipeline.rs` `.unwrap()` (`M-CRIT-13`, `M-CRIT-14`, `M-CRIT-17`)
  - **Phase 2:** `M-ACT-07` Single Canonical SQLite Schema (`005_durable_control_plane.sql`), Unified SQLite Undo & Live G1–G9 Gates (`M-CRIT-09`, `M-CRIT-11`)
  - **Phase 3:** `M-ACT-08` Eliminate Mock `mcp-gateway`, Wire 5 Live MCP Verbs + `acp_broker` + `eecircuit-engine` WASM Behind `/sim/tran` + Offline ERC (`M-CRIT-08`, `M-CRIT-10`)
  - **Phase 4:** `M-ACT-09` WAL Reader/Writer Separation, Unified Bounded `ws_framing.py`, LRU Registries, `artifact_graph.py` 38-Module Spine & `WS /ws/sync` (`M-CRIT-11`, `M-CRIT-17`)
- **Session B — Hardened `Narad` Agentic Core (`Phase 5` -> `Phase 7`):**
  - **Phase 5:** `M-ACT-10` Extract & Harden `packages/narad-core` (MIT Hermes Core, Keychain Vault, `write_approval=True`)
  - **Phase 6:** `M-ACT-11` Parallel `.vd-worktrees/`, `hw-merge` Integration, Structured Artifacts & Inline Comments (`/api/v1/narad/*`)
  - **Phase 7:** `M-ACT-12` Replace `autonomous_loop.py` String Cheats With 6 Deterministic EE Subagents (`M-CRIT-12`)
- **Session C — Dual-Mode Unified Workstation UI (`Phase 8` -> `Phase 12`):**
  - **Phase 8:** `M-ACT-13` Design Tokens (`tokens.css`), 90+ SVG Icons, Atomic Primitives, Delete Legacy Shells/Shims & Shared `AppShell` (`M-CRIT-10`, `M-CRIT-17`)
  - **Phase 9:** `M-ACT-14` Mode B `NaradMissionControl.tsx` (Inbox, Worktree Threads, Steerable Composer, 5-Tab Review Workbench)
  - **Phase 10:** `M-ACT-15` Mode A `StudioWorkspace.tsx`, Pre-Flight, Home Hub, `<EnvironmentPacksView />`, 8-Cat Settings, File Browser & God-File Split (`M-CRIT-17`)
  - **Phase 11:** `M-ACT-16` Wire All 11 Specialist Modals & 38 Backend Modules + `Ctrl+K` Palette (`M-CRIT-08`)
  - **Phase 12:** `M-ACT-17` Structured HTTP Logging (`X-Request-Id`), Kill Silent `except: pass` / `catch {}` Swallows & Fix `yamlSync.ts` (`M-CRIT-17`, `M-CRIT-18`)
- **Session D — Real SBC Twins, Co-Sim, Poison CI & 16-Gate Playwright (`Phase 13` -> `Phase 16`):**
  - **Phase 13:** `M-ACT-18` `.vd-board/` 7-Layer Digital Twins (Arduino UNO R3, RPi 5 HAT+, Pico) + Rebuild `designs/arduino-uno-rgb-blinker/` (`M-CRIT-05`)
  - **Phase 14:** `M-ACT-19` Real Firmware-to-SPICE Co-Sim (`avr8js`/`rp2040js`/`Renode` + `eecircuit-engine`), `FG-11..20` & `hardware_tests.yaml`
  - **Phase 15:** `M-ACT-20` 30+ Poison-Board Adversarial CI Suite (`tests/hardware-adversarial/`) (`M-CRIT-05`, `M-CRIT-15`)
  - **Phase 16:** `M-ACT-21` Hostile 16-Gate Real-Chromium Playwright Acceptance Suite (`scripts/test-dual-mode-narad-complete.py`) (`M-CRIT-08`, `M-CRIT-15`)
- **Session E — Capstone Bridge, `FG-21..25`, Truth Gate & Public Release (`Phase 17` -> `Phase 20`):**
  - **Phase 17:** `M-ACT-22` Compile 3-OS `vd-kernel` Rust Bridge & Fix Tauri v2 IPC (`get_daemon_bootstrap`) (`M-CRIT-10`)
  - **Phase 18:** `M-ACT-23` Complete `FG-21..25` Industrial/Mains/Multi-Board Rules, India/Global Fab Profiles, Blueprint Wizard & `.vdz` Portable Share
  - **Phase 19:** `M-ACT-24` Docker Packaging, `.dockerignore`, CI Strictness (`mypy` 5 pkgs, ruff `BLE/S`, TS `noUncheckedIndexedAccess`), `.gitattributes` & 5-Repo Key Ceremony Prep (`M-CRIT-16`)
  - **Phase 20:** `M-ACT-25` Anti-Lying Truth Gate (`scripts/verify-truth.py`), GitHub Polish & Physical Spin 0..3 Bring-Up (`0/3 -> 3/3`) (`M-CRIT-15`)

---

## 6. Post-Fix Re-Audit Gate (15-Point Objective Verification Checklist)

1. **Zero-Key & Trust Root Proof:** `git grep "3b6a27bcceb6a42d"` returns 0 active trust-root matches; forging a pack/CUBO signature with `Ed25519(b"\x00"*32)` returns `403 SIGNATURE_INVALID`.
2. **Principal Isolation Matrix:** Live loopback TCP tests with `VD_AGENT_TOKEN` return `403`/`409` on MCP `hw_patch` (`actor_kind:"human"`), `/fab/signoff` (`actor_role:"engineer"`), `/undo`, `/redo`, `/agent/policy`, `/agent/settings`, and `/system/shutdown`.
3. **SQLite Atomicity & Auditor Proof:** Mid-batch `KeyError` on `/api/v1/patch` & `/tx/commit` rolls back Op 1 (`rev_lamport` unchanged); malformed JSON returns `400`; mismatched idempotency body returns `409`; `independent_auditor.py` vetoes stale `'accepted'` approval.
4. **Real Geometric DRC & Honest Telemetry:** Crossing traces with 10 mm distant midpoints and 5 mm LEDs at 2.54 mm pitch fail DRC; `/drc/full` never claims `kicad-cli` without running it; BOM sums real prices (`total_usd != len*0.42`).
5. **FinOps & Launcher Boot:** `/api/v1/agent/chat` makes `0` discarded BYOK calls; pre-call `402 BUDGET_CAP_EXCEEDED` survives daemon restart; `node scripts/launch.mjs --headless-check` exits `0` on Windows.
6. **License & Security Parity:** `node scripts/check-spdx-firewall.mjs` asserts `AGPL-3.0-only` parity across `LICENSE`, `package.json`, `Cargo.toml`, `pyproject.toml`, `README.md`, `docs/ARCHITECTURE.md`, `docs/RELEASE_NOTES.md`; cross-port CORS rejected; Gerber SVG XSS stripped; XML XXE returns `400`; auth rate-limit returns `429`.
7. **Schema & Restart Durability:** `board_store.init_db()` + `apply_hwir_migrations()` has 0 diffs vs `001_init.sql`; fab bundle + undo survive daemon kill/restart.
8. **Concurrency & WS DoS:** 16-thread stress test keeps `GET` p95 `<30 ms` during 3s solver `POST`; 100 MB WS frame closes with `1009` (`<2 MB` RSS delta).
9. **Live MCP & WASM SPICE:** `mcp-gateway` proxies live daemon (`0` canned mocks); `12/12` MCP v2 verbs + `POST /api/v1/sim/tran` (`eecircuit-engine`) + `POST /api/v1/kicad/erc` return real results (`0` `404`/`500`/`501` on core paths).
10. **Narad Hardening & Worktrees:** 2 parallel `.vd-worktrees/` edit without corrupting main DB; Narad on `locked=1` emits Violet Ghost (`0` DB mutation); `MEMORY.md`/`SKILL.md` edit pauses for Approval Card; `0` fixture substring cheats in `narad-core`.
11. **Dual-Mode Playwright 16-Gate (`1280×720` & `1920×1080`):** Cold Home `<1.5s`, `<350 MB` RSS, `0` WebGL; Active `<1.0 GB` RSS, `<=2` WebGL; `10×` `Studio ⇄ Narad` (`Ctrl+Shift+A`) `<30 MB` drift, `0` black canvases, `0` `pointermove` re-renders, `ui://` plugin survives.
12. **Poison-Board CI (`35+` boards):** `tests/hardware-adversarial/` catches 100% of `FG-01..25`, crossing shorts, 5 mm LED clash, split GND, and wrong `.ino` pin in `avr8js` co-sim.
13. **Protected Subsystems Lock:** Existing MCP v2 + ACP + 2-Tier Plugin Host E2E suite passes 100% unchanged.
14. **Static Analysis & Repo Gates:** `ruff` (incl. `BLE001`, `S`), `mypy` (all 5 Python pkgs), `tsc --noEmit` (`noUncheckedIndexedAccess`), `pnpm test`, `pytest` (0 DuckDB lock errors), `audit-secrets-and-paths.py`, `check-links.py`, `audit-claims-honesty.py`, and `0` `.unwrap()` in `nine-gates/src/` all exit `0`.
15. **Truth Gate & Honest Claims:** `python scripts/verify-truth.py` exits `0` and writes `.vd-cache/truth-stamp.json`; `docs/CLAIMS_REGISTER.md` preserves `NOT_FABRICATED_0_OF_3` until real `bench_reports/` exist.
