# Phase 3 Unified Spine Implementation Plan

> **HISTORICAL / COMPLETED THROUGH `3.4B`:** Tasks `0A`–`3.4B` are DONE (`mcp.server.skills` ruled absent in `mcp==2.3.0`; implemented via `Skills2026Extension`). Remaining `3.4C` and forward roadmap live in [ARCHITECTURE_LOCK.md](../../../ARCHITECTURE_LOCK.md) and [2026-12-20-master-plan-v0.0.9.md](2026-12-20-master-plan-v0.0.9.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Phase 3 (`Gate 2.5` + `3.1 → 3.4`) of Vajra-Dhīr EDA as a single-source-of-truth, 100% offline-reproducible hardware/agent spine covering `broker.py` (with durable handle schema), `propagator.py` over a single multiplexed `/ws/session` WebSocket, `webglBudget.ts`, Tauri IPC `Channel` `portable-pty`/VS Code sync, 3 real PEP-420 `CLI-Anything` packages + `vd harness` converter/dispatcher, stateless MCP `2026-07-28` (`mcp>=2.3.0` `MCPServer`, `Apps()`, `Skills`, `SEP-2322`, `SEP-2663`, `SEP-2640`) + coherent TS MCP v2 workspace + 5 `ui://` apps + 2-tier plugins, 4-tier skill governance, and clean strangler-fig deletion of temporary facades.

**Architecture:** Unifies **Approach 1B** (temporary strangler-fig facades during migration deleted before Phase 3 closes; 3 real backend-tested PEP-420 packages + explicit `vd harness` converter/dispatcher excluding `CLI-Anything` itself; optional `hid` feature w/ `hidapi` in `vd-hid`) with **Unified Option B + Option A** (`mcp>=2.3.0`, `click`, `prompt_toolkit`, `defusedxml`, `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0` pre-cached on `D:\` for zero-network `uv`/`pnpm` verification and zero duplicate protocol/CLI codepaths).

**Tech Stack:** Python `>=3.14,<3.15` (`uv`, `mcp>=2.3.0` `MCPServer`/`Apps`/`Skills`, `click>=8.1.8`, `prompt_toolkit>=3.0.50`, `defusedxml>=0.7.1`, `pytest`, `ruff`, `mypy`), Rust `1.100.0` (`cargo`, `portable-pty`, `wasmtime 51`, optional `hidapi`), TypeScript `7.0.2` / React `19.3.1` (`pnpm`, `dockview-react`, `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0`, `@xterm/xterm`), SQLite WAL.

**Spec:** [docs/superpowers/specs/2026-12-10-phase3-unified-spine-design.md](file:///d:/Vajra-Dhir-EDA/docs/superpowers/specs/2026-12-10-phase3-unified-spine-design.md)

---

## Global Constraints

- **Gate 2.5 First (Zero Global Host Installs):** Stage portable MSVC + Windows SDK into gitignored `.vd-runtime/msvc/` (`portable-msvc.py --accept-license`, env scoped strictly to child processes via `setup_x64.bat` env capture) and extract official KiCad 10 NSIS installer as data via portable 7-Zip into gitignored `.vd-runtime/kicad/` (`KICAD_CONFIG_HOME=.vd-cache/kicad-config`); never invoke `winget`, VS Installer, or KiCad GUI installers; never hardcode `.vd-runtime/msvc` or `.vd-runtime/kicad` as required paths in application code. Link & pass real native `cargo test` (`sugiyama_drc_test`, `prism_cst_test`, `vd-nine-gates`) and live `VD_REQUIRE_LIVE_KICAD=1` pytest (`0` skipped) before `0B → 3.4C`; gate `packages/vd-hid` (`hidapi` w/ `#[cfg(windows)]` `windows-native`) behind optional Cargo feature `hid` (`default = []`).
- **Cross-Platform Contract (Windows + macOS + Linux):** Keep core verification logic in cross-platform Python/Node scripts; guard `#[cfg(windows)]`/`#[cfg(unix)]` (Win32 Job Object + `chcp 65001` vs POSIX PTY + `drop(pair.slave)`), `msvcrt`/`fcntl` in `broker.py`, cross-platform `kicad-cli` discovery (`KICAD_CLI` -> `.vd-runtime/kicad/bin` if present -> standard Windows/macOS/Linux/Snap/Flatpak paths), PCB-Editor-only IPC (`\\.\pipe\...` vs Unix sockets), and ship `.github/workflows/phase3-cross-os.yml` across `windows-latest`, `macos-latest`, `ubuntu-latest`.
- **Coherent Option B + Option A (`D:\` Offline Locality):** Pin `mcp>=2.3.0,<3`, `click>=8.1.8`, `prompt_toolkit>=3.0.50`, `defusedxml>=0.7.1` (and explicit `httpx` if imported) in `uv.lock`/`.vd-runtime/py314`, and migrate root `package.json`, `packages/mcp-gateway`, and `apps/mcp-apps-ui` together onto `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, and `zod@^4.2.0` (removing `@modelcontextprotocol/sdk` v1). Pin `UV_CACHE_DIR` and `pnpm` `store-dir` under `D:\Vajra-Dhir-EDA\.vd-cache\`, force `opentelemetry-api`/`@opentelemetry/api` to local/no-op under `enforce_airgap()`, and test `defusedxml` against XML entity bombs on `py314`.
- **No Dual Codepaths & Zero Deprecated MCP (`SEP-2577`):** Zero second stdlib MCP protocol engine, zero duplicate `argparse` fallback alongside `click`, zero Sampling (`sampling/createMessage`), Roots (`roots/list`), Logging (`logging/setLevel`), or removed `ping`. Only interactive `prompt_toolkit` REPL prompts degrade on non-TTY stdin/stdout. Narrow `packages/mcp-gateway` strictly to ACP brokering + HTTP/stdio edge routing.
- **Single Live Channel & Native Tauri PTY:** Multiplex `sync` and `ui-control` onto **one `/ws/session` WebSocket per browser tab**; stream Tauri `portable-pty` strictly over **native Tauri IPC `Channel`** (never browser WS), calling `drop(pair.slave)` after `spawn_command` alongside `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`.
- **MCP Apps Sandbox CSP:** Replace literal `default-src 'none'` on `ui://` apps with `connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self'` + empty `connectDomains`/`resourceDomains` by default and per-bundle SHA-256 hash/nonce policy via Python SDK v2 `Apps()`.
- **KiCad 10 PCB-Editor Named Pipe Discovery:** Use `\\.\pipe\kicad-api-*` pipe enumeration on Windows (never filesystem `exists("%TEMP%\\kicad\\api.sock")`), honor `KICAD_API_SOCKET`/`KICAD_API_TOKEN`, and scope `kipy` Channel B to PCB Editor only.
- **Locked `SEP-2663`, `SEP-2640` & Durable Handle Schema:** `SEP-2663` implements strictly `tasks/get`, `tasks/update`, `tasks/cancel` (cooperative empty ack; no `tasks/list`, no `tasks/result`, never `notifications/cancelled`), persisting `mcp_task_handles`/`mcp_elicitation_handles` before `CreateTaskResult` with identical "not found" errors across unknown and cross-principal queries; `/approve/{req_id}` updates the broker handle polled by `tasks/get`. `SEP-2640` uses `mcp.server.skills.Skills` (`<= 512` files, `<= 16 MiB` per skill) with repo-pinned `TIER_0` hashes. Python SDK v2 uses `MCPServer`, `MCPError`, `async def` handlers, Pydantic alias serialization, and transport args on `run()`/`streamable_http_app()`.
- **Honest `CLI-Anything` Converter & Strangler-Fig Cutover:** Materialize only `cli_anything.{vajra,vault,kicad}` on disk; `vd harness list|run|skill|convert` excludes `CLI-Anything` itself (no `sys.meta_path`, no 211 stub dirs). Delete temporary `db_tx.py`, `sync_propagator.py`, and `mcp_live_server.py` in Task 3.4C.

---

## Review Focus

1. **Offline Cache Locality, Entity-Bomb Guard & TS v2 Coherence:** Cross-drive `uv`/`pnpm` caches, leftover `@modelcontextprotocol/sdk` v1, un-no-op'd OpenTelemetry exporters, or unsafe XML parsing fail offline/airgap security -> **pinned in Task 0B**.
2. **Strangler-Fig Residue, Dual Codepaths & Deprecated MCP Verbs:** Surviving imports to `db_tx`/`sync_propagator`/`mcp_live_server`, duplicate stdlib MCP/`argparse`, or deprecated `sampling/*`/`tasks/list`/`tasks/result` violate single-source-of-truth -> **pinned in Tasks 3.3A & 3.4C**.
3. **Cross-Principal Handle Oracle & `tasks/cancel` Semantics:** Querying another principal's `task_id` or `handle_id` must return the exact same "not found" error as an unknown ID, and `tasks/cancel` must return `{}` cooperatively -> **pinned in Tasks 3.1A & 3.3A**.
4. **Channel Contradiction, WebGL Leak & Single-File `ui://` CSP Block:** Browser opening `> 1` live WebSocket, Tauri failing to `drop(pair.slave)`, WebGL `> 3` contexts across tab switches, or literal `default-src 'none'` blocking single-file bundled scripts -> **pinned in Tasks 3.1B, 3.1C & 3.3C**.
5. **Non-TTY REPL Hang, `vd harness compile` Collision & `SEP-2640` Oversized/Unsigned Skill:** Piped `prompt_toolkit` hang, `vd harness` breaking `compile`, `CLI-Anything` listed as a target, or a `> 16 MiB` / `> 512` file / unpinned `TIER_0` skill -> **pinned in Tasks 3.2A, 3.2C & 3.4A**.

---

## Stage 0: Gate 2.5 & Coherent Offline Dependency Lock

### Task 0A: Gate 2.5 — Portable MSVC & KiCad 10 Bootstrap, Native Rust Linking, Live `kicad-cli` & Feature-Gated `vd-hid`

**Files:**
- Create: `packages/vd-hid/Cargo.toml`, `packages/vd-hid/src/lib.rs`, `packages/vd-hid/tests/hid_deadzone_test.rs`, `scripts/run-gate25.py` (cross-platform test runner scoping `.vd-runtime/msvc` env captured from `setup_x64.bat` + `.vd-runtime/kicad/bin` + `KICAD_CONFIG_HOME=.vd-cache/kicad-config` to child processes only)
- Modify: `Cargo.toml`, `packages/vd-daemon/src/kicad/cli_runner.py` (cross-platform `kicad-cli` discovery order + PCB-Editor-only Named Pipe/Unix socket probe), `packages/vd-daemon/tests/test_kicad_bridge.py` (`VD_REQUIRE_LIVE_KICAD=1` fail-closed guard)
- Test: `packages/cad-geom/tests/sugiyama_drc_test.rs`, `packages/cad-transcoder/tests/prism_cst_test.rs`, `packages/vd-hid/tests/hid_deadzone_test.rs`, `packages/vd-daemon/tests/test_kicad_bridge.py`

**Interfaces:**
- Produces (`packages/vd-hid`): `pub struct HidPose6Dof { pub tx_nm: i64, pub ty_nm: i64, pub tz_nm: i64, pub rx_mdeg: i32, pub ry_mdeg: i32, pub rz_mdeg: i32 }`, `pub fn apply_deadzone(raw: HidPose6Dof, threshold_nm: i64, threshold_mdeg: i32) -> HidPose6Dof`, Cargo feature `hid = ["dep:hidapi"]` (`default = []`) with `[target.'cfg(windows)'.dependencies] hidapi = { version = "2.6", optional = true, features = ["windows-native"] }` and `[target.'cfg(not(windows))'.dependencies] hidapi = { version = "2.6", optional = true }`.
- Produces (`cli_runner.py`): discovery order `KICAD_CLI` -> `.vd-runtime/kicad/bin` (if present) -> OS standard paths (Windows Program Files, macOS `/Applications/KiCad/...`, Linux `/usr/bin`, `/usr/local/bin`, Snap, Flatpak `org.kicad.KiCad`); PCB-Editor-only IPC probing Named Pipes (`\\.\pipe\...`) on `win32` and Unix domain sockets (`api.sock` / `api-<PID>.sock`) on Unix, honoring `KICAD_API_SOCKET`/`KICAD_API_TOKEN`.

- [ ] **Step 1: Write failing `vd-hid` test, cross-platform KiCad discovery/IPC tests, and `VD_REQUIRE_LIVE_KICAD=1` fail-closed assertion**
  Fail closed inside `test_live_kicad_cli_exports_via_daemon_rest_api` when `VD_REQUIRE_LIVE_KICAD=1` and `kicad-cli` is absent; add `packages/vd-hid/tests/hid_deadzone_test.rs` testing `apply_deadzone`; add IPC/discovery test checking `KICAD_CLI`, non-hardcoded `.vd-runtime/kicad/bin` optionality, and Named Pipe vs Unix socket gating.
- [ ] **Step 2: Run Gate 2.5 checks to verify RED before portable bootstrap**
  Run: `cargo test -p vd-cad-geom --test sugiyama_drc_test` and `$env:VD_REQUIRE_LIVE_KICAD="1"; python -m pytest packages/vd-daemon/tests/test_kicad_bridge.py -k live_kicad_cli -v`.
- [ ] **Step 3: Bootstrap portable `.vd-runtime/msvc/` & `.vd-runtime/kicad/` (zero global installs), implement `packages/vd-hid` + cross-platform `cli_runner.py` + `scripts/run-gate25.py`**
  1. Download & run `portable-msvc.py --accept-license` into `.vd-runtime/msvc/` (using temp dirs on `D:\`).
  2. Download official KiCad 10 Windows NSIS `.exe` and extract **as data** via portable 7-Zip into `.vd-runtime/kicad/` (pruning 3D models/demos/translations; zero installer execution, zero `%APPDATA%`/Registry writes).
  3. Implement `packages/vd-hid`, update `cli_runner.py`, and add `scripts/run-gate25.py` capturing `cmd /c setup_x64.bat && set` on Windows and scoping `PATH`/`INCLUDE`/`LIB`/`.vd-runtime/kicad/bin`/`KICAD_CONFIG_HOME=.vd-cache/kicad-config` strictly to child test processes.
- [ ] **Step 4: Run Gate 2.5 full native + live KiCad verification (0 skipped)**
  Run: `python scripts/run-gate25.py` executing `cargo test -p vd-cad-geom --test sugiyama_drc_test`, `cargo test -p vd-cad-transcoder --test prism_cst_test`, `cargo test -p vd-nine-gates`, `cargo test -p vd-hid`, `VD_REQUIRE_LIVE_KICAD=1 python -m pytest packages/vd-daemon/tests/test_kicad_bridge.py -k live_kicad_cli -v`, and `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1`.
- [ ] **Step 5: Commit Gate 2.5 & report exact command outputs**
  `git commit -s -m "chore(gate-2.5): portable MSVC/KiCad test runner, cross-OS kicad discovery, cargo tests & vd-hid"`

---

### Task 0B: Coherent Option B + Option A Pinning, `D:\` Caches, Airgap OTel, `defusedxml` Bomb Test & 3-OS CI Matrix

**Files:**
- Create: `.npmrc` (pinning `store-dir=D:/Vajra-Dhir-EDA/.vd-cache/pnpm-store`), `scripts/tests/test_offline_deps.py`, `.github/workflows/phase3-cross-os.yml`
- Modify: `pyproject.toml`, `uv.lock`, `package.json`, `packages/mcp-gateway/package.json`, `apps/mcp-apps-ui/package.json`, `pnpm-lock.yaml`, `packages/vd-daemon/src/egress_guard.py`, `scripts/check-spdx-firewall.mjs` (only if transitive license mapping needed)

**Interfaces:**
- Produces: `.vd-runtime/py314` w/ `mcp>=2.3.0`, `click>=8.1.8`, `prompt_toolkit>=3.0.50`, `defusedxml>=0.7.1`; TS workspace unified on `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0` (zero `@modelcontextprotocol/sdk` v1); `UV_CACHE_DIR=D:\Vajra-Dhir-EDA\.vd-cache\uv-cache`; local/no-op OTel exporter under `enforce_airgap()`.

- [ ] **Step 1: Write failing tests in `scripts/tests/test_offline_deps.py` (Review Focus #1 pinned here)**
  Assert inside `.vd-runtime/py314`:
  1. `from mcp.server import MCPServer; from mcp.shared.exceptions import MCPError; from mcp.server.apps import Apps; from mcp.server.skills import Skills` succeed.
  2. `defusedxml.ElementTree.fromstring(BILLION_LAUGHS_XML)` raises `DefusedXmlException` (XML entity-bomb protection verified on `py314`).
  3. `enforce_airgap()` sets `OTEL_TRACES_EXPORTER=none`, `OTEL_METRICS_EXPORTER=none`, `OTEL_LOGS_EXPORTER=none`, `OTEL_SDK_DISABLED=true` (local/no-op OTel exporter).
  4. Root `package.json`, `packages/mcp-gateway/package.json`, and `apps/mcp-apps-ui/package.json` contain `@modelcontextprotocol/*@^2`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0` and zero `@modelcontextprotocol/sdk` v1.
  5. `.npmrc` pins `store-dir` on `D:/`.
- [ ] **Step 2: Run test to verify RED**
  Run: `.vd-runtime/py314/Scripts/python.exe -m pytest scripts/tests/test_offline_deps.py -v` -> Expected: FAIL.
- [ ] **Step 3: Pin Python & TS v2 deps, configure `D:\` caches, update `egress_guard.py` OTel lock, add `.github/workflows/phase3-cross-os.yml` & audit SPDX**
  Set `$env:UV_CACHE_DIR = "D:\Vajra-Dhir-EDA\.vd-cache\uv-cache"`, add `mcp>=2.3.0,<3`, `click`, `prompt_toolkit`, `defusedxml` (and explicit `httpx` if imported), run `uv lock` + `uv sync --python .vd-runtime/py314/Scripts/python.exe`, run `pnpm install` with `.npmrc` `store-dir=D:/Vajra-Dhir-EDA/.vd-cache/pnpm-store`, add `.github/workflows/phase3-cross-os.yml` (`windows-latest`, `macos-latest`, `ubuntu-latest` w/ KiCad 10 + `cargo test` + `pytest` + TS + Tauri checks), then verify `uv sync --offline --locked`, `pnpm install --offline --frozen-lockfile`, `node scripts/check-spdx-firewall.mjs`, `node scripts/check-agpl3-compat.mjs`.
- [ ] **Step 4: Run `scripts/tests/test_offline_deps.py` + `scripts/verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Option B+A coherent workspace lock**
  `git commit -s -m "chore(deps): coherent MCP v2 TS/Py deps, D-drive offline caches, OTel airgap & defusedxml guard"`

---

## Subphase 3.1: Single-Writer Broker, Two-Tier Propagator, `/ws/session`, WebGL Budget & Desktop Runtime

### Task 3.1A: `broker.py` + Locked Durable Handle Schema + Temporary Strangler-Fig Seam

**Files:**
- Create: `packages/vd-daemon/src/broker.py`, `packages/vd-daemon/tests/test_broker_and_propagator.py`
- Modify: `packages/vd-daemon/src/db_tx.py` (temporary seam), `packages/vd-daemon/src/sync_propagator.py` (temporary seam), `packages/vd-daemon/src/approval_ledger.py`, `packages/vd-daemon/src/git_truth.py`, `packages/hw-merge/src/lib.rs`, `packages/cas-store/src/lib.rs`

**Interfaces:**
- Produces (`broker.py`):
  - `BrokerLockError(423)`, `RevisionConflictError(409)`, `HandleNotFoundError`
  - `broker_tx(con, *, actor_kind: str, allow_lock_override: int = 0) -> ContextManager[sqlite3.Connection]` (`.vd-cache/hwir.lock` + `RLock`, `isolation_level=None`, `BEGIN IMMEDIATE`, `cache_size=-16000; mmap_size=67108864; wal_autocheckpoint=1000`, `_tx_actor_ctx`)
  - `commit_tx(con, req: dict) -> tuple[int, dict]` (`--base-rev` -> `409`, `locked=1` -> `423`, `.vd-history/rev_<N>.patch.json`, `safe_io.atomic_write_text` + 5 s `EchoSuppressionRing`), `undo_or_redo_tx(...)`
  - `decision_add(...)` / `decision_list(...)` (`design_decisions`)
  - `branch_create(...)` / `branch_compare(...)` / `branch_merge(...)` (`.vd-worktrees/<id>/` + WAL snapshot + `hw-merge`)
  - `verify_artifact_magic(path: pathlib.Path, kind: str) -> tuple[bool, str]` (`gerber`, `excellon`, `step`, `kicad_pcb`, `kicad_sch`, `pdf`, `ipc2581`, `gds` >= 16 bytes + header)
  - **Locked Durable Handle Tables & API (`mcp_task_handles`, `mcp_elicitation_handles`):**
    Columns: `task_id` / `handle_id` (`TEXT PRIMARY KEY`, `secrets.token_urlsafe(24)` >= 128-bit CSPRNG), `principal_id TEXT NOT NULL`, `status TEXT NOT NULL CHECK(status IN ('working','input_required','completed','failed','cancelled'))`, `input_requests_json TEXT NOT NULL DEFAULT '[]'`, `result_or_error_json TEXT`, `ttl_ms INTEGER NOT NULL`, `expires_at_utc TEXT NOT NULL`, `rev_id INTEGER NOT NULL`, `cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1))`.
    Functions: `create_task_handle(con, principal_id, rev_id, ttl_ms, input_requests=None)`, `get_task_handle(con, task_id, principal_id)`, `update_task_handle(con, task_id, principal_id, ...)`, `request_task_cancel(con, task_id, principal_id)`, `create_elicitation_handle(...)`, `resolve_elicitation_handle(...)` — all enforcing `WHERE (task_id|handle_id) = ? AND principal_id = ?` and raising identical `HandleNotFoundError("Handle not found")` for both unknown IDs and cross-principal lookups.

- [ ] **Step 1: Write failing tests in `packages/vd-daemon/tests/test_broker_and_propagator.py` (Review Focus #3 cross-principal pinned here)**
  Assert: stale `base_rev` -> `409 REVISION_CONFLICT`; `locked=1` -> `423 KERNEL_LOCK_VIOLATION`; ADR + worktree create/compare/merge; `verify_artifact_magic` catches empty/spoofed artifacts for all 8 kinds; `mcp_task_handles`/`mcp_elicitation_handles` enforce `status` CHECK constraint, high-entropy CSPRNG IDs, and **byte-identical error message** for unknown ID vs cross-principal ID lookup.
- [ ] **Step 2: Run tests to verify RED**
  Run: `python -m pytest packages/vd-daemon/tests/test_broker_and_propagator.py -v` -> Expected: FAIL.
- [ ] **Step 3: Implement `broker.py`, wire temporary strangler-fig delegation in `db_tx.py` & `sync_propagator.py`, and add CAS/merge hooks**
- [ ] **Step 4: Run tests + `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.1A**
  `git commit -s -m "feat(daemon): Subphase 3.1A broker.py, durable MCP handle schema, ADR, worktrees & magic verifier"`

---

### Task 3.1B: `propagator.py`, Single `/ws/session` Channel, `useDesignStore.ts` & KiCad Named Pipe Discovery

**Files:**
- Create: `packages/vd-daemon/src/propagator.py`, `scripts/test-sync-bus.py`
- Modify: `packages/vd-daemon/src/broker.py`, `packages/vd-daemon/src/reactive_bus.py`, `packages/vd-daemon/src/artifact_graph.py`, `packages/vd-daemon/src/daemon.py`, `packages/vd-daemon/src/kicad/cli_runner.py`, `apps/workstation/src/store/useDesignStore.ts`, `apps/workstation/src/store/sessionContextBus.ts`

**Interfaces:**
- Produces (`propagator.py`): `emit_tier1_delta(...)` (`< 4 KB` `STATE_DELTA` over multiplexed `/ws/session`), `schedule_tier2_propagation(...)` (`>= 400 ms` debounced `.kicad_pcb`/`.kicad_sch`/`.ato`/`system.yaml`/`board_pins.h`/`board.repl`/`.cir`/`enclosure.py` + `artifact_graph` `STALE`), `handle_ws_session(handler)` (single live WS per tab handling both Tier-1 `STATE_DELTA`/`PROJECT_SWITCHED` push and `ui-control` reverse-RPC frames), `handle_tx_get(...)`, `handle_tx_post(...)`.
- Produces (`cli_runner.py`): Windows Named Pipe enumeration (`\\.\pipe\kicad-api-*`, never `exists("%TEMP%\\kicad\\api.sock")`), `KICAD_API_SOCKET`/`KICAD_API_TOKEN` env overrides, `scope: "pcb_editor_only"` on Channel B.
- Produces (`useDesignStore.ts`): connects **1** WebSocket to `/ws/session?tab_id=...` (`15s` keepalive + `beforeunload` teardown), anti-loop (`rev_id <= localRev` + `isApplyingSyncDelta`), `SessionContextBus` unified snapshot.

- [ ] **Step 1: Write failing tests in `scripts/test-sync-bus.py` & `test_broker_and_propagator.py` (Review Focus #4 single-channel pinned here)**
  Assert: `0` echo loops across 20 rapid edits; `< 4 KB` `STATE_DELTA`; Tier-2 debounced propagation + `STALE` invalidation; global Undo/Redo; `useDesignStore` + `uiControlBridge` share **1** `/ws/session` WS per tab; `probe_kicad_ipc()` never probes `%TEMP%\kicad\api.sock` on Windows and respects `KICAD_API_SOCKET`/`KICAD_API_TOKEN` with `scope="pcb_editor_only"`.
- [ ] **Step 2: Run tests to verify RED**
  Run: `python scripts/test-sync-bus.py` -> Expected: FAIL.
- [ ] **Step 3: Implement `propagator.py` + `/ws/session` multiplexer in `daemon.py`, fix `cli_runner.py` Named Pipe discovery, update `useDesignStore.ts` & `sessionContextBus.ts`**
- [ ] **Step 4: Run `scripts/test-sync-bus.py`, pytest, `tsc --noEmit`, & `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.1B**
  `git commit -s -m "feat(sync): Subphase 3.1B propagator.py, single /ws/session WS, Named Pipe KiCad probe & store sync"`

---

### Task 3.1C: `webglBudget.ts`, `usePanelLifecycle.ts`, Tauri IPC `Channel` `portable-pty` & VS Code Live Sync

**Files:**
- Create: `apps/workstation/src/runtime/webglBudget.ts`, `apps/workstation/src/runtime/usePanelLifecycle.ts`, `apps/workstation/tests/webglBudget.test.mjs`
- Modify: `apps/workstation/src/components/TerminalPanel.tsx`, `apps/tauri-shell/src-tauri/Cargo.toml`, `apps/tauri-shell/src-tauri/src/main.rs`, `apps/vscode-extension/src/extension.ts`

**Interfaces:**
- Produces (`webglBudget.ts`): `acquireWebGLContext(panelId, onRestore?)`, `releaseWebGLContext(panelId)`, `onHomeScreenEnter()`, `handleWebGLContextLost(panelId, canvas)`, `MAX_ACTIVE_WEBGL_CONTEXTS = 3`.
- Produces (`usePanelLifecycle.ts`): `usePanelLifecycle(api, onResize, onVisibility?)` guarding `w > 0 && h > 0`.
- Produces (`apps/tauri-shell`): Tauri commands `spawn_pty_channel(on_output: Channel<PtyOutput>, cols, rows)` + `write_pty_channel` + `resize_pty_channel` using Rust `portable-pty` over native Tauri IPC `Channel` (never browser WS), explicitly calling **`drop(pair.slave)` immediately after `spawn_command`** + Windows `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`; `launch_external_cad_synced(tool, project_path)`.

- [ ] **Step 1: Write failing `apps/workstation/tests/webglBudget.test.mjs` (Review Focus #4 WebGL/Tauri pinned here)**
  Assert: `<= 3` active WebGL contexts across 6 tab switches, `0` on Home, `webglcontextlost` recovery, `w <= 0 || h <= 0` ignored by lifecycle guard, and `apps/tauri-shell/src-tauri/src/main.rs` uses `tauri::ipc::Channel` + `drop(pair.slave)` + `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`.
- [ ] **Step 2: Run test to verify RED**
  Run: `node --test apps/workstation/tests/webglBudget.test.mjs` -> Expected: FAIL.
- [ ] **Step 3: Implement `webglBudget.ts`, `usePanelLifecycle.ts`, update `TerminalPanel.tsx` (Tauri IPC `Channel` when inside Tauri, Canvas/DOM `scrollback: 1000`), Tauri `portable-pty` + `launch_external_cad_synced`, and VS Code live `TX_COMMIT` sync**
- [ ] **Step 4: Run Node tests, `cargo test -p vajra-dhir-tauri-shell`, `workstation build`, & `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.1C & mark ledger `3.1 -> DONE`**
  `git commit -s -m "feat(runtime): Subphase 3.1C WebGL budget, lifecycle guard, Tauri IPC Channel PTY & VS Code sync"`

---

## Subphase 3.2: `CLI-Anything` Converter & Honest PEP-420 Foundation

### Task 3.2A: PEP-420 `vd_common` Foundation & Non-TTY Guard

**Files:**
- Create: `packages/vd-cli-anything/pyproject.toml`, `packages/vd-cli-anything/cli_anything/vd_common/{__init__,vd_harness_guard,repl_skin,trajectory,vd_context_packer}.py`, `packages/vd-cli-anything/tests/test_vd_common.py`
- Modify: `pyproject.toml`

**Interfaces:**
- Consumes: `broker.verify_artifact_magic`, `egress_guard.enforce_airgap`.
- Produces: `VdGuardContext`, `build_repl_prompt` + `run_repl` (`click` + `prompt_toolkit`, degrading ONLY interactive REPL prompt on non-TTY), `append_trajectory`, `pack_board_summary`/`pack_subsystem`/`pack_neighborhood_5mm`/`pack_rev_diff`.

- [ ] **Step 1: Write failing tests in `packages/vd-cli-anything/tests/test_vd_common.py` (Review Focus #5 non-TTY pinned here)**
  Assert: zero `cli_anything/__init__.py`, genuine PEP-420 namespace, `--base-rev` mismatch exits `2` w/ `StructuredRecoveryHint`, `run_repl` on non-TTY `io.StringIO` returns cleanly without hang, zero `argparse` usage, bounded context packer (`<= 450` tok).
- [ ] **Step 2: Run tests -> RED** (`python -m pytest packages/vd-cli-anything/tests/test_vd_common.py -v`)
- [ ] **Step 3: Implement `packages/vd-cli-anything/pyproject.toml` and `vd_common/*` (`click` + `prompt_toolkit`)**
- [ ] **Step 4: Install editable (`uv pip install --offline --no-deps -e packages/vd-cli-anything`), run tests + `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.2A**
  `git commit -s -m "feat(cli-anything): Subphase 3.2A PEP-420 vd_common guard, REPL skin, trajectory & context packer"`

---

### Task 3.2B: 3 Real Backend-Tested Harnesses (`vajra`, `vault`, `kicad`)

**Files:**
- Create: `packages/vd-cli-anything/cli_anything/{vajra,vault,kicad}/...`, `skills/cli-anything-{vajra,vault,kicad}/SKILL.md`
- Modify: `packages/vd-cli-anything/pyproject.toml` (`console_scripts`: `cli-anything-vajra`, `cli-anything-vault`, `cli-anything-kicad`)

- [ ] **Step 1: Write failing `test_core.py` and `test_full_e2e.py` for `vajra`, `vault`, `kicad`** (`CLI_ANYTHING_FORCE_INSTALLED=1`)
- [ ] **Step 2: Run tests -> RED** (`CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest packages/vd-cli-anything/cli_anything/ -q`)
- [ ] **Step 3: Implement `vajra`, `vault`, `kicad` PEP-420 packages + root `skills/cli-anything-*/SKILL.md` mirrors**
- [ ] **Step 4: Reinstall editable (`--offline`), run pytest + `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.2B**
  `git commit -s -m "feat(cli-anything): Subphase 3.2B 3 real backend-tested PEP-420 harnesses (vajra, vault, kicad)"`

---

### Task 3.2C: `CLI-Anything` Converter (`harness_factory.py`) & `vd harness` Dispatcher

**Files:**
- Create: `packages/vd-cli-anything/cli_anything/vd_common/harness_factory.py`, `packages/vd-cli-anything/tests/test_harness_dispatcher.py`
- Modify: `packages/cli/src/main.rs` (`vd harness list | run <project> [--json] [--dry-run] | skill <project> | convert <project>` + `materialize` alias, preserving `vd harness compile`)

**Interfaces:**
- Produces (`harness_factory.py`): `load_convertible_targets()` (reads `third_party/MANIFEST.lock.json` and excludes `CLI-Anything` itself), `list_harnesses(...)`, `run_harness(...)`, `get_harness_skill(...)`, `convert_project_to_harness(project, out_dir)` (alias `materialize_harness`).

- [ ] **Step 1: Write failing `test_harness_dispatcher.py` (Review Focus #5 `CLI-Anything` exclusion & `vd harness compile` pinned here)**
  Assert `"CLI-Anything"` excluded from `load_convertible_targets()`, zero `sys.meta_path` mutation, zero 211 stub dirs on disk, `convert_project_to_harness("ngspice", tmp_path)` emits a `click` PEP-420 skeleton + `<TARGET>.md` + `SKILL.md` + `test_core.py`, and `packages/cli/src/main.rs` keeps `vd harness compile` working.
- [ ] **Step 2: Run tests -> RED** (`python -m pytest packages/vd-cli-anything/tests/test_harness_dispatcher.py -v`)
- [ ] **Step 3: Implement `harness_factory.py` (`click` CLI) and extend `"harness"` in `packages/cli/src/main.rs`**
- [ ] **Step 4: Run pytest, `cargo test -p vd-cli`, & `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.2C & mark ledger `3.2 -> DONE`**
  `git commit -s -m "feat(cli-anything): Subphase 3.2C CLI-Anything target converter & vd harness dispatcher"`

---

## Subphase 3.3: Stateless MCP `2026-07-28`, `/ws/session` UI Control, 5 `ui://` Apps & 2-Tier Plugins

### Task 3.3A: Stateless `mcp_protocol_2026.py` (`MCPServer`), `SEP-2322`/`SEP-2663` & `owasp_sanitizer.py`

**Files:**
- Create: `packages/vd-daemon/src/mcp_protocol_2026.py`, `packages/vd-daemon/src/owasp_sanitizer.py`, `packages/vd-daemon/tests/test_mcp_2026_protocol.py`
- Modify: `packages/vd-daemon/src/mcp_live_server.py` (temporary strangler-fig seam), `packages/vd-daemon/src/daemon.py`, `packages/cli/src/main.rs` (`vd mcp serve --stdio`, `vd mcp print-config`)

**Interfaces:**
- Produces (`mcp_protocol_2026.py`):
  - Official `mcp>=2.3.0`: `MCPServer`, `MCPError`, `async def` handlers, Pydantic alias wire serialization, transport args passed strictly to `mcp.run(...)` / `mcp.streamable_http_app(...)`.
  - Stateless `2026-07-28` core: `server/discover`, `Mcp-Method`/`Mcp-Name` policy (`read_only -> edit -> verify -> release_human_gated`), `subscriptions/listen`, 12 `hw_*` + 4 `ui_*` verbs (`structuredContent`, annotations, `defer_loading`, Wasmtime 51 Code Mode), `vd://` resources, 6 prompts.
  - **Zero deprecated `SEP-2577` handlers:** zero `sampling/createMessage`, `roots/list`, `logging/setLevel`; local crop checks use direct `PyMuPDF` / local vision APIs.
  - **`SEP-2322` + `SEP-2663`:** Elicitation (`InputRequiredResult`, form + URL `/approve/{req_id}` HTTP endpoint w/ `hmac.compare_digest` + `require_human_principal`) updating `broker.py` handles polled by `tasks/get`. Implements strictly `tasks/get`, `tasks/update`, and `tasks/cancel` (cooperative empty `{}`; zero `tasks/list`, zero `tasks/result`, zero `notifications/cancelled`), persisting row in `broker.py` **before** returning `CreateTaskResult`.

- [ ] **Step 1: Write failing `packages/vd-daemon/tests/test_mcp_2026_protocol.py` (Review Focus #2 & #3 pinned here)**
  Test: `MCPServer` stateless `server/discover`, `async def` tool calls + camelCase alias serialization, zero deprecated `sampling/createMessage`/`roots/list`/`logging/setLevel`, `tasks/get`+`tasks/update`+`tasks/cancel` (returning `{}`; `tasks/list`/`tasks/result` rejected with `MCPError`), durable handle persisted before `CreateTaskResult`, cross-principal `tasks/get` returning identical "not found" error, `/approve/{req_id}` updating handle polled by `tasks/get`, `owasp_sanitizer` scrubbing prompt injection, `vd mcp print-config`.
- [ ] **Step 2: Run tests -> RED** (`python -m pytest packages/vd-daemon/tests/test_mcp_2026_protocol.py -v`)
- [ ] **Step 3: Implement `owasp_sanitizer.py`, `mcp_protocol_2026.py`, `/approve/{req_id}` HTTP route in `daemon.py`, temporary delegation in `mcp_live_server.py`, and `vd mcp serve --stdio` / `print-config` in `packages/cli/src/main.rs`**
- [ ] **Step 4: Run tests + `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.3A**
  `git commit -s -m "feat(mcp): Subphase 3.3A stateless MCP 2026-07-28 MCPServer, SEP-2322/2663 tasks & OWASP sanitizer"`

---

### Task 3.3B: Narrow `packages/mcp-gateway` to v2 ACP Broker + Edge Router

**Files:**
- Modify: `packages/mcp-gateway/src/{server,verbs,acp_broker,dual_checkpoint}.ts`, `packages/mcp-gateway/tests/mcp_server.test.mjs`, `schemas/mcp-v2-12verbs.json`

**Interfaces:**
- Uses `@modelcontextprotocol/{server,client,core,node}@^2` + `zod@^4.2.0` (zero `@modelcontextprotocol/sdk` v1, zero duplicate `2025-11-25` hand-rolled protocol parser — Python `mcp>=2.3.0` handles protocol negotiation).
- Narrowed role: ACP session/permission brokering (`acp_broker.ts`, `dual_checkpoint.ts`) + HTTP/stdio edge forwarding to `vd-daemon` `/mcp`.

- [ ] **Step 1: Update `packages/mcp-gateway/tests/mcp_server.test.mjs`**
  Assert `@modelcontextprotocol/server` v2 imports, `zod` v4 schema validation against `schemas/mcp-v2-12verbs.json` (12 `hw_*` + 4 `ui_*`), ACP airgap permission checks, and edge forwarding with `Mcp-Method`/`Mcp-Name`.
- [ ] **Step 2: Run test -> RED** (`node --test packages/mcp-gateway/tests/mcp_server.test.mjs`)
- [ ] **Step 3: Refactor `packages/mcp-gateway/src/*` onto v2 packages & update `schemas/mcp-v2-12verbs.json`**
- [ ] **Step 4: Run `pnpm --filter @vajradhir/mcp-gateway build`, `node --test packages/mcp-gateway/tests/mcp_server.test.mjs`, & `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.3B**
  `git commit -s -m "feat(mcp-gateway): Subphase 3.3B migrate gateway to MCP SDK v2 ACP broker + edge router"`

---

### Task 3.3C: Multiplexed `/ws/session` UI Control & 5 `ui://` Apps (`Apps()` + MCP Apps Sandbox CSP)

**Files:**
- Create: `apps/mcp-apps-ui/src/{VioletGhostDiffApp,BodeWaveformApp,HotspotInspectorApp,BomTradeoffPickerApp,TradeoffMatrixApp}.tsx`, `apps/mcp-apps-ui/tests/mcp_apps_csp.test.mjs`
- Modify: `apps/workstation/src/store/uiControlBridge.ts`, `apps/workstation/src/studio/WorkstationDockPanels.tsx`, `packages/vd-daemon/src/mcp_protocol_2026.py` (register `Apps()`), `packages/ui-apps/`

**Interfaces:**
- Consumes: `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0`, Python SDK v2 `Apps()`.
- Produces: 5 single-file `text/html;profile=mcp-app` resources (`ui://vajra/{violet-ghost-diff,bode-and-waveform,hotspot-inspector,bom-tradeoff-picker,tradeoff-matrix}`) with `renderer: 'always'` and **MCP Apps-compliant sandbox CSP**: `connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self'` + `connectDomains: []`, `resourceDomains: []` + per-bundle SHA-256 hash/nonce policy allowing single-file script/style; `uiControlBridge.ts` multiplexed onto `/ws/session` (`ui_capture_viewport` <= 1280px PNG).

- [ ] **Step 1: Write failing `apps/mcp-apps-ui/tests/mcp_apps_csp.test.mjs` (Review Focus #4 CSP pinned here)**
  Assert: all 5 `ui://` apps validate w/ `zod@^4.2.0` + `@modelcontextprotocol/ext-apps@^2`, CSP has `connect-src 'none'`, `frame-src 'none'`, `object-src 'none'`, `base-uri 'self'`, empty `connectDomains`/`resourceDomains`, **does NOT break single-file script execution via literal `default-src 'none'`**, and `uiControlBridge.ts` opens zero separate WebSockets (shares `/ws/session`).
- [ ] **Step 2: Run test -> RED** (`node --test apps/mcp-apps-ui/tests/mcp_apps_csp.test.mjs`)
- [ ] **Step 3: Implement the 5 `ui://` apps, wire Python `Apps()` in `mcp_protocol_2026.py`, multiplex `uiControlBridge.ts` over `/ws/session`, and set `renderer: 'always'` in `WorkstationDockPanels.tsx`**
- [ ] **Step 4: Run tests, `tsc --noEmit`, `workstation build`, & `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.3C**
  `git commit -s -m "feat(ui-apps): Subphase 3.3C 5 ext-apps v2 ui:// panels, compliant sandbox CSP & /ws/session UI RPC"`

---

### Task 3.3D: 2-Tier Plugin Host, `PluginRegistry.ts` & 2 Shipped Reference Plugins

**Files:**
- Create: `apps/workstation/src/plugins/PluginRegistry.ts`, `plugins/trace-impedance-calc/{vd-plugin.json,worker.py}`, `plugins/bom-cost-auditor/{vd-plugin.json,app.html}`, `apps/workstation/tests/pluginRegistry.test.mjs`
- Modify: `packages/vd-daemon/src/plugin_host.py`, `packages/wasm-sandbox/src/lib.rs`, `schemas/{hw-plugin.v1,worker_contract.v1}.json`, `apps/workstation/src/commands/paletteRegistry.ts`

- [ ] **Step 1: Write failing `apps/workstation/tests/pluginRegistry.test.mjs` + plugin cases in `test_mcp_2026_protocol.py`**
- [ ] **Step 2: Run test -> RED** (`node --test apps/workstation/tests/pluginRegistry.test.mjs`)
- [ ] **Step 3: Implement `PluginRegistry.ts`, upgrade `plugin_host.py` (`unload_plugin`, `notifications/tools/list_changed`) & `wasm-sandbox`, ship `plugins/trace-impedance-calc/` + `plugins/bom-cost-auditor/`**
- [ ] **Step 4: Run tests + `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.3D & mark ledger `3.3 -> DONE`**
  `git commit -s -m "feat(plugins): Subphase 3.3D 2-tier capability-gated plugin host, hot-unload & 2 reference plugins"`

---

## Subphase 3.4: 4-Tier Governance, `SEP-2640` Skills, Config Sync & Strangler-Fig Cutover

### Task 3.4A: 4-Tier Skill Governance, `mcp.server.skills.Skills` (`SEP-2640`) & 4 Starter Skills

**Files:**
- Create: `packages/narad-core/narad_core/skill_governance.py`, `.agents/skills/vd-{datasheet-vision-extractor,cli-anything-meta-harness,part-selector-vault,spec-architect}/SKILL.md`, `packages/narad-core/tests/test_skill_governance_and_configs.py`
- Modify: `packages/narad-core/narad_core/skills.py`, `packages/vd-daemon/src/mcp_protocol_2026.py` (wire `mcp.server.skills.Skills`)

**Interfaces:**
- Produces (`skill_governance.py`): `SkillTrustTier` (`TIER_0..TIER_3`), `MAX_SKILL_FILES = 512`, `MAX_SKILL_BYTES = 16 * 1024 * 1024`, `compute_skill_manifest(skill_dir)` (deterministic SHA-256 file map enforcing `<= 512` files / `<= 16 MiB`), `verify_tier0_pinned_hashes(skill_dir, pinned_hashes)` (unsigned MCP digests treated as integrity-only; `TIER_0` trust requires repo-pinned hash match).
- Produces (`mcp_protocol_2026.py`): wires `mcp.server.skills.Skills` (`skill://`, `skills/list`, `skills/get`, `resources/read`) w/ `skills.py` local fallback.

- [ ] **Step 1: Write failing tests in `packages/narad-core/tests/test_skill_governance_and_configs.py` (Review Focus #5 `SEP-2640` limits & `TIER_0` pinned hashes pinned here)**
  Assert: `TIER_3` blocks script execution; `SKILL.md >= 500` lines rejected; `> 512` files or `> 16 MiB` skill rejected; unsigned runtime SHA-256 alone cannot elevate to `TIER_0` without repo-pinned hash match; `mcp.server.skills.Skills` `skills/list` + `skills/get` return deterministic digests for the 4 `vd-*` skills.
- [ ] **Step 2: Run tests -> RED** (`python -m pytest packages/narad-core/tests/test_skill_governance_and_configs.py -v`)
- [ ] **Step 3: Implement `skill_governance.py`, wire `mcp.server.skills.Skills` in `mcp_protocol_2026.py` + `skills.py`, author the 4 starter `vd-*` skills**
- [ ] **Step 4: Run tests + `verify.ps1` -> GREEN**
- [ ] **Step 5: Commit Task 3.4A**
  `git commit -s -m "feat(skills): Subphase 3.4A 4-tier skill governance, SEP-2640 Skills & 4 starter skills"`

---

### Task 3.4B: `AGENT_MANIFEST.toml`, `CLAUDE.md`, Validators & Harness Governance Sync

**Files:**
- Create: `AGENT_MANIFEST.toml` (includes `TIER_0` repo-pinned skill SHA-256 table), `CLAUDE.md`, `scripts/{validate-skills,audit-cli-parity,sync-agent-configs}.py`
- Modify: `AGENTS.md`, `DECISIONS.md`, `feature_list.json` (`H01..H05` recording Phase 3 invariants + facade-deletion gate)

- [ ] **Step 1: Add manifest-drift, `TIER_0` pinned-hash & CLI-parity tests to `test_skill_governance_and_configs.py`**
- [ ] **Step 2: Run tests -> RED** (`python -m pytest packages/narad-core/tests/test_skill_governance_and_configs.py -k "manifest or parity" -v`)
- [ ] **Step 3: Author `AGENT_MANIFEST.toml`, `CLAUDE.md`, `scripts/{validate-skills,audit-cli-parity,sync-agent-configs}.py`, sync `AGENTS.md`, and update `DECISIONS.md` + `feature_list.json`**
- [ ] **Step 4: Run validators + tests + `verify.ps1` -> GREEN**
  Run: `python scripts/validate-skills.py`, `python scripts/audit-cli-parity.py`, `python scripts/sync-agent-configs.py --check`, `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1`.
- [ ] **Step 5: Commit Task 3.4B**
  `git commit -s -m "feat(governance): Subphase 3.4B AGENT_MANIFEST, CLAUDE.md, validators & harness governance sync"`

---

### Task 3.4C: Strangler-Fig Cutover, Facade Deletion & Phase 3 Master Exit Gate

**Files:**
- Delete: `packages/vd-daemon/src/db_tx.py`, `packages/vd-daemon/src/sync_propagator.py`, `packages/vd-daemon/src/mcp_live_server.py`
- Modify: all remaining callers across `packages/vd-daemon/src/*.py`, `packages/vd-daemon/tests/*.py`, `scripts/*.py`, `PROGRESS.md`, `.vd-cache/v5_execution_ledger.json`

- [ ] **Step 1: Add exit-gate test in `packages/vd-daemon/tests/test_broker_and_propagator.py` (Review Focus #2 pinned here)**
  Assert: `db_tx.py`, `sync_propagator.py`, and `mcp_live_server.py` do NOT exist on disk; zero files under `packages/` or `scripts/` import them; zero `@modelcontextprotocol/sdk` v1 remains in any `package.json`; zero deprecated `sampling/createMessage`/`roots/list`/`logging/setLevel` or `tasks/list`/`tasks/result` exist in `mcp_protocol_2026.py`; zero duplicate `argparse` or stdlib MCP handlers exist.
- [ ] **Step 2: Run test -> RED** (`python -m pytest packages/vd-daemon/tests/test_broker_and_propagator.py -k "facade_deleted" -v`)
- [ ] **Step 3: Rewire all callers to `broker.py`, `propagator.py`, and `mcp_protocol_2026.py`; update `artifact_graph.py`; delete `db_tx.py`, `sync_propagator.py`, and `mcp_live_server.py`**
- [ ] **Step 4: Run Complete Phase 3 Master Exit Gate (Offline Mode)**
  Run sequentially:
  - `uv sync --offline --locked` & `pnpm install --offline --frozen-lockfile`
  - `python -m pytest packages/vd-daemon/tests/ packages/vd-cli-anything/ packages/narad-core/tests/ packages/symbolic-verifier/tests/ scripts/tests/test_offline_deps.py -q`
  - `node --test packages/crossprobe-bus/tests/crossprobe.test.mjs packages/mcp-gateway/tests/mcp_server.test.mjs apps/workstation/tests/workstation.test.mjs apps/workstation/tests/webglBudget.test.mjs apps/workstation/tests/pluginRegistry.test.mjs apps/mcp-apps-ui/tests/mcp_apps_csp.test.mjs`
  - `python scripts/validate-skills.py`
  - `python scripts/audit-cli-parity.py`
  - `python scripts/sync-agent-configs.py --check`
  - `python scripts/test-sync-bus.py`
  - `pnpm --filter @vajradhir/workstation build`
  - `cargo test --workspace` (and `cargo metadata --locked --format-version 1`)
  - `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1`
- [ ] **Step 5: Update `PROGRESS.md` & `.vd-cache/v5_execution_ledger.json` (`3.1..3.4 -> DONE`), run `graphify update .`, and commit**
  `git commit -s -m "feat(spine): Phase 3 sync, CLI-Anything, MCP 2026-07-28, SEP-2640, plugins & facade cutover"`

---

## Self-Review Check (Completed)

1. **7 Corrections Coverage:**
   - #1 TS MCP v2 coherence (`@modelcontextprotocol/{server,client,core,node}@^2`, `ext-apps@^2`, `zod@^4.2.0`, narrowed `mcp-gateway`) -> Tasks `0B`, `3.3B`, `3.4C`.
   - #2 Deprecated Sampling/Roots/Logging removed (`SEP-2577`) -> Task `3.3A` & `3.4C`.
   - #3 Single `/ws/session` WS per tab + Tauri IPC `Channel` `portable-pty` + `drop(pair.slave)` + `JobObject` -> Tasks `3.1B`, `3.1C`, `3.3C`.
   - #4 MCP Apps sandbox CSP (`connect-src 'none'`, `frame-src 'none'`, `object-src 'none'`, `base-uri 'self'` + per-bundle SHA-256 hash/nonce, `Apps()`) -> Task `3.3C`.
   - #5 `hidapi` (`windows-native`, `hid` feature), KiCad 10 PCB-Editor Named Pipe probe + overrides, `UV_CACHE_DIR` & `pnpm` `store-dir` on `D:\`, airgapped OTel no-op, `py314` `defusedxml` entity-bomb test -> Tasks `0A`, `0B`, `3.1B`.
   - #6 `SEP-2663` (`tasks/get|update|cancel` only, persist before `CreateTaskResult`, `/approve/{req_id}` endpoint), `SEP-2640` (`mcp.server.skills.Skills`, `<=512` files/`<=16 MiB`, repo-pinned `TIER_0` hashes), Python SDK v2 invariants -> Tasks `3.3A`, `3.4A`, `3.4B`.
   - #7 Locked `mcp_task_handles` & `mcp_elicitation_handles` columns + identical cross-principal/unknown error -> Task `3.1A`.
2. **No Dual Codepaths & Honest `CLI-Anything`:** Verified across Tasks `0B`, `3.2A–3.2C`, `3.3A–3.3B`, and `3.4C`.
3. **Zero Code Edits Made:** Only spec and plan markdown artifacts updated.
