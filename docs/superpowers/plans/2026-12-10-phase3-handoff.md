# Phase 3 Fresh-Session Handoff Plan (`0B → 3.4C`)

> **HISTORICAL / SUPERSEDED:** `0B`–`3.4B` are DONE. Active authority is [ARCHITECTURE_LOCK.md](../../../ARCHITECTURE_LOCK.md) and [2026-12-20-master-plan-v0.0.9.md](2026-12-20-master-plan-v0.0.9.md).

**Date:** 2026-12-10  
**Branch:** `feat/v0.0.9-frontier`  
**Base Commit (Gate 2.5 Verified):** `0a7890c` (`chore(gate-2.5): portable MSVC/KiCad runner, cross-OS kicad discovery, cargo tests & vd-hid`)  
**Execution Mode Chosen:** **Native** (`superpowers:executing-plans` + `superpowers:test-driven-development` + `superpowers:verification-before-completion`, with one fresh whole-branch review at the end)

---

## 1. Authoritative Source Artifacts (Read First in New Session)

1. **Design Spec:** [2026-12-10-phase3-unified-spine-design.md](file:///d:/Vajra-Dhir-EDA/docs/superpowers/specs/2026-12-10-phase3-unified-spine-design.md)
2. **Implementation Plan:** [2026-12-10-phase3-unified-spine-plan.md](file:///d:/Vajra-Dhir-EDA/docs/superpowers/plans/2026-12-10-phase3-unified-spine-plan.md)
3. **SDD Progress Ledger (gitignored local workspace):** `.superpowers/sdd/2026-12-10-phase3-unified-spine-plan/progress.md`
4. **Hard Constraints & Progress:** [INVARIANTS.md](file:///d:/Vajra-Dhir-EDA/INVARIANTS.md), [PROGRESS.md](file:///d:/Vajra-Dhir-EDA/PROGRESS.md)

---

## 2. Verified Environment & Local Dev Shims (Ready on Disk)

- **Portable MSVC + Windows SDK (gitignored):** `.vd-runtime/msvc/setup_x64.bat` (MSVC `14.52.37025`, Windows SDK `10.0.28000.0`). Never invoke `.bat` directly in PowerShell; use [run-gate25.py](file:///d:/Vajra-Dhir-EDA/scripts/run-gate25.py) (`_load_windows_msvc_env`) when linking Rust crates on this host.
- **Portable KiCad 10 (gitignored):** `.vd-runtime/kicad/bin/kicad-cli.exe` (`10.0.8`), config scoped to `.vd-cache/kicad-config`. Never hardcode `.vd-runtime/msvc/` or `.vd-runtime/kicad/` as required runtime paths in application code.
- **Gate 2.5 Baseline Already Passing (`0a7890c`):**
  - `cargo test -p vd-cad-geom --test sugiyama_drc_test` (`2 passed`)
  - `cargo test -p vd-transcoder --test prism_cst_test` (`2 passed`)
  - `cargo test -p vd-nine-gates` (`6 passed`)
  - `cargo test -p vd-hid` (`1 passed`, optional `hid` feature off by default)
  - `VD_REQUIRE_LIVE_KICAD=1 pytest packages/vd-daemon/tests/test_kicad_bridge.py -v` (`11 passed, 0 skipped`)
  - `pytest packages/vd-daemon/tests/test_m_act_18_reactive_kicad.py -v` (`4 passed`)
  - `scripts/verify.ps1` (`VERIFY: PASS`, 8 gates)

---

## 3. Remaining Execution Sequence (`Task 0B → Task 3.4C`)

Execute strictly RED → GREEN → REFACTOR → `git commit -s` → update `.superpowers/sdd/2026-12-10-phase3-unified-spine-plan/progress.md`:

1. **Task `0B` — Coherent Option B + Option A Deps & 3-OS CI:**
   - Pin Python `mcp>=2.3.0,<3`, `click`, `prompt_toolkit`, `defusedxml` (+ explicit `httpx` if imported) in `pyproject.toml` / `uv.lock` / `.vd-runtime/py314`.
   - Upgrade root `package.json`, `packages/mcp-gateway`, and `apps/mcp-apps-ui` **together** onto `@modelcontextprotocol/{server,client,core,node}@^2`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0` (remove `@modelcontextprotocol/sdk` v1 everywhere).
   - Pin `UV_CACHE_DIR=D:\Vajra-Dhir-EDA\.vd-cache\uv-cache` and `.npmrc` `store-dir=D:/Vajra-Dhir-EDA/.vd-cache/pnpm-store`; force `opentelemetry-api` / `@opentelemetry/api` to local/no-op under `enforce_airgap()`; add `py314` `defusedxml` XML entity-bomb test (`scripts/tests/test_offline_deps.py`); add `.github/workflows/phase3-cross-os.yml` (`windows-latest`, `macos-latest`, `ubuntu-latest` w/ KiCad 10 + `cargo test` + `pytest` + TS + Tauri checks); verify `uv sync --offline --locked`, `pnpm install --offline --frozen-lockfile`, `check-spdx-firewall.mjs`, `check-agpl3-compat.mjs`.
2. **Tasks `3.1A → 3.1C` — Broker, Two-Tier Propagator, `/ws/session`, WebGL & Desktop Runtime:**
   - `broker.py` (`hwir.lock` `msvcrt`/`fcntl`, WAL pragmas, `--base-rev` `409`, `locked=1` `423`, locked `mcp_task_handles`/`mcp_elicitation_handles` schema w/ identical unknown/cross-principal "not found" errors, ADR, `.vd-worktrees/`, `verify_artifact_magic`). Temporary strangler-fig seam in `db_tx.py`/`sync_propagator.py`.
   - `propagator.py` + single multiplexed `/ws/session` WS per tab + `useDesignStore.ts` + `SessionContextBus` + `scripts/test-sync-bus.py`.
   - `webglBudget.ts` (`<= 3` contexts, `0` on Home, `webglcontextlost`), `usePanelLifecycle.ts`, Tauri `portable-pty` over native IPC `Channel` (`drop(pair.slave)`, `#[cfg(windows)]` JobObject + `chcp 65001` vs `#[cfg(unix)]`), VS Code live `TX_COMMIT` sync.
3. **Tasks `3.2A → 3.2C` — `CLI-Anything` Converter & 3 Real PEP-420 Packages:**
   - `packages/vd-cli-anything/` (`NO cli_anything/__init__.py`, `click` + `prompt_toolkit` w/ non-TTY prompt fallback only, zero `argparse`, zero `sys.meta_path`), 3 real backend-tested packages (`vajra`, `vault`, `kicad` w/ `console_scripts` + `CLI_ANYTHING_FORCE_INSTALLED=1` E2E), `harness_factory.py` + `vd harness list|run|skill|convert` excluding `CLI-Anything` itself (preserving `vd harness compile`).
4. **Tasks `3.3A → 3.3D` — Stateless MCP `2026-07-28`, `ui://` Apps & 2-Tier Plugins:**
   - `mcp_protocol_2026.py` (`MCPServer`, `MCPError`, `async def`, `by_alias=True`, transport args on `run()`/`streamable_http_app()`, `server/discover`, `Mcp-Method`/`Mcp-Name`, `SEP-2322` elicitation + `/approve/{req_id}`, `SEP-2663` `tasks/get|update|cancel` only w/ persist-before-`CreateTaskResult`, zero deprecated `SEP-2577` Sampling/Roots/Logging/`ping`, local vision instead of Vision Sampling) + `owasp_sanitizer.py`. Temporary seam in `mcp_live_server.py`.
   - Narrow `packages/mcp-gateway` (v2 SDKs) to ACP brokering + HTTP/stdio edge routing.
   - 5 single-file `ui://` apps (`Apps()`, `@modelcontextprotocol/ext-apps@^2`, `zod@^4.2.0`, MCP Apps sandbox CSP `connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self'` + hash/nonce policy, `renderer: 'always'`) + `uiControlBridge.ts` over `/ws/session`.
   - `plugin_host.py` + `PluginRegistry.ts` + `plugins/{trace-impedance-calc,bom-cost-auditor}/` (hot register/unload + `notifications/tools/list_changed`).
5. **Tasks `3.4A → 3.4C` — 4-Tier Governance, `SEP-2640` Skills, Strangler-Fig Deletion & Whole-Branch Review:**
   - `skill_governance.py` (`TIER_0..TIER_3`, repo-pinned `TIER_0` hashes), `mcp.server.skills.Skills` (`<= 512` files / `<= 16 MiB`), 4 `vd-*` skills, `AGENT_MANIFEST.toml`, `CLAUDE.md`, `AGENTS.md`, `validate-skills.py`, `audit-cli-parity.py`, `sync-agent-configs.py`, `DECISIONS.md`, `feature_list.json`.
   - **Mandatory Cutover:** Rewire all callers to `broker.py`, `propagator.py`, `mcp_protocol_2026.py`, **delete `db_tx.py`, `sync_propagator.py`, `mcp_live_server.py`**, run full Master Exit Gate + `verify.ps1`, update `PROGRESS.md` & `.vd-cache/v5_execution_ledger.json` (`3.1..3.4 -> DONE`), run `graphify update .`, and run one fresh whole-branch review (`hostile-diff-reviewer` / `requesting-code-review`).

---

## 4. Copy-Pasteable Fresh Session Kickoff Prompt

```text
Resume Native execution (`superpowers:executing-plans` + `superpowers:test-driven-development`) on `feat/v0.0.9-frontier` starting at **Task 0B** from:
- Spec: `docs/superpowers/specs/2026-12-10-phase3-unified-spine-design.md`
- Plan: `docs/superpowers/plans/2026-12-10-phase3-unified-spine-plan.md`
- Handoff: `docs/superpowers/plans/2026-12-10-phase3-handoff.md`
- SDD Ledger: `.superpowers/sdd/2026-12-10-phase3-unified-spine-plan/progress.md`

Gate 2.5 (`Task 0A`) is already complete and verified (`0a7890c`), with `.vd-runtime/msvc` and `.vd-runtime/kicad` staged on disk (`scripts/run-gate25.py`). Execute `0B -> 3.4C` commit-by-commit with RED->GREEN verification, `enforce_airgap()` offline checks, and `scripts/verify.ps1` after each stage, reporting exact test/gate counts after every stage.
```
