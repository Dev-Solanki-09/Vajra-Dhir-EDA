# AGENTS.md — Vajra-Dhīr EDA Harness Guide

Read [docs/architecture/MASTER_PLAN.md](docs/architecture/MASTER_PLAN.md), [docs/architecture/SYSTEM_OVERVIEW.md](docs/architecture/SYSTEM_OVERVIEW.md), [docs/audit/REALITY_AUDIT.md](docs/audit/REALITY_AUDIT.md), [INVARIANTS.md](INVARIANTS.md), [AGENT_MANIFEST.toml](AGENT_MANIFEST.toml), [CLAUDE.md](CLAUDE.md), [PROGRESS.md](PROGRESS.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and [docs/VERIFICATION.md](docs/VERIFICATION.md) before editing code.

## Scope & Directory Map
- **Detected Scope:** `[MULTI_VIEW_WEB_APP]`, `[LARGE_MULTI_FILE_REFACTOR]`, `[BACKEND_OR_CLI]`
- `apps/`: `workstation/` (React 19 + Dockview + Monaco + WebGPU), `mcp-apps-ui/`, `tauri-shell/`, `vscode-extension/`
- `packages/`: Rust Ring-1 crates (`hw-ir`, `cad-geom`, `mcp-gateway`, `wasm-sandbox`, `pdn-solver`, `vd-daemon`, etc.), Python neuro-symbolic packages (`symbolic-verifier`, `kg-brain`, `cubo-engine`, `ambient-knowledge`), TS packages (`crossprobe-bus`, `webgpu-cad-engine`, `ide-core`)
- `designs/`, `schemas/`, `fixtures/`, `workers/`, `scripts/`: hardware blueprints, schemas, tests, and verification scripts
- `.agents/skills/`: 24 domain skills (`18 ee-*`, `6 vd-*`); use global `hostile-diff-reviewer` agent for fresh-session reviews

## Build, Lint & Test Commands
- **Deterministic Gate (required before claiming done):** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1` (Linux/macOS: `pwsh -NoProfile -File scripts/verify.ps1`)
- **Cross-Platform Target:** Windows (`x64`), Linux (`x86_64`/`arm64`), and macOS (`arm64`/`x86_64`) — see [docs/architecture/MASTER_PLAN.md](docs/architecture/MASTER_PLAN.md) and `.github/workflows/phase3-cross-os.yml`.
- **Truth Gate (releases / milestones):** `python scripts/verify-truth.py` (writes `.vd-cache/truth-stamp.json` only after 7 live suites pass)
- **Structural Rules:** `ast-grep scan` (`.ast-grep/rules/` via `sgconfig.yml`)
- **Security & License:** `node scripts/check-spdx-firewall.mjs`; `python scripts/audit-secrets-and-paths.py`; `python scripts/check-links.py`
- **Frontend Build / Typecheck:** `pnpm --filter @vajradhir/workstation exec tsc --noEmit`; `pnpm --filter @vajradhir/workstation build`
- **Full Harness:** `node scripts/verify-all.mjs`; `cargo metadata --locked --format-version 1`; `python -m pytest packages -q`
- **Review Packet (for fresh session):** `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/pack-review.ps1`

## Core Non-Negotiable Pointers (Details in [INVARIANTS.md](INVARIANTS.md))
- Planar geometry: signed `i64` nanometers (`1 mm = 1_000_000 nm`), angles `i32` millidegrees, entity IDs UUIDv7; never float geometry in SQLite/JSONL.
- Human locks: declare `_tx_actor_ctx`; never mutate `locked = 1` (`KERNEL_LOCK_VIOLATION`).
- Monorepo license: `GPL-3.0-or-later` ([LICENSE](LICENSE)); third-party dependencies checked via `python scripts/check_licenses.py` and `node scripts/check-spdx-firewall.mjs` ([docs/LICENSE_EXCEPTIONS.md](docs/LICENSE_EXCEPTIONS.md)); zero `.pdf` outside `docs/public-examples/`.
- Claims & commits: keep `NOT_FABRICATED_0_OF_3` in [docs/CLAIMS_REGISTER.md](docs/CLAIMS_REGISTER.md) without bench reports; sign commits with `git commit -s`.

## Lazy Tool Routing Table
| Need | Tool / Skill | Usage Rule |
| :--- | :--- | :--- |
| Unfamiliar / current library APIs | `mcpc @context7` | Lazy-call via shell only when training knowledge is stale; filter JSON before printing. |
| External GitHub repo research | `mcpc @deepwiki` | Lazy-call `read_wiki_structure` / `ask_wiki_question`; filter output before printing. |
| Live web CVEs / toolchain regressions | `mcpc @exa` | Use ONLY for live web issues Context7 and DeepWiki cannot answer; filter JSON output. |
| Codebase exploration | `/graphify` / `ast-grep` | Run `graphify query` or `ast-grep` before multi-file grepping; never dump >80 raw lines. |
| Frontend UI / browser check | `agent-browser` / UI skill | Activate only during frontend verification; close browser session when done. |
| Multi-file features & debugging | `obra/superpowers` | Use planning/TDD/debugging workflow; run `scripts/verify.ps1` before closing; reset session at ~65–70% context. |
