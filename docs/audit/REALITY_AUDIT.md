# S0.01 Read-Only Reality Audit — Vajra-Dhīr EDA

> **Task ID:** `S0.01` (Pure Read-Only Forensic Snapshot & Immutable Tag)  
> **Audit Date:** `2026-12-31T11:45+05:30`  
> **Immutable Tag:** `legacy-d244248` → `d2442485cab111202c2ceaf5653c251204d7659b`  
> **Repo Version:** `0.0.8` (`AGPL-3.0-only` — `Q4` relicensing to `GPL-3.0-or-later` awaiting explicit owner sign-off)  
> **Physical Board Status:** `NOT_FABRICATED_0_OF_3`

---

## 1. Git Snapshot & Working Tree State

- **Tag Created / Verified:** `legacy-d244248` (`d2442485cab111202c2ceaf5653c251204d7659b`)
- **Recent Commits (`git log -n 5 --oneline`):**
  - `d244248` `feat(stabilize): Task 3.5B hardware governor, instance registry, canonical 100nm hash, fencing & SEP-2549`
  - `326a0aa` `feat(stabilize): Task 3.5A PartVault lockfile, persistence crash recovery, scaffold purge & Rust-only bridge`
  - `d08e53c` `feat(spine): Phase 3.4C strangler-fig facade deletion, ARCHITECTURE_LOCK & 3-OS v0.0.9 plan sync`
  - `1274ba9` `feat(governance): Subphase 3.4B AGENT_MANIFEST, CLAUDE.md, validators & harness governance sync`
  - `df8cadd` `feat(skills): Subphase 3.4A 4-tier skill governance, SEP-2640 Skills & 4 starter skills`
- **Contributors (`git shortlog -sn --all`):** `266` commits `Vajra-Dhir-EDA`; `1` commit `Dev-Solanki-09` (`da123b3`, deletion-only `Delete docs directory`, 0 lines authored).
- **Tracked File Count:** `1,257` tracked files (`packages/` `676`, `apps/` `152`, `runtime-bundle/` `108`, `scripts/` `108`, `docs/` `31`, `.agents/` `26`, `tests/` `24`, `.github/` `15`, `assets/` `13`, `fixtures/` `10`, `registry/` `9`, `containers/` `7`, `schemas/` `6`, `third_party/` `6`, `templates/` `5`, `workers/` `4`, `plugins/` `4`, `skills/` `3`, `docker/` `3`, `.ast-grep/` `3`, `.vd-plugins/` `2`, `evals/` `2`, `vendor/` `1`, root files `40`).
- **Uncommitted Items NOT Captured by `legacy-d244248` Tag:**
  - `M .gitignore`
  - `?? Overhaul.md`
  - `?? apps/tauri-shell/src-tauri/gen/`
  - `?? packages/vd-cli-anything/vd_cli_anything.egg-info/`
  - `?? vajra_dhir_master_plan.md` *(left untracked per plan)*
  - Ignored local dir: `projects/rpi5-library-kiosk/software` (`projects/` has `0` git-tracked files)
- **Notable Dir Sizes (sampled before canceling heavy-dir scan):** `.archive` `76.43 MB`, `.mypy_cache` `26.80 MB`, `.ruff_cache` `0.11 MB`, `.agents` `0.04 MB`, `.pytest_cache` `0.04 MB`, `.github` `0.02 MB`, `.ai-sync` `0.02 MB`, `.spec-sandbox` `0.02 MB`, `.superpowers` `0.01 MB`. Heavy dirs (`.git`, `node_modules`, `target`, `.venv`, `.pnpm-store`, `.vd-runtime`) skipped to stay responsive.

---

## 2. Host Hardware & Toolchain Probe (`PATH` + `.vd-runtime/`)

- **OS:** `Microsoft Windows 10 IoT Enterprise LTSC (10.0.19044)` · `64-bit`
- **RAM:** `3.96 GB` *(forces `ULTRA_LIGHT` profile `< 350 MB` RAM & `Viewport3D` off)*
- **GPU:** `NVIDIA GeForce 210`

| Tool | `PATH` Status & Verbatim Version | `.vd-runtime/` Status |
| :--- | :--- | :--- |
| `node` | `v24.19.0` (`C:\Program Files\nodejs\node.exe`) *(skews vs `package.json` `>=26.13.1`)* | — |
| `pnpm` | `10.6.0` | — |
| `python` | `Python 3.14.7` | `.vd-runtime\py314`: `Python 3.14.7` |
| `uv` | `uv 0.12.5 (210d1f678 2026-08-14 x86_64-pc-windows-msvc)` | — |
| `rustc` | `rustc 1.100.0 (0ef1bc386 2026-11-09)` | — |
| `cargo` | `cargo 1.100.0 (3acc79c0c 2026-11-05)` | — |
| `java` | `java version "1.8.0_503"` *(Java 8 — verify FreeRouting 2.6.0 JVM req)* | — |
| `kicad-cli` | `ABSENT` | `.vd-runtime\kicad\bin\kicad-cli.exe`: **`10.0.8`** |
| `cl` (MSVC) | `ABSENT` | `.vd-runtime\msvc`: `VC`, `Windows Kits\10`, `setup_x64.bat` |
| `ngspice` | `ABSENT` | Not present in top-level `.vd-runtime` |
| `typst` | `ABSENT` | Not present |
| `renode` | `ABSENT` | Not present |
| `dot` (graphviz) | `ABSENT` | Not present |
| `perl` | `ABSENT` | Not present |
| `docker` | `ABSENT` | Not present |
| `clang` / `gcc` | `ABSENT` | Not present |
| `playwright` | Python: `True` · Node: `false` | — |

### Online Release / CVE Spot-Check (`2026-12-31`)
- **`NousResearch/hermes-agent v1.1.2` (`d8778557d325`):** Confirmed published Dec 27, 2026 (343 merged PRs, MIT).
- **`KiCad 10.0.9`:** Confirmed stable 10.0 bug-fix release (portable `.vd-runtime/` is currently `10.0.8`).
- **`InvenTree`:** Known authorization/metadata CVEs (e.g., `CVE-2026-161174` affecting `<1.5.3`) reinforce pinning `>=1.8.0` and firewalling instances.
- **Unverified in `S0.01` (verify before locking `engines/lock.toml` in `S1.01`):** `FreeRouting 2.6.0`, `build123d>=0.15.0`, `ngspice 47`, `Typst 0.15.1`, `Palace 0.20`, `OpenFOAM v2612`, `openEMS v0.37.0`, `Renode 1.17.1`, `Qucs-S 26.2.0`, `KiKit 1.8.1`, `WireViz 0.4.1`, `pypdfium2 5.16.1`, `PyChOpMarg >=3.4.0`.

---

## 3. Existing Verification Suite Audit (`92` Executable Test Files)

Scanned all `74` `scripts/test-*` files and `18` `tests/` code files (`+6` static fixture files in `tests/fixtures/` = `24` total in `tests/`):

| Signal | Count | Files / Notes |
| :--- | :---: | :--- |
| `node:vm` browser shims | **`0`** | `git grep -l 'node:vm'` returned `0` tracked files across the entire repository. |
| `MOCK` (`unittest.mock` / `MagicMock` / `monkeypatch.setattr`) | **`1`** | `tests/hardware-adversarial/test_poison_boards_ci.py` |
| `SKIP` (`pytest.mark.skip` / `pytest.skip`) | **`1`** | `tests/integration/test_spice_analytical_benchmarks.py` |
| `LIVE_PROC` (`subprocess` / `kicad-cli` / `ngspice` / `daemon.py` / `spawn`) | **`54`** | Mostly `scripts/test-p*`, `test-g*`, `test-x*`, `test-daemon-*`, `tests/integration/test_plugin_sandbox_and_trust.py` |
| `BROWSER` (`playwright` / `chromium` / `puppeteer`) | **`25`** | Live browser/UI verification scripts in `scripts/` |
| `HTTP` (`127.0.0.1` / `urlopen` / `httpx` / `fetch`) | **`45`** | Live loopback daemon/API checks |
| `STATIC_OR_UNIT` (no mock/skip/proc/browser/http flags) | **`34`** | Pure unit/schema/invariant checks |

**Current Deterministic Gate:** `scripts/verify.ps1` exits `0` (`VERIFY: PASS (8 gates)`).

---

## 4. Live Defect Reconciliation Table (`AUDIT_DOSSIER.md` `#1–14` vs `d244248`)

### A. Previously Reported Defects Already CLOSED at `d244248`
| Legacy Ref | Defect | Evidence at `d244248` |
| :--- | :--- | :--- |
| `AUDIT_DOSSIER #1` | All-zero Ed25519 seed key (`3b6a27bc...`) | `0` hits in `bootstrap_routes.py` & `packages/cubo-engine/src/verifier.py`. |
| `AUDIT_DOSSIER #2` | MCP `hw_patch` defaults `_auth_principal` to `"human"` | `mcp_protocol_2026.py:912` & `broker.py:407` default to `"agent"`. |
| `AUDIT_DOSSIER #3` | Missing SQLite rollback on non-`IntegrityError` | `broker.py:177,219` call `con.rollback()` explicitly. |
| `AUDIT_DOSSIER #4` | Gate-8 ignores server `_auth_principal` | `fab_routes.py:179-180` defaults to `"agent"` & calls `authorize_gate8_signoff(...)`. |
| `AUDIT_DOSSIER #5` | `independent_auditor.py` checks `'active'` status | `independent_auditor.py:37` queries `status IN ('pending', 'accepted')`. |
| `AUDIT_DOSSIER #6` | Malformed JSON body silently treated as `{}` | `daemon.py:239` returns HTTP `400` `INVALID_JSON` on decode error. |
| `AUDIT_DOSSIER #8` | `AgentDockPanel` omits `agent_role` (`403`) | `AgentDockPanel.tsx:111` passes `agent_role: 'layout_agent'`. |
| `AUDIT_DOSSIER #9` | `packages/mcp-gateway` returns canned mock responses | `server.ts:105` forwards to `${this.daemonUrl}/mcp` (`6/6` live tests pass). |
| `AUDIT_DOSSIER #10` | Midpoint-only trace clearance DRC | `drc_geometry.py` implements exact integer `segments_intersect` + OBB SAT + Union-Find. |
| `AUDIT_DOSSIER #12` | `9` `.unwrap()` calls in `packages/nine-gates/src/` | `0` `.unwrap(` hits in `packages/nine-gates/src/*.rs`. |
| Extra (`AUDIT_DOSSIER`) | Fake `"kicad-cli pcb drc"` label in `core_routes.py` | `0` hits in `core_routes.py`. |
| Extra (`AUDIT_DOSSIER`) | `46` empty `catch {}` blocks in `apps/workstation/src` | `0` matches for empty `catch {}` in `apps/workstation/src`. |
| Extra (`AUDIT_DOSSIER`) | `LID_HEIGHT_MM` / `0x49` fixture cheats in `autonomous_loop.py` | `0` hits in `autonomous_loop.py`. |

### B. Authoritative Open Live Defects (`D-01..D-09`) — Target for `S2.06` / Cleanup
| Defect ID | Severity | Location | Verified Evidence at `d244248` | Target Stage |
| :--- | :---: | :--- | :--- | :---: |
| **`D-01`** | Medium | `packages/vd-daemon/src/agent_routes.py:506` | `/api/v1/agent/chat` still returns `501 NOT_IMPLEMENTED` (called by `AgentDockPanel.tsx:150`). | `S5.00–S5.02` |
| **`D-02`** | Medium | `packages/hw-ir/schema/0004_unify.sql:4` | Legacy 2-column `schema_migrations` file still exists; `db_queries.py:47-50` drops/recreates table at runtime. | `S2.02` |
| **`D-03`** | High | `apps/workstation/src/components/GerberInspectorPanel.tsx:328` | Only remaining `dangerouslySetInnerHTML` hit across `apps/workstation/src`. | `S4.02` |
| **`D-04`** | Low | `packages/vd-daemon/src/autonomous_loop.py:85` | Uses `hashlib.sha1` for non-crypto failure signature bucketing. | `S5.00` |
| **`D-05`** | High | `packages/vd-daemon/src/bootstrap_routes.py:184,242,252` | Retains `VD_COMPANION_TRUST_ROOTS_FILE` override and `VD_ALLOW_UNSIGNED_DEV` (gated by `VD_TEST_MODE=1`). | `S2.06` |
| **`D-06`** | Low | `apps/workstation/src` (`4` hits), `packages/{crossprobe-bus,sim-worker}/src` (`2` hits) | Remaining `Math.random()` uses (`6` total). | `S2.06` / `S4.02` |
| **`D-07`** | Medium | `packages/vd-daemon/src/**/*.py` | `132` AST-verified `except ...: pass` handlers remain (need explicit logging/typed handling). | `S2.06` |
| **`D-08`** | Low | `packages/cas-store/src/lib.rs:147,150,153`, `packages/worker-sdk/src/lib.rs:195` | `4` `.unwrap()` hits inside `src/` (flagged by path rule; verify `#[cfg(test)]` isolation). | `S2.05` |
| **`D-09`** | Medium | `package.json`, host `PATH`, `tests/` | `package.json` requires `node >= 26.13.1` vs host `v24.19.0`; `java` is `1.8.0_503`; `1` `MOCK` test & `1` `SKIP` test remain; non-ASCII filename `"assets/Vajra-Dh\304\253r-Banner.png"`. | `S0.05` / `S1.01` |

---

## 5. Next Action Gate

- **No source files deleted or modified in `S0.01`.** Only this file (`docs/audit/REALITY_AUDIT.md`) is committed.
- **Pending Owner Decision (`Q4`):** Confirm `GPL-3.0-or-later` vs keep `AGPL-3.0-only` before editing `LICENSE` in **`S0.02`**.
- **Next Task:** **`S0.02`** (Safe Docs Sanitization, Governance Update & Untracked Cleanup — keeping `packages/mcp-gateway/`, `packages/nine-gates/`, `packages/symbolic-verifier/`, and `scripts/verify.ps1` green).
