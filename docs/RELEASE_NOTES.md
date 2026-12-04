# Release Notes: Vajra-Dhir EDA v0.0.7

- **Version:** `0.0.7`
- **License:** Apache License 2.0 (`LICENSE`, with permissive `MIT OR Apache-2.0` per-crate declarations; see `NOTICE` and [LICENSE_EXCEPTIONS.md](LICENSE_EXCEPTIONS.md))
- **human_signoff:** `PENDING`
- **release_authorized:** `false`
- **physical_fabrication_status:** `NOT_FABRICATED_0_OF_3`

## What Changed in `v0.0.7`

- **P0 Security, Schema & Vault Hardening (`db_queries.py`, `evidence.py`, `approval_ledger.py`, `artifact_graph.py`, `independent_auditor.py`, `process_sandbox.py`, `agent/vault.py`, `fs_pty_routes.py`):** Enforced fail-closed schema assertions (`VD_INTERNAL_SCHEMA_ERROR`), strict `UNKNOWN != PASS` epistemic gating (`EPISTEMIC_INVARIANT_VIOLATION`), separate-process `?mode=ro` human-lock auditing, hash-chained revision-bound approvals, artifact freshness invalidation, child env secret scrubbing, OS keychain + `scrypt`/AES-GCM BYOK encryption (`keyring_available()`), and default-disabled PTY (`403 PTY_DISABLED_BY_DEFAULT`).
- **Plain-Text Git Truth & Lossless KiCad Bridge (`git_truth.py`, `kicad_sch_compiler.py`, `kicad_bridge.py`, `003_pec_ir.sql`):** Added deterministic `vajra.toml` + `locks.toml` manifest synchronization across all 3 reference boards (`designs/*`) and `fixtures/golden-buck-mcu/`, separated PEC-IR schemas, lossless `.kicad_sch` S-expression compilation, and Channel A locked-import + via diameter fixes.
- **Topological SPICE Compiler, Standards Engine & Errata KB (`spice_compiler.py`, `spice_synth.py`, `placer.rs`, `standards-engine`, `errata_kb.py`, `firmware_cosync.py`):** Replaced template-only fallbacks with connected-graph SPICE compilation, 5-tier model fidelity badges, real `short`/`open` fault injection, Rust SA placement + overlap legalizer, clause-citing IEC 62368-1 / IEC 60664-1 / BIS milled-slot creepage checks, silicon errata KB, and conditional firmware co-sync.
- **Fail-Closed Routing, Pareto DSE & Workstation Honesty (`router_worker.py`, `dse_pareto.py`, `failure_debugger.py`, `sim_to_real.py`, `capabilities.json`, `docs/FUTURE_VISION.md`):** Deleted silent autorouter geometric fallbacks (`ROUTER_UNAVAILABLE` when native router is missing), added single-source `budget.json` token accounting, Pareto DSE, DFMEA/MTBF, and Sim-to-Real helpers, and surfaced explicit `WORKS_NOW` / `PARTIAL` / `EXPERIMENTAL` / `FUTURE` disclosures.
- **Tauri v2 Shell, 5-Repo Lockfile, `vajra-bench` & 3-OS CI (`apps/tauri-shell`, `registry/ecosystem.lock.json`, `packages/vajra-bench`, `.github/workflows/ci-cross-platform-matrix.yml`):** Added Tauri v2 desktop wrapper scaffolding, SHA-256 pinned 5-repo companion `ecosystem.lock.json`, `vajra-bench` Suites A–E (`runner.py`, `scripts/test-full-qualification.py`), `scripts/check-release-sync.mjs`, retired `Vajra-Dhir-EDA.vbs`, and enabled a 3-OS (`ubuntu-24.04`, `macos-latest`, `windows-latest`) GitHub Actions matrix.

## How to Run It

```bash
# Windows (double-click launch.bat or run in terminal)
launch.bat

# macOS / Linux
./launch.sh

# Headless daemon + workstation sanity probe
node scripts/launch.mjs --headless-check
```

## Verification & Known Limits

- Hardware reference blueprints in `designs/` are software-verified only (`0/3` physically fabricated; Gate-8 human signoff required before fab).
- Full Rust compilation and `cargo test --workspace` require Linux/macOS CI or local C++ build tools (`link.exe` on Windows); `cargo metadata --locked --format-version 1` passes offline.

## Locked Artifact Digests (`v0.0.7` LF-Normalized SHA-256)

- `pnpm-lock.yaml`: `d049f18b2719b896fffb5525f65481848bbe28971b210c0111adf0801542520c`
- `uv.lock`: `4c8257400846a384b9d5aee4e823f43720828f2efa6b6566d9a3ffc010629506`
- `Cargo.lock`: `d0dafd5fa3ee6c2e365954cf1e861cbd9ce4b75f70caec2817e3d7566e064693`
- `apps/workstation/dist/index.html`: `500de1bae982584e13bd01f651c53677200d652cf34474b2674430e006063a1a`
