# Phase 3 Unified Spine Design (`Gate 2.5` + `3.1 → 3.4`)

> **HISTORICAL / SUPERSEDED FORWARD:** Kept as the Phase 3 spine reference (`3.1–3.4B` DONE). Superseded forward by [ARCHITECTURE_LOCK.md](../../../ARCHITECTURE_LOCK.md) (adds Hardware-Adaptive Governor, 3-Tile Narad Dual-LLM UX, Dec 2026 version pins, and removes `mcp.server.skills` / `py312-cad` / unverified `SEP-3415`).

**Date:** 2026-12-10  
**Branch:** `feat/v0.0.9-frontier`  
**Authoritative Roadmap:** [.archive/PHASE-4-OF-VD-EDA/implementation_plan.md](file:///d:/Vajra-Dhir-EDA/.archive/PHASE-4-OF-VD-EDA/implementation_plan.md#L393-L508)  
**Locked Posture:** Unified **Approach 1B** + Unified **Option B (Pinned Upstream) + Option A (100% Offline Runtime & Zero Dual Codepaths)**

---

## 1. Intent & Why

Phase 3 elevates Vajra-Dhīr EDA from its Phase 0–2 backend and CST foundation into a single-source-of-truth, offline-reproducible, agent-native and human-native spine across four stages:
1. **Gate 2.5 (Mandatory Pre-Phase-3 Verification Gate):** Close the Phase 2 Windows/KiCad host caveats by linking and executing real native `cargo test` (`sugiyama.rs`, `full_copper_drc.rs`, `prism_cst.rs`, `nine-gates`) and removing the `1 skipped` live `kicad-cli` test before adding new OS-coupled Rust code, while placing `packages/vd-hid` (`hidapi` w/ `windows-native`) behind an optional Cargo feature flag (`hid`, off by default).
2. **Subphase 3.1 (Single-Writer Broker, Two-Tier Propagator, WebGL Budget & Desktop Runtime):** Serialize all HW-IR writes and durable MCP handles (`mcp_task_handles`, `mcp_elicitation_handles`) in `broker.py`, enforce `< 4 KB` Tier-1 deltas + debounced Tier-2 multi-artifact propagation in `propagator.py`, multiplex sync and UI control onto **one `/ws/session` WebSocket per browser tab**, bound WebGL contexts (`<= 3`, `0` on Home) via `webglBudget.ts` and `usePanelLifecycle.ts`, stream Tauri `portable-pty` over native Tauri IPC `Channel`, fix KiCad 10 PCB-Editor-only Windows Named Pipe discovery, and wire VS Code live `TX_COMMIT` sync.
3. **Subphase 3.2 (`CLI-Anything` Converter & Honest PEP-420 Foundation):** Use the `HKUDS/CLI-Anything` methodology (`packages/vd-cli-anything/`, `harness_factory.py`) **as the converter/generator** that turns Vajra-Dhīr's integrated projects into agent-native CLIs (not wrapping `CLI-Anything` itself as a target app). Ship **only** the 3 bespoke, backend-tested filesystem PEP-420 namespace packages (`cli_anything.vajra`, `cli_anything.vault`, `cli_anything.kicad`) with real `console_scripts` and `skills/cli-anything-*/SKILL.md`, paired with one explicit `vd harness` converter & manifest registry (`list | run | skill | convert`) over convertible targets in `third_party/MANIFEST.lock.json` (excluding `CLI-Anything` itself) — banning both ~1,000-file stub bloat and `sys.meta_path` virtual-import magic.
4. **Subphase 3.3 & 3.4 (Stateless MCP `2026-07-28`, `SEP-2640` Skills, Governance & Strangler-Fig Cutover):** Build stateless `mcp_protocol_2026.py` (`mcp>=2.3.0` `MCPServer`, `MCPError`, `async def` handlers, `Apps()`, `mcp.server.skills.Skills`, `SEP-2322` Elicitation, `SEP-2663` Tasks, `SEP-2640` Skills, zero deprecated Sampling/Roots/Logging) + `owasp_sanitizer.py`, migrate the entire TS workspace (`package.json`, `packages/mcp-gateway`, `apps/mcp-apps-ui`) coherently onto `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, and `zod@^4.2.0` (narrowing `packages/mcp-gateway` to ACP brokering + HTTP/stdio edge routing), build all 5 `ui://` apps with MCP Apps-compliant sandbox CSP, wire `PluginRegistry.ts` + 2 shipped plugins, add 4-tier skill governance + `AGENT_MANIFEST.toml` + `CLAUDE.md` + `AGENTS.md` sync, and **delete temporary strangler-fig facades** (`sync_propagator.py`, `db_tx.py`, `mcp_live_server.py`) before closing Phase 3.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Zero-Network Reproducibility (`Option B + Option A`):** Pin `mcp>=2.3.0`, `click>=8.1.8`, `prompt_toolkit>=3.0.50`, `defusedxml>=0.7.1` in `uv.lock`/`.vd-runtime/py314`, and `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0` across root + workspace `package.json` / `pnpm-lock.yaml`. Pin `UV_CACHE_DIR` and `pnpm` `store-dir` on `D:\` (same drive as the repo), force `@opentelemetry/api` / `opentelemetry-api` to a local/no-op exporter under `enforce_airgap()`, verify `check-spdx-firewall.mjs` & `check-agpl3-compat.mjs`, and test `defusedxml` against XML entity bombs on `py314`.
- **Strict Single-Source-of-Truth (`No Dual Codepaths`):** Keep domain state and validation pure inside `broker.py`. Do **not** build a second stdlib MCP protocol engine or duplicate `argparse` CLI fallback alongside `mcp`/`click`, and do **not** leave `@modelcontextprotocol/sdk` v1 in `mcp-gateway`. Only interactive `prompt_toolkit` REPL prompts may degrade cleanly on non-TTY stdin/stdout.
- **Clean Strangler-Fig Cutover:** Use `sync_propagator.py`, `db_tx.py`, and `mcp_live_server.py` strictly as temporary strangler-fig seams during intermediate subphase commits, then migrate all internal callers directly onto `broker.py`, `propagator.py`, and `mcp_protocol_2026.py` and **delete the temporary facades** before Phase 3 closes.
- **Honest `CLI-Anything` Conversion & Discovery:** `HKUDS/CLI-Anything` is our converter methodology (`vd_common/` + `harness_factory.py` + `vd-cli-anything-meta-harness` skill), **not** a target tool wrapped by a CLI. Only real backend-tested tools get committed PEP-420 filesystem packages (`cli_anything.vajra`, `cli_anything.vault`, `cli_anything.kicad`) with `console_scripts`; convertible target projects in `third_party/MANIFEST.lock.json` (excluding `CLI-Anything` itself) are listed, dispatched, and converted on demand via `vd harness`.
- **Protocol-Accurate MCP `2026-07-28` (`SEP-2322`, `SEP-2663`, `SEP-2640`):** Stateless `MCPServer` (`async def`, `MCPError`, alias wire serialization, transport kwargs passed to `run()`/`streamable_http_app()`), zero deprecated Sampling/Roots/Logging (`SEP-2577`), `SEP-2322` elicitation + workstation `/approve/{req_id}` polled via `SEP-2663` `tasks/get|update|cancel`, and `SEP-2640` `mcp.server.skills.Skills` with repo-pinned hashes for `TIER_0`.

### Non-Goals
- Implementing Phase 4–12 domain editors (`Schematic2DPanel`, `Pcb2DPanel`, `Viewport3DPanel`, `ConstraintManagerPanel`, `Silicon` pack) beyond Phase 3's runtime/sync/UI-control contracts.
- Committing auto-generated `cli_anything.<pkg>` stubs for all 214 third-party entries.
- Putting 6-DOF HID hardware linking (`hidapi`) on the critical path of Phase 3.1.

### Anti-Goals (Failure Even If Tests Pass)
- Maintaining dual protocol stacks (e.g., `@modelcontextprotocol/sdk` v1 alongside v2, a hand-rolled JSON-RPC MCP fallback alongside `mcp` v2 `MCPServer`, or an `argparse` fallback alongside `click`).
- Implementing deprecated `sampling/createMessage`, `roots/list`, `logging/setLevel`, or unsupported `tasks/list`, `tasks/result`, or `notifications/cancelled` for `SEP-2663` tasks.
- Opening two live WebSockets per browser tab (`/ws/sync` + `/ws/ui-control`) or streaming Tauri `portable-pty` over a browser WebSocket instead of Tauri IPC `Channel`.
- Using literal `default-src 'none'` on single-file `ui://` apps (which breaks inline bundled JS/CSS) or omitting `connect-src 'none'`.
- Checking Windows KiCad 10 IPC with `os.path.exists("%TEMP%\\kicad\\api.sock")` or assuming Schematic Editor IPC exists.
- Leaving `sync_propagator.py`, `db_tx.py`, or `mcp_live_server.py` on disk after Phase 3 sign-off, or using `sys.meta_path` virtual import hooks.

---

## 3. Hard Constraints (`INVARIANTS.md` & Locked Architecture)

- **Geometry & IDs:** Signed `i64` nanometers (`1 mm = 1_000_000 nm`), signed `i32` millidegrees, RFC-9562 UUIDv7 IDs; zero float geometry persisted in SQLite/JSONL.
- **Single-Writer SQLite & Locks:** Every mutation acquires `.vd-cache/hwir.lock` + `RLock` + `BEGIN IMMEDIATE` (`isolation_level=None`), sets `_tx_actor_ctx`, checks `--base-rev` (`409` / CLI `exit 2`), enforces `locked=1` (`KERNEL_LOCK_VIOLATION` -> HTTP `423`), and writes rolling `.vd-history/rev_<N>.patch.json`.
- **Security & Airgap:** `127.0.0.1` loopback only, `enforce_airgap()` (with local/no-op OpenTelemetry exporter), `defusedxml` (verified against XML entity bombs on `py314`), `safe_io.atomic_write_text`, OWASP prompt-injection sanitizer + immutable audit JSONL, `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` + `drop(pair.slave)` on PTYs, zero `eval()` / `new Function()` / `shell=True` / bare `except: pass` / `.unwrap()` in Ring-1 Rust crates.
- **Desktop & Channel Budgets:** `<= 3` simultaneous WebGL contexts (`0` on Home), **`1` multiplexed `/ws/session` live WebSocket per browser tab** (`15s` keepalive + `beforeunload` teardown; Tauri `portable-pty` over native Tauri IPC `Channel`), `< 4 KB` `STATE_DELTA`, `<= 1280px` PNG viewport capture, `renderer: 'always'` on `ui://` Dockview panels, MCP Apps-compliant sandbox CSP (`connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self'` + single-file hash/nonce policy).
- **Offline Cache Locality (`D:\`):** `UV_CACHE_DIR` and `pnpm` `store-dir` pinned under `D:\Vajra-Dhir-EDA\.vd-cache\` so Windows hardlinks/cache reads stay on `D:\`.

---

## 4. Architecture & Unified Boundaries

```mermaid
flowchart TB
    subgraph Edges["Thin Transport & UI Edges (Zero Business State)"]
        WS["Workstation UI (1x /ws/session WS: sync + ui-control, webglBudget <=3)"]
        Tauri["Tauri Shell (portable-pty over Tauri IPC Channel + drop slave + JobObject)"]
        VS["VS Code Extension (127.0.0.1:41900 TX_COMMIT + diagnostics)"]
        CLI["3 Real PEP-420 CLIs (click + prompt_toolkit) + vd harness converter/dispatcher"]
        MCP["mcp_protocol_2026.py (Stateless MCPServer >=2.3.0, Apps(), Skills, SEP-2322, SEP-2663)"]
        GW["packages/mcp-gateway (@modelcontextprotocol/* v2: ACP Broker + Edge Router ONLY)"]
    end

    subgraph Core["Single-Source-of-Truth Spine (packages/vd-daemon/src/)"]
        Broker["broker.py (hwir.lock, WAL, mcp_task_handles, mcp_elicitation_handles, ADR, Worktrees, Magic)"]
        Prop["propagator.py (Tier-1 <4KB WS Delta + Tier-2 >=400ms Debounced Artifacts)"]
        San["owasp_sanitizer.py + plugin_host.py"]
    end

    WS <-->|"/ws/session + POST /tx + /approve/{req_id}"| Broker
    Tauri -->|"/api/v1/tx/*"| Broker
    VS -->|"/api/v1/tx/*"| Broker
    CLI --> Broker
    GW -->|"ACP / Edge Proxy -> /mcp"| MCP
    MCP --> San --> Broker
    Broker --> Prop --> WS
```

### Lifecycle of Strangler-Fig Facades (`3.1 → 3.4`)
1. **Intermediate Phase (`3.1`–`3.3`):** `db_tx.py`, `sync_propagator.py`, and `mcp_live_server.py` remain strictly as thin delegation shims forwarding to `broker.py`, `propagator.py`, and `mcp_protocol_2026.py` so existing Phase 0–2 suites pass on every intermediate commit.
2. **Cutover & Deletion (`3.4`):** Migrate all internal callers across `packages/vd-daemon/src/`, `packages/vd-daemon/tests/`, and `scripts/` directly onto `broker.py`, `propagator.py`, and `mcp_protocol_2026.py`; update `artifact_graph.py` (`REGISTERED_BACKEND_MODULES`); **delete `db_tx.py`, `sync_propagator.py`, and `mcp_live_server.py`**; enforce their absence in the Phase 3 exit gate.

---

## 5. Stage Specifications

### Stage 0: Gate 2.5 & Offline Dependency Lock (`Option B + Option A`)
- **Gate 2.5 Portable Bootstrap & Toolchain Verification (Zero Global Host Installs):**
  - Bootstrap standalone MSVC + Windows SDK (`kernel32.lib`, `cl.exe`, `link.exe`) into gitignored `.vd-runtime/msvc/` via `portable-msvc.py --accept-license` (temp downloads on `D:\`) and capture `cmd /c setup_x64.bat && set` inside a native child-process env helper (never invoking `.bat` directly in PowerShell where env vars drop).
  - Download the official KiCad 10 Windows NSIS installer and extract **as data** via portable 7-Zip into gitignored `.vd-runtime/kicad/`, pruning unused 3D models/demos/translations; scope `.vd-runtime/kicad/bin` and `KICAD_CONFIG_HOME=.vd-cache/kicad-config` to the test process only. Keep `.vd-runtime/msvc/` and `.vd-runtime/kicad/` strictly gitignored developer host shims (never hardcoded as required paths in app code).
  - Execute and pass real native `cargo test -p vd-cad-geom --test sugiyama_drc_test`, `cargo test -p vd-cad-transcoder --test prism_cst_test`, `cargo test -p vd-nine-gates`, and live `pytest packages/vd-daemon/tests/test_kicad_bridge.py -k live_kicad_cli` (with `VD_REQUIRE_LIVE_KICAD=1`, **0 skipped**).
  - Add `packages/vd-hid` to `Cargo.toml` using **`hidapi`** (`[target.'cfg(windows)'.dependencies] hidapi = { version = "2.6", optional = true, features = ["windows-native"] }`, `[target.'cfg(not(windows))'.dependencies] hidapi = { version = "2.6", optional = true }`) gated behind Cargo feature `hid` (`default = []`) with a pure-Rust default software trait/deadzone simulator so 6-DOF hardware never blocks `cargo test` or `3.1`.
- **Coherent Python & TS Dependency Pinning, `D:\` Offline Cache & 3-OS CI:**
  - Python: pin `mcp>=2.3.0,<3`, `click>=8.1.8`, `prompt_toolkit>=3.0.50`, `defusedxml>=0.7.1` (and explicit `httpx` if any module imports it) in `pyproject.toml` (`uv lock` -> `uv.lock`) and sync into `.vd-runtime/py314`.
  - TypeScript (Coherent v2 Migration): update root `package.json`, `packages/mcp-gateway/package.json`, and `apps/mcp-apps-ui/package.json` together to `@modelcontextprotocol/server@^2`, `@modelcontextprotocol/client@^2`, `@modelcontextprotocol/core@^2`, `@modelcontextprotocol/node@^2`, `@modelcontextprotocol/ext-apps@^2`, and `zod@^4.2.0` (removing `@modelcontextprotocol/sdk` v1 everywhere).
  - Offline Locality & Airgap: pin `UV_CACHE_DIR=D:\Vajra-Dhir-EDA\.vd-cache\uv-cache` and `.npmrc` `store-dir=D:/Vajra-Dhir-EDA/.vd-cache/pnpm-store`; verify `uv sync --offline --locked`, `pnpm install --offline --frozen-lockfile`, `check-spdx-firewall.mjs`, `check-agpl3-compat.mjs`; configure `opentelemetry-api` / `@opentelemetry/api` to a local/no-op exporter under `enforce_airgap()`; add a `py314` XML entity-bomb test verifying `defusedxml` rejects malicious payloads.
  - Cross-Platform CI: add `.github/workflows/phase3-cross-os.yml` running `cargo test`, `pytest`, TypeScript checks, and Tauri build checks natively across `windows-latest`, `macos-latest`, and `ubuntu-latest` (with ephemeral KiCad 10 in CI).

### Subphase 3.1: `broker.py` (w/ Durable Handle Schema), `propagator.py`, `/ws/session`, `webglBudget.ts` & Desktop Runtime
- **`packages/vd-daemon/src/broker.py`:**
  - `.vd-cache/hwir.lock` (`msvcrt`/`fcntl`) + `RLock` + `isolation_level=None` (`BEGIN IMMEDIATE / COMMIT / ROLLBACK`, `cache_size=-16000; mmap_size=67108864; wal_autocheckpoint=1000`); `--base-rev` -> `REVISION_CONFLICT` (`409` / CLI `exit 2`); `locked=1` -> `KERNEL_LOCK_VIOLATION` (`423`).
  - **Locked Durable Handle Tables (`mcp_task_handles`, `mcp_elicitation_handles`):**
    - `mcp_task_handles`: `task_id TEXT PRIMARY KEY` (CSPRNG `secrets.token_urlsafe(24)` >= 128-bit entropy), `principal_id TEXT NOT NULL`, `status TEXT NOT NULL CHECK(status IN ('working','input_required','completed','failed','cancelled'))`, `input_requests_json TEXT NOT NULL DEFAULT '[]'`, `result_or_error_json TEXT`, `ttl_ms INTEGER NOT NULL`, `expires_at_utc TEXT NOT NULL`, `rev_id INTEGER NOT NULL`, `cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1))`.
    - `mcp_elicitation_handles`: `handle_id TEXT PRIMARY KEY` (CSPRNG `>= 128-bit` token), `task_id TEXT`, `principal_id TEXT NOT NULL`, `status TEXT NOT NULL CHECK(status IN ('working','input_required','completed','failed','cancelled'))`, `input_requests_json TEXT NOT NULL DEFAULT '[]'`, `result_or_error_json TEXT`, `ttl_ms INTEGER NOT NULL`, `expires_at_utc TEXT NOT NULL`, `rev_id INTEGER NOT NULL`, `cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1))`.
    - **Cross-Principal Isolation:** All handle queries filter `WHERE (task_id|handle_id) = ? AND principal_id = ?` and return **identical "not found" errors** for unknown handles and cross-principal lookups (no existence oracle).
  - Rolling `.vd-history/rev_<N>.patch.json`, `safe_io.atomic_write_text` + 5 s `EchoSuppressionRing`, `decision_add`/`decision_list` (`design_decisions`), `branch_create`/`branch_compare`/`branch_merge` (`.vd-worktrees/<id>/` + WAL snapshots + `packages/hw-merge`), `verify_artifact_magic(path, kind)` (`gerber`, `excellon`, `step`, `kicad_pcb`, `kicad_sch`, `pdf`, `ipc2581`, `gds` >= 16 bytes + header).
- **`packages/vd-daemon/src/propagator.py` + `apps/workstation/src/store/useDesignStore.ts` + `/ws/session`:**
  - Tier-1 (`< 50 ms`): commits SQLite (`rev_id + 1`), broadcasts `< 4 KB` `STATE_DELTA` over multiplexed **`/ws/session`** + `BroadcastChannel`, enforces anti-loop (`rev_id <= localRev` + `isApplyingSyncDelta = true`).
  - Tier-2 (`>= 400 ms` debounced cancellable queue): propagates `.kicad_pcb`, `.kicad_sch`, AST `.ato`, `system.yaml`, `board_pins.h`, `board.repl`, `.cir`, `enclosure.py`; marks downstream stages `STALE(rev_id)` in `artifact_graph.py`.
  - Single **`/ws/session`** WebSocket per browser tab (`15s` keepalive + `beforeunload` teardown) carrying **both** Tier-1 `STATE_DELTA`/`PROJECT_SWITCHED` push frames and `ui-control` JSON-RPC reverse-RPC frames; 60 FPS `setTransientPreview` over `CrossProbeBus` + `BroadcastChannel`; global `Ctrl+Z`/`Ctrl+Shift+Z` -> `/api/v1/tx/undo` & `/redo`; `GET /api/v1/tx/diff?since_rev=<N>`; unified `SessionContextBus`.
- **KiCad 10 PCB-Editor IPC & Desktop Runtime:**
  - `packages/vd-daemon/src/kicad/cli_runner.py`: fix Windows Named Pipe discovery (`\\.\pipe\kicad-api-*` via `os.listdir(r"\\.\pipe")` / Win32 pipe enumeration — **never** `os.path.exists("%TEMP%\\kicad\\api.sock")`), honor `KICAD_API_SOCKET` and `KICAD_API_TOKEN` overrides, and explicitly scope Channel B (`kipy`) to **PCB Editor only**.
  - `apps/workstation/src/runtime/webglBudget.ts` (`<= 3` WebGL contexts, `0` on Home, pauses/disposes hidden tabs, Canvas/DOM `xterm.js` `scrollback: 1000`, `webglcontextlost` recovery).
  - `apps/workstation/src/runtime/usePanelLifecycle.ts` (`onDidVisibilityChange` + rAF `onDidDimensionsChange` `w > 0 && h > 0`).
  - `apps/tauri-shell/src-tauri/`: Rust `portable-pty` streamed over **native Tauri IPC `Channel`** (never browser WebSocket; UTF-8 ConPTY `chcp 65001` / POSIX PTY; workspace-jailed; **`drop(pair.slave)` immediately after `spawn_command`**; `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), `launch_external_cad_synced(tool: "kicad"|"freecad", project_path)` (theme sync + `kipy` NNG IPC), optional `vd-hid` (`hid` feature -> `hidapi` `windows-native`).
  - `apps/vscode-extension/src/extension.ts`: binds `.kicad_pcb`, `.kicad_sch`, `.ato`, `.vd.db` editors to live `127.0.0.1:41900` `TX_COMMIT`, `/ws/session` deltas, and diagnostics.

### Subphase 3.2: `CLI-Anything` Converter & Honest PEP-420 Foundation (`packages/vd-cli-anything/`)
- **Role of `CLI-Anything`:** `packages/vd-cli-anything/` implements the `HKUDS/CLI-Anything` 7-phase converter (`ANALYZE -> DESIGN -> IMPLEMENT -> PLAN TESTS -> WRITE TESTS -> VERIFY -> INSTALL`) to turn integrated projects into agent-native CLIs; `CLI-Anything` itself is explicitly excluded from target-project wrapping in `third_party/MANIFEST.lock.json`.
- `packages/vd-cli-anything/pyproject.toml` (`find_namespace_packages(include=["cli_anything.*"])`, **NO `cli_anything/__init__.py`**, real `console_scripts`: `cli-anything-vajra`, `cli-anything-vault`, `cli-anything-kicad`).
- `cli_anything/vd_common/`: `vd_harness_guard.py`, `repl_skin.py` (`click` + `prompt_toolkit` with non-TTY prompt fallback only, `--json`, `--dry-run` SQLite `SAVEPOINT` + temp dir, `--base-rev`, `--preview-png`), `trajectory.py` (`.vd-history/trajectories/<session_id>.jsonl`), `vd_context_packer.py` (`~200–500 tok` bounded packs), `harness_factory.py` (reads convertible target entries in `third_party/MANIFEST.lock.json`, explicitly filtering out `CLI-Anything` itself; zero `sys.meta_path`, zero 211 stub dirs).
- 3 real backend-tested packages (`cli_anything/{vajra,vault,kicad}/`) + `skills/cli-anything-{vajra,vault,kicad}/SKILL.md`.
- Explicit converter & dispatcher in `packages/cli/src/main.rs` (`vd harness list | run <project> [--json] [--dry-run] | skill <project> | convert <project>`, with `materialize` alias and preserving existing `vd harness compile`).

### Subphase 3.3: Stateless MCP `2026-07-28`, `/ws/session` UI Control, 5 `ui://` Apps & 2-Tier Plugins
- **`packages/vd-daemon/src/mcp_protocol_2026.py` (Python SDK v2 Invariants Locked):**
  - Uses official `mcp>=2.3.0` (`from mcp.server import MCPServer`, `from mcp.shared.exceptions import MCPError`, `from mcp.server.apps import Apps`, `from mcp.server.skills import Skills`) — **zero** stdlib JSON-RPC MCP duplicate.
  - All handlers are `async def` with Pydantic alias wire serialization (`camelCase` on wire / `snake_case` in Python), and transport flags/hosts passed strictly to `mcp.run(...)` / `mcp.streamable_http_app(...)` (never constructor kwargs).
  - Stateless `2026-07-28` core: Streamable HTTP `/mcp` + `vd mcp serve --stdio` + `vd mcp print-config`, `server/discover`, `Mcp-Method`/`Mcp-Name` HTTP header policy (`read_only -> edit -> verify -> release_human_gated`), `subscriptions/listen`, 12 `hw_*` + 4 `ui_*` verbs (`structuredContent`, annotations, `defer_loading`, Wasmtime 51 Code Mode `256 MiB / 16 KiB` / `consume_fuel` + `epoch_interruption`), `vd://` resources, 6 prompts.
  - **Deprecated Methods Removed (`SEP-2577`):** Zero MCP Sampling (`sampling/createMessage`), Roots (`roots/list`), or Logging (`logging/setLevel`). Elicitation uses `SEP-2322` (`InputRequiredResult`, form-mode + URL-mode out-of-band `/approve/{req_id}`); local datasheet/Gerber crop inspection uses direct local vision (`PyMuPDF` / local provider API) inside `vd-daemon`.
  - **`SEP-2663` (`io.modelcontextprotocol/tasks`):** Implements strictly `tasks/get`, `tasks/update`, and `tasks/cancel` (cooperative empty ack `{}`; **no `tasks/list`**, **no `tasks/result`**, **never** `notifications/cancelled` for task cancellation). Persists the `mcp_task_handles` row in `broker.py` **before** returning `CreateTaskResult`. Workstation endpoint `POST /approve/{req_id}` (`hmac.compare_digest` + `require_human_principal`) updates the `broker.py` record polled by `tasks/get`.
- **`packages/vd-daemon/src/owasp_sanitizer.py`:** indirect prompt-injection sanitization + immutable JSONL audit log.
- **`packages/mcp-gateway/src/{server,verbs,acp_broker,dual_checkpoint}.ts`:** migrated onto `@modelcontextprotocol/{server,client,core,node}@^2` + `zod@^4.2.0`, narrowed explicitly to **ACP brokering (`acp_broker`, `dual_checkpoint`) + HTTP/stdio edge routing** onto `vd-daemon` `/mcp` (no duplicated v1 `2025-11-25` protocol parser; Python `mcp>=2.3.0` handles dual-era negotiation cleanly).
- **`apps/workstation/src/store/uiControlBridge.ts`:** attached to the single multiplexed **`/ws/session`** socket (`ui_get_state`, `ui_navigate`, `ui_capture_viewport` returning `<= 1280px` PNG, `ui_execute_command`).
- **`apps/mcp-apps-ui/src/{VioletGhostDiffApp,BodeWaveformApp,HotspotInspectorApp,BomTradeoffPickerApp,TradeoffMatrixApp}.tsx`:** built with `@modelcontextprotocol/ext-apps@^2` + `zod@^4.2.0`, served via Python SDK v2 `Apps()` as single-file `text/html;profile=mcp-app` (`renderer: 'always'` in Dockview) with **MCP Apps-compliant sandbox CSP**: `connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self'` + empty `connectDomains: []` / `resourceDomains: []` by default and per-bundle SHA-256 hash/nonce policy allowing the single-file script/style.
- **`packages/vd-daemon/src/plugin_host.py` + `apps/workstation/src/plugins/PluginRegistry.ts` + `plugins/trace-impedance-calc/` + `plugins/bom-cost-auditor/`:** `requested ∩ policy_granted` capability gate, Wasmtime 51 / `SupervisedProcessGroup` / `AppBridge`, hot register & unload in `CommandBus`, Dockview, and MCP `notifications/tools/list_changed`.

### Subphase 3.4: 4-Tier Skill Governance, `SEP-2640` Skills, Config Sync & Strangler-Fig Cutover
- **`packages/narad-core/narad_core/skill_governance.py`:** 4-tier trust (`TIER_0..TIER_3`), `< 500` line `SKILL.md`, `references/`/`scripts/`/`assets/` validation, and **`<= 512` files / `<= 16 MiB` per-skill resource bounds**.
- **`SEP-2640` (`mcp.server.skills.Skills`):** Wired into `mcp_protocol_2026.py` with a deterministic filesystem indexer/hasher enforcing `<= 512` files / `<= 16 MiB` limits over `skill://` (`skills/list`, `skills/get`, `resources/read`). Unsigned MCP digests are treated strictly as integrity checks; **`TIER_0` skill trust binds strictly to repo-pinned SHA-256 hashes** (`AGENT_MANIFEST.toml`), with local `.agents/skills/` fallback in `packages/narad-core/narad_core/skills.py`.
- **4 starter skills:** `.agents/skills/vd-{datasheet-vision-extractor,cli-anything-meta-harness,part-selector-vault,spec-architect}/SKILL.md`.
- **`AGENT_MANIFEST.toml`, `CLAUDE.md`, `AGENTS.md` sync + `scripts/{validate-skills,audit-cli-parity,sync-agent-configs}.py`**, plus `DECISIONS.md` and `feature_list.json` (`H01..H05`) updates recording Phase 3 invariants and the facade-deletion exit gate.
- **Final Cutover Commit:** Rewire all remaining internal callers to `broker.py`, `propagator.py`, and `mcp_protocol_2026.py`, and **delete `packages/vd-daemon/src/db_tx.py`, `packages/vd-daemon/src/sync_propagator.py`, and `packages/vd-daemon/src/mcp_live_server.py`**.

---

## 6. Left to the Builder (Planned in Implementation Plan)

- Exact helper decomposition inside `broker.py`, `propagator.py`, `mcp_protocol_2026.py`, and `harness_factory.py` (`< 700` LOC/module).
- Exact visual layout CSS tokens and `uPlot` series configuration inside the 5 `ui://` React apps (matching `tokens.css` Silicon Darkroom).
- Exact Playwright / Node / pytest fixture payloads for the 5 `ui://` apps, `webglBudget.test.mjs`, and `test-sync-bus.py`.
