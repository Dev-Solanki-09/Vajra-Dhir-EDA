# S0.02 Disposal Log — Vajra-Dhīr EDA

> **Task ID:** `S0.02` (Safe Docs Sanitization, Governance Update & Untracked Cleanup)  
> **Date:** `2026-12-31`  
> **Recovery Tag:** `legacy-d244248` (`d2442485cab111202c2ceaf5653c251204d7659b`) — recover any tracked file via `git show legacy-d244248:<path>`.

## 1. Tracked Files Removed (`16` files)
| Path | Bucket | Rationale |
| :--- | :---: | :--- |
| `ARCHITECTURE_LOCK.md` | `PURGE` | Superseded by `docs/architecture/MASTER_PLAN.md` + ADRs `0001–0004`. |
| `EXECUTION_DRIVER_v0.0.9.md` | `PURGE` | Superseded execution driver referencing removed `ARCHITECTURE_LOCK.md`. |
| `GOVERNANCE.md` | `PURGE` | Consolidated into `AGENTS.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, and ADRs. |
| `vendor/MANIFEST.json` | `PURGE` | Single legacy companion manifest; replaced by `engines/lock.toml` in `S1.01` (`scripts/test-upstream-ledgers.py` deferred to `S0.05` audit). |
| `docs/superpowers/plans/*` (`4` files) | `PURGE` | Superseded Phase 3 / `v0.0.9` plans; history preserved in `legacy-d244248`. |
| `docs/superpowers/specs/*` (`2` files) | `PURGE` | Superseded Phase 3 specs; history preserved in `legacy-d244248`. |
| `docs/packs-repo-template/**` (`6` files) | `PURGE` | Superseded Ring-2 companion pack template; replaced by flat `EngineTransport`. |

## 2. Untracked Local Clutter Removed (`9` entries)
| Path | Rationale |
| :--- | :--- |
| `Overhaul.md` | Older draft superseded by `docs/architecture/MASTER_PLAN.md`. |
| `phase2_consensus_arbiter.md` | Uncommitted gitignored legacy draft. |
| `REMEDIATION_PLAN.md` | Uncommitted gitignored pointer stub. |
| `task.md` | Uncommitted legacy execution ledger stub. |
| `DECISIONS.md` | Uncommitted gitignored decision log superseded by `docs/architecture/adr/` (`scripts/tests/test_offline_deps.py:133` deferred to `S0.05` audit). |
| `docs/superpowers/plans/2026-12-11-phase3-32-handoff.md` | Uncommitted gitignored legacy Phase 3.32 handoff. |
| `projects/rpi5-library-kiosk/software` | Untracked leftover `__pycache__` `.pyc` artifacts (`0` tracked files in `projects/`). |
| `apps/tauri-shell/src-tauri/gen/` | Generated Tauri schema JSON artifacts. |
| `packages/vd-cli-anything/vd_cli_anything.egg-info/` | Generated Python egg-info metadata. |

## 3. Relocated (`1` file)
| From | To | Rationale |
| :--- | :--- | :--- |
| `vajra_dhir_master_plan.md` | `docs/architecture/MASTER_PLAN.md` | Keeps root clean while preserving canonical `2.1-RECONCILED` master plan. |

## 4. Intentionally Retained (Protected for Active Stop Hook & Live Tests)
- `packages/mcp-gateway/` (already `@modelcontextprotocol/*@^2.5.0`, `6/6` live tests passing)
- `packages/nine-gates/` (already `0` `.unwrap()` in `src/`)
- `packages/symbolic-verifier/`, `packages/crossprobe-bus/`, `packages/vd-daemon/src/`
- `scripts/verify.ps1` and all active gate scripts
- `LICENSE`, `Cargo.toml`, `package.json` (kept `AGPL-3.0-only` pending explicit owner **`Q4`** sign-off on ADR-0004)
- `AUDIT_DOSSIER.md` (historical baseline cited by `docs/audit/REALITY_AUDIT.md`; retire after `S2.06`)
