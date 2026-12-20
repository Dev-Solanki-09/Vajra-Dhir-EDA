# Phase 3 Unified Consensus Execution Implementation Plan

> **HISTORICAL / COMPLETED (`M-ACT-01..25` DONE):** Kept for audit history only. Active authority is [ARCHITECTURE_LOCK.md](../../../ARCHITECTURE_LOCK.md) and [2026-12-20-master-plan-v0.0.9.md](2026-12-20-master-plan-v0.0.9.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate all 18 reconciled `M-CRIT-01..18` defects, unify `vd-daemon` + `packages/narad-core` + `apps/workstation` Dual-Mode (`Studio ⇄ Narad`), wire all 38 backend modules through `artifact_graph.py`, and pass `scripts/verify-truth.py` before physical Spin 0..3 fabrication.

**Architecture:** 6-Layer Hub-and-Spoke reactive spine (`SQLite WAL HW-IR`, `git_truth.py`, `artifact_graph.py`, `evidence.py`, `reactive_bus.py` + `WS /ws/sync`, `approval_ledger.py` + `independent_auditor.py` + `nine-gates`) serving ONE `apps/workstation` React 19 + Dockview frontend (`Studio Mode` ⇄ `Narad Mission Control`), with `vd-kernel` 3-OS Rust CLI and `Narad` (hardened MIT `hermes-agent` core) executing strictly as `_auth_principal = "agent"`.

**Tech Stack:** Python `3.14` (`vd-daemon`, `symbolic-verifier`, `kg-brain`, `cubo-engine`, `ambient-knowledge`, `narad-core`), Rust `1.100.0` (`vd-kernel`, `hw-ir`, `nine-gates`, `tauri-shell`), TypeScript `7.0.2` + React `19.3.1` + Dockview `8.9.x` + `kicanvas` + `three.js` + `eecircuit-engine` + `avr8js` + `uPlot` + Playwright.

**Spec:** [2026-12-07-phase3-consensus-arbiter-design.md](../specs/2026-12-07-phase3-consensus-arbiter-design.md)  
**Detailed Tracker:** [task.md](../../../task.md)

## Global Constraints
- Planar geometry: signed `i64` nanometers (`1 mm = 1_000_000 nm`), angles `i32` millidegrees, entity IDs UUIDv7; zero floats in SQLite/JSONL.
- Fail-closed human locks: `_tx_actor_ctx` declared in every SQLite mutation; agents/Narad/MCP NEVER mutate `locked = 1` (`KERNEL_LOCK_VIOLATION`); `fab/signoff` strictly `_auth_principal == "human"`.
- Unified license: `AGPL-3.0-only` across `LICENSE`, `package.json`, `Cargo.toml`, `pyproject.toml`, `README.md`, `docs/ARCHITECTURE.md`, `docs/RELEASE_NOTES.md`.
- Zero `AI_SLOP_MOCK`, zero `window.alert/confirm/prompt`, zero `defaultRenderer="onlyWhenVisible"`, `renderer: 'always'` on `ui://` plugins, `0` `.unwrap()` in Ring-1 Rust `src/`, `0` `git push` without explicit user confirmation, DCO `git commit -s` on every commit.
- Preserve `NOT_FABRICATED_0_OF_3` in `docs/CLAIMS_REGISTER.md` until real `bench_reports/*.json` exist.

## Review Focus
- Mid-batch `KeyError`/`ValueError` inside `/api/v1/patch` or `/api/v1/tx/commit` must roll back all partial writes and never commit inside `reset_actor_ctx()`.
- `VD_AGENT_TOKEN` attempting privilege escalation via MCP `hw_patch` (`actor_kind:"human"`), `/fab/signoff` (`actor_role:"engineer"`), `/undo`, `/redo`, `/agent/policy`, `/agent/settings`, or `/system/shutdown` must fail closed with `403`/`409`.
- Crossing copper traces with 10 mm distant midpoints and 5 mm LEDs placed at 2.54 mm pitch must fail `drc_geometry.py` with exact coordinates.
- Switching `Studio ⇄ Narad` (`Ctrl+Shift+A`) 10× must keep `<=2` WebGL contexts, `<30 MB` heap drift, `0` black canvases, and preserve selected entities and `ui://` plugin iframes.
- Daemon kill/restart between `fab/build-bundle` and `fab/signoff`, and between `budget.json` BYOK turns, must preserve bundle state and cumulative spend caps.

---

## Session A: Phase 0–4 Tasks (`M-ACT-01` .. `M-ACT-09`)

### Task 1: Purge All-Zero Ed25519 Trust Roots (`M-ACT-01`)
**Files:**
- Modify: `packages/vd-daemon/src/bootstrap_routes.py:125-210`
- Modify: `packages/cubo-engine/src/verifier.py:15-40`
- Test: `packages/vd-daemon/tests/test_trust_roots_security.py`

**Interfaces:**
- Produces: `REVOKED_OR_DEGENERATE_TRUST_ROOTS: frozenset[str]`, `assert_valid_trust_roots(roots: dict[str, str]) -> None`

- [ ] **Step 1: Write the failing test**
  In `packages/vd-daemon/tests/test_trust_roots_security.py`, assert that signing `canonical_pack_signing_bytes()` with `Ed25519PrivateKey.from_private_bytes(b"\x00" * 32)` is rejected by both `bootstrap_routes` and `cubo-engine/src/verifier.py`, and that loading `VD_COMPANION_TRUST_ROOTS_FILE` with `3b6a27bcceb6a42d62a3a8d02a6f0d73653215771de243a63ac048a18b59da29` raises `ValueError`.
- [ ] **Step 2: Run test to verify it fails**
  Run: `python -m pytest packages/vd-daemon/tests/test_trust_roots_security.py -v`
  Expected: FAIL (zero-seed signature currently accepted).
- [ ] **Step 3: Implement trust-root purge and `assert_valid_trust_roots()`**
  Remove `3b6a27bcceb6a42d...` from `OFFICIAL_COMPANION_TRUST_ROOTS` and `OFFICIAL_CUBO_TRUST_ROOT_HEX`; add `REVOKED_OR_DEGENERATE_TRUST_ROOTS` blocklist (`b"\x00"*32`, `b"\xff"*32`); gate `VD_ALLOW_UNSIGNED_DEV` to `VD_TEST_MODE=1` (refuse if `NDA_AIRGAPPED=1`); validate `VD_COMPANION_TRUST_ROOTS_FILE` schema.
- [ ] **Step 4: Run test to verify it passes**
  Run: `python -m pytest packages/vd-daemon/tests/test_trust_roots_security.py packages/cubo-engine -q`
  Expected: PASS (`0` matches for `git grep "3b6a27bcceb6a42d"` in active roots).
- [ ] **Step 5: Commit**
  `git commit -s -m "fix(security): purge all-zero Ed25519 trust roots and harden overrides"`

### Task 2: Central Server-Side Principal Guard (`M-ACT-02`)
**Files:**
- Modify: `packages/vd-daemon/src/auth_middleware.py`
- Modify: `packages/vd-daemon/src/sync_propagator.py:290-305,800-815`
- Modify: `packages/vd-daemon/src/mcp_live_server.py:265-285,400-415`
- Modify: `packages/vd-daemon/src/fab_routes.py:170-190`
- Modify: `packages/vd-daemon/src/fab_pack_engine.py:645-670`
- Modify: `packages/vd-daemon/src/core_routes.py:618-715`
- Modify: `packages/vd-daemon/src/agent_routes.py:225-245,320-335`
- Test: `packages/vd-daemon/tests/test_principal_isolation_matrix.py`

**Interfaces:**
- Produces: `require_human_principal(handler) -> tuple[int, dict] | None` in `auth_middleware.py`

- [ ] **Step 1: Write the failing loopback TCP matrix test**
  Spawn `vd-daemon` with separate `VD_SESSION_TOKEN` and `VD_AGENT_TOKEN`; assert `VD_AGENT_TOKEN` gets `403`/`409` on MCP `hw_patch` (`actor_kind:"human"` on `locked=1`), `/api/v1/fab/signoff` (`actor_role:"engineer"`), `/undo`, `/redo`, `/tx/undo`, `/tx/redo`, `/agent/policy`, `/agent/settings`, `/agent/vault`, and `/system/shutdown`.
- [ ] **Step 2: Run test to verify it fails**
  Run: `python -m pytest packages/vd-daemon/tests/test_principal_isolation_matrix.py -v`
  Expected: FAIL (`200` returned on agent escalation vectors).
- [ ] **Step 3: Implement `require_human_principal` and fail-closed defaults**
  Flip `sync_propagator.py:295` default `_auth_principal` to `"agent"`; force `"_auth_principal": "agent"` & `"actor_kind": "agent"` in `mcp_live_server.py`; wire `require_human_principal` on all 8 privileged routes; bind `agent_role` server-side.
- [ ] **Step 4: Run test to verify it passes**
  Run: `python -m pytest packages/vd-daemon/tests/test_principal_isolation_matrix.py packages/vd-daemon/tests/test_m_act_07*.py -v`
  Expected: PASS.
- [ ] **Step 5: Commit**
  `git commit -s -m "fix(authz): enforce server-side require_human_principal across routes and MCP"`

### Task 3: Strict SQLite Atomicity, JSON Ingress, Idempotency & Auditor Fix (`M-ACT-03`)
**Files:**
- Modify: `packages/vd-daemon/src/db_tx.py:10-25`
- Modify: `packages/vd-daemon/src/daemon.py:220-230,425-438`
- Modify: `packages/vd-daemon/src/core_routes.py:455-620`
- Modify: `packages/vd-daemon/src/sync_propagator.py:335-575`
- Modify: `packages/vd-daemon/src/independent_auditor.py:30-45`
- Test: `packages/vd-daemon/tests/test_tx_atomicity_and_auditor.py`

- [ ] **Step 1: Write failing tests for partial commit, invalid JSON, idempotency conflict, and stale approval**
  Assert mid-batch `KeyError` rolls back Op 1 (`rev_lamport` unchanged); malformed non-empty JSON returns `400 INVALID_JSON`; reused `Idempotency-Key` with different body returns `409 IDEMPOTENCY_KEY_CONFLICT`; `independent_auditor.py` vetoes stale `'accepted'` approval.
- [ ] **Step 2: Run test to verify it fails**
  Run: `python -m pytest packages/vd-daemon/tests/test_tx_atomicity_and_auditor.py -v`
  Expected: FAIL.
- [ ] **Step 3: Fix `reset_actor_ctx()`, wrap routes in `sqlite_tx()`, validate JSON & body SHA-256, fix auditor predicate**
  In `db_tx.py`, `if con.in_transaction: con.rollback()` before resetting `_tx_actor_ctx`; wrap `/patch` and `/tx/commit` in `sqlite_tx()`; query `status IN ('pending', 'accepted')` in `independent_auditor.py`.
- [ ] **Step 4: Run test to verify it passes**
  Run: `python -m pytest packages/vd-daemon/tests/test_tx_atomicity_and_auditor.py -v`
  Expected: PASS.
- [ ] **Step 5: Commit**
  `git commit -s -m "fix(db): enforce sqlite_tx atomicity, strict JSON, idempotency hash, and auditor query"`

### Task 4: Exact Geometric DRC & Honest Telemetry (`M-ACT-04`)
**Files:**
- Create: `packages/vd-daemon/src/drc_geometry.py`
- Modify: `packages/vd-daemon/src/board_store.py:605-645`
- Modify: `packages/vd-daemon/src/core_routes.py:145-205`
- Modify: `packages/vd-daemon/src/sync_propagator.py:630-650`
- Test: `packages/vd-daemon/tests/test_drc_geometry_adversarial.py`

**Interfaces:**
- Produces: `segment_to_segment_distance_nm(a1, a2, b1, b2) -> int`, `check_courtyard_obb_overlaps(components) -> list[dict]`, `check_unrouted_nets(pads, traces, vias, zones) -> list[dict]`

- [ ] **Step 1: Write failing adversarial geometry & BOM tests**
  Test crossing traces `(0,0)->(20mm,0)` & `(10mm,-5mm)->(10mm,25mm)`, 5.8 mm LEDs at 2.54 mm pitch, split `GND1`/`GND2`, `/api/v1/drc/full` engine string, and real BOM sum (`!= len * 0.42`).
- [ ] **Step 2: Run test to verify it fails**
  Run: `python -m pytest packages/vd-daemon/tests/test_drc_geometry_adversarial.py -v`
  Expected: FAIL.
- [ ] **Step 3: Implement `drc_geometry.py` and wire honest endpoints**
  Use exact integer orientation `ccw(a,b,c)` + SAT OBB + Union-Find; replace midpoint DRC in `board_store.py`; return `"vd-offline-drc-v1"` when `kicad-cli` absent; query SQLite for `/stackup` & `/netclasses`; sum real BOM prices + `unpriced_count`.
- [ ] **Step 4: Run test to verify it passes**
  Run: `python -m pytest packages/vd-daemon/tests/test_drc_geometry_adversarial.py -v`
  Expected: PASS.
- [ ] **Step 5: Commit**
  `git commit -s -m "fix(drc): implement exact segment/OBB/Union-Find DRC and remove fake telemetry"`

### Task 5: Kill Wallet Burn, Fix Launcher, `AgentDockPanel` & DuckDB RO (`M-ACT-05`)
**Files:**
- Modify: `packages/vd-daemon/src/agent_routes.py:415-465`
- Modify: `packages/vd-daemon/src/agent/providers.py:185-270`
- Modify: `packages/vd-daemon/src/agent/vault.py:20-50`
- Modify: `packages/vd-daemon/src/daemon.py:165-185`
- Modify: `apps/workstation/src/components/AgentDockPanel.tsx:105-235`
- Modify: `scripts/launch.mjs:70-95`
- Modify: `packages/kg-brain/` (`open_kg_connection`), `packages/symbolic-verifier/tests/test_p9_ee_audit.py:120-130`
- Test: `packages/vd-daemon/tests/test_finops_and_launcher.py`

- [ ] **Step 1: Write failing FinOps & launcher tests**
  Assert `/agent/chat` makes `0` outbound BYOK calls before `501`, pre-call `402 BUDGET_CAP_EXCEEDED` survives daemon restart, `launch.mjs --headless-check` exits `0`, and concurrent `pytest` on `starter_kg.duckdb` passes.
- [ ] **Step 2: Run tests to verify failure**
  Run: `python -m pytest packages/vd-daemon/tests/test_finops_and_launcher.py packages/symbolic-verifier/tests/test_p9_ee_audit.py -v`
  Expected: FAIL.
- [ ] **Step 3: Implement FinOps, UI, launcher, and DuckDB RO fixes**
  Persist token ledger; enforce pre-call cap + Gemini `maxOutputTokens`; remove fake `Shift U2 +1.00 mm X` fallback in `AgentDockPanel.tsx`; use `importlib.util.find_spec()` in `launch.mjs`; add `_env_int()`; default `open_kg_connection(read_only=True)`.
- [ ] **Step 4: Run tests and `launch.mjs --headless-check`**
  Run: `python -m pytest packages/vd-daemon/tests/test_finops_and_launcher.py packages/symbolic-verifier packages/kg-brain -q; node scripts/launch.mjs --headless-check`
  Expected: Exit `0`.
- [ ] **Step 5: Commit Phase 0**
  `git commit -s -m "fix(finops,launcher): stop wallet burn, fix cold-boot probe, AgentDockPanel, and DuckDB RO"`

### Task 6–9: Phase 1–4 Consolidation (`M-ACT-06` .. `M-ACT-09`)
*(Executed strictly sequentially after Task 5 passes; each follows RED -> implement -> GREEN -> `git commit -s`)*
- [ ] **Task 6 (`M-ACT-06`):** Unify `AGPL-3.0-only` license across all manifests/docs + `check-spdx-firewall.mjs` parity check; port-exact CORS; sanitize `GerberInspectorPanel.tsx`; `defusedxml` in `fab_pack_engine.py`; `nosniff`; auth rate-limit; remove 9 `.unwrap()` in `pipeline.rs`.
- [ ] **Task 7 (`M-ACT-07`):** Canonical SQLite DDL (`005_durable_control_plane.sql`), 4-col `schema_migrations`, delete `001_v001_init.sql` & `_UNDO_STACK`, live G1–G9 gate state.
- [ ] **Task 8 (`M-ACT-08`):** Real `mcp-gateway` stdio->HTTP proxy, wire 5 remaining MCP v2 verbs + `acp_broker` `session/prompt`, wire `eecircuit-engine` WASM behind `/sim/tran|op|ac` & offline ERC behind `/kicad/erc`, unify plugin schema.
- [ ] **Task 9 (`M-ACT-09`):** Thread-local RO WAL readers for GETs, single bounded `ws_framing.py` (1 MiB / `1009`), LRU `_JOBS`/`_SESSIONS`, 38-module `artifact_graph.py` + `evidence.py` + `WS /ws/sync` `<4 KB` `STATE_DELTA`.

---

## Session B–E Tasks (`M-ACT-10` .. `M-ACT-25`)
*(Each task expands into exact RED -> GREEN -> `git commit -s` steps at the start of its corresponding Session, strictly following [task.md](../../../task.md) and [the consensus spec](../specs/2026-12-07-phase3-consensus-arbiter-design.md).)*

- [ ] **Session B (`M-ACT-10..12`, Phases 5–7):** `packages/narad-core/` (hardened MIT Hermes core) -> `.vd-worktrees/` + `hw-merge` + Artifacts/Comments -> 6 Deterministic EE Subagents.
- [ ] **Session C (`M-ACT-13..17`, Phases 8–12):** `tokens.css` + `VajraIcons.tsx` + `AppShell` -> Mode B `NaradMissionControl` -> Mode A `StudioWorkspace` + Home + God-file split -> 11 Specialist Modals / 38 Modules -> Scrubbed logging + silent-catch removal + `yamlSync.ts`.
- [ ] **Session D (`M-ACT-18..21`, Phases 13–16):** `.vd-board/` 7-layer twins + rebuild `arduino-uno-rgb-blinker` -> `avr8js`/`rp2040js`/`Renode` + `eecircuit-engine` co-sim + `FG-11..20` + `hardware_tests.yaml` -> 30+ Poison-Board CI -> 16-Gate Playwright (`1280×720` & `1920×1080`).
- [ ] **Session E (`M-ACT-22..25`, Phases 17–20):** 3-OS `vd-kernel` + Tauri v2 `get_daemon_bootstrap` -> `FG-21..25` + India/Global Fab Profiles + Blueprint Wizard + `.vdz` + KiCad 10 round-trip -> Docker/CI/`mypy`/`ruff`/`tsc`/`.gitattributes` -> `scripts/verify-truth.py` + Physical Spin 0..3 (`0/3 -> 3/3`).

---

## Self-Review
1. **Spec coverage:** Every `M-CRIT-01..18` and `M-ACT-01..25` in the consensus spec maps 1-to-1 to a task in this plan and [task.md](../../../task.md).
2. **Step scan:** Phase 0 (`M-ACT-01..05`) has concrete RED/GREEN/Commit steps with exact file paths and commands; Phases 1–20 are cleanly staged across Sessions A–E to prevent context collapse.
3. **Type consistency:** `require_human_principal`, `assert_valid_trust_roots`, `segment_to_segment_distance_nm`, `get_daemon_bootstrap`, and `artifact_graph.py` match across spec, `task.md`, and plan.
4. **Review Focus:** All 5 high-risk failure modes are explicitly pinned in Review Focus and tested in Tasks 2, 3, 4, 7, and Session D (`M-ACT-21`).
5. **Proportion:** Concise, actionable, no code transcripts.
