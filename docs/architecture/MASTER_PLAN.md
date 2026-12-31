# Vajra-Dhīr EDA — Complete Production Master Plan, Repository Sanitization Blueprint & `NARAD` (`hermes-agent v1.1.2`) Architecture

> **Document Version:** `2.1-RECONCILED` (Reconciled against live `HEAD = d244248`, `v0.0.8`, `1,257` tracked files)  
> **Effective Date:** December 31, 2026  
> **Target License:** `GPL-3.0-or-later` *(pending explicit owner sign-off `Q4`; current repo is `AGPL-3.0-only` — see relicensing note below)*  
> **Execution Status:** Reconciled & Ready for Read-Only `S0.01` — Confirm `Q4` before `S0.02` / `LICENSE` change  

---

## Executive Summary & Locked Decisions

This master specification supersedes every legacy plan, draft, audit report, and scattered text file in the repository (`ARCHITECTURE_LOCK.md`, `EXECUTION_DRIVER_v0.0.9.md`, `phase2_consensus_arbiter.md`, `REMEDIATION_PLAN.md`, `task.md`, `Overhaul.md`, and superseded files in `docs/superpowers/` and `.archive/`).

> **Relicensing Check (`Q4` — Owner Sign-Off Required Before Editing `LICENSE`):** Git history (`git shortlog -sn --all`) shows `266` commits by `Vajra-Dhir-EDA` and `1` deletion-only commit by `Dev-Solanki-09` (`da123b3`, 0 lines authored). The owner therefore appears clear to relicense `AGPL-3.0-only` → `GPL-3.0-or-later` (keeping `scripts/check_licenses.py` for third-party dep checks), **subject to explicit owner sign-off (`Q4`)** before `LICENSE`, `Cargo.toml`, or `package.json` are changed.

All decisions are reconciled against the live repository at `d244248`:

| Decision | Locked Canonical Resolution | Rationale |
| :--- | :--- | :--- |
| **Repo Reset Strategy (`Q1`)** | **Tag & Phased In-Place Refactor** (`git tag legacy-d244248` as immutable read-only history; keep `scripts/verify.ps1` + active Stop hook + already-modernized code green across every commit). | Avoids a broken multi-stage big-bang rewrite while still reaching the clean `crates/` + `services/vd-host/` layout with zero ghost files. |
| **Legacy `projects/` Folder (`Q3`)** | **Keep Excluded / Remove Local Scratch.** `projects/` has `0` git-tracked files today (only untracked/ignored local `projects/rpi5-library-kiosk/software`). | Repo contains zero user project dumps. *(Runtime user projects live in `~/.vajra/projects/` or user-chosen workspaces.)* |
| **Outdated & Fake Existing Tests** | **Replace Incrementally Into 5-Tier Real Test Pyramid.** Do **not** blindly delete working live tests (`packages/mcp-gateway` v2 `6/6`, `packages/crossprobe-bus`, `packages/symbolic-verifier`, real `tests/integration/`) until replacements pass. | Eliminates fake `node:vm` shims and skipped stubs without losing active regression coverage or breaking the Stop hook. |
| **Verification Boards (`Q2`)** | **Stage 4 (CI Vertical Slice):** `golden-buck-mcu` (4L, exists in `fixtures/`). **Stage 10 (`v1.0.0` Physical Bring-Up):** Board #1 ESP32-S3 prompt-to-product + Board #2 6–8L ARM/RISC-V SoM carrier. | Deterministic, self-contained fixtures in `tests/frozen-oracle/` instead of user project folders. |
| **License & Governance (`Q4`)** | Target **`GPL-3.0-or-later`** once owner confirms `Q4` (until then stay `AGPL-3.0-only`). Retain lightweight `scripts/check_licenses.py` for third-party deps (`check-spdx-firewall.mjs` stays active until replaced). | Clean compatibility; `MIT`/`BSD`/`ISC`/`Apache-2.0`/`LGPL`/`GPL-3.0`/`EUPL-1.2` combine cleanly; `CalculiX` (`GPL-2.0-only`) & optional `PyMuPDF`/`FYPA` (`AGPL-3.0`) run as external CLI subprocesses. |
| **Agent Core (`NARAD`)** | **Unmodified `NousResearch/hermes-agent v1.1.2`** (MIT, Dec 27, 2026, `d8778557d325`) isolated in `.vajra/engines/narad-venv/` with `HERMES_HOME=~/.vajra/narad/`. | Zero fork maintenance debt; verify tag & SHA live in `S0.01` before pinning `engines/lock.toml`. |
| **Engine Execution Model** | Flat **`EngineTransport`** (`InProcess`, `PythonVenv`, `LocalSubprocess`, `LocalContainer`, `RemoteSSH`) via user- & `NARAD`-editable `engines/registry.toml`. | Chosen strictly on technical grounds (crash safety, non-reentrant C state, ABI isolation, OS availability, RAM burst). |
| **Release Honesty** | Single `VERSION` file synced across Rust, Python, and JS manifests (`0.0.8` currently). `v0.0.9` explicitly carries `NOT_FABRICATED_0_OF_3`; **`v1.0.0`** unlocks only after physical `BENCH_EVT_VERIFIED` bring-up. | Zero marketing inflation or unverified release claims. |

---

## Part 1 — Repository Sanitization, Trash-Purge & Professional Governance Playbook

Before building new features, the repository is sanitized into an enterprise-grade open-source layout with **zero scattered files, zero dead docs, zero fake tests, and automated CI enforcement** so clutter can never return.

### 1.1 Complete 4-Bucket File Disposition Matrix (Reconciled Against `d244248` — All `1,257` Tracked Files)

Every **actually existing** file and directory in `d244248` is assigned to exactly one bucket. Items already removed prior to `d244248` (`New Text Document.txt`, `sync_propagator.py`, `mcp_live_server.py`, `001_v001_init.sql`, `apps/prototype-gui/`, `apps/desktop/`, `designs/`) are **not** listed as purge targets.

| Bucket | Exact Targets in Live Repo (`d244248`) | Action Taken |
| :--- | :--- | :--- |
| **1. `PURGE` (Remove in `S0.02` / Archive-Only)** | **Untracked clutter (handle separately, not in `git tag`):** `Overhaul.md`, local `projects/rpi5-library-kiosk/software`, `apps/tauri-shell/src-tauri/gen/`, `packages/vd-cli-anything/vd_cli_anything.egg-info/`. **Obsolete tracked docs/plans:** `ARCHITECTURE_LOCK.md`, `EXECUTION_DRIVER_v0.0.9.md`, `phase2_consensus_arbiter.md`, `REMEDIATION_PLAN.md`, `task.md`, `DECISIONS.md`, `GOVERNANCE.md`, `AUDIT_DOSSIER.md` *(after extracting defect list into `S2.06`)*, `.archive/` (untracked historical drafts), `docs/superpowers/` *(6 superseded plans/specs)*, `docs/packs-repo-template/`, `docs/FUTURE_VISION.md`. **Dead/superseded code:** `packages/vd-cli-anything/` (29 files; replaced by live `cli/vd_cli/` in `S6.04`), `packages/narad-core/` (16 files; replaced by unmodified `hermes-agent v1.1.2` wrapper in `S5.00`), `packages/vd-daemon/src/{main.rs, daemon.py, bootstrap_routes.py, autonomous_loop.py, kicad/sexpr.py, agent/runtime.py, vd_kernel_bridge.py, x3_routes.py, x4_routes.py}` *(only once replaced in Stages 2–5 — do NOT break `verify.ps1` prematurely)*, `packages/hw-ir/schema/0004_unify.sql` *(superseded by `v1_baseline.sql` in `S2.02`)*, `fixtures/starter-kg/starter_kg.duckdb` *(17-pin stub; replaced by `build_vault.py` in `S3.03`)*, `vendor/MANIFEST.json` *(single file)*, `apps/workstation/src/components/GerberInspectorPanel.tsx` *(has `dangerouslySetInnerHTML`; replaced by `vd-gerber` in `S4.02`)*, `packages/arch-core/src/yamlSync.ts` *(replaced in `S7.01`)*, `requirements-ci.txt` *(superseded by `uv.lock`)*, `launch.{bat,command,sh}` *(superseded by Tauri v2 app)*, duplicate `assets/logo-*.png` variants *(keep canonical SVGs/icons)*. **Legacy firewall / manifest bloat (retire in `S1.02` once replaced):** `AGENT_MANIFEST.toml`, `budget.json`, `capabilities.json`, `feature_list.json`, `INVARIANTS.md` *(folded into `AGENTS.md` + `docs/architecture/`)*, `CLAUDE.md` *(symlink/pointer or consolidated into `AGENTS.md`)*, `.vd-plugins/` *(merge into `plugins/`)*, `evals/failures.jsonl` *(replaced by `narad/evalops/`)*. | Removed strictly in the stage where its replacement exists (safe docs/untracked clutter in `S0.02`; live-gated code/scripts only as replacements turn green). Logged in `docs/audit/DISPOSAL_LOG.md`. |
| **2. `TAG_ONLY` (History via `git show legacy-d244248:<path>`)** | Historical docs/plans removed in `S0.02`, old `scripts/test-*` (`74` files; audited individually in `S0.01` to separate real tests from `node:vm`/mock tests before retiring in `S0.05`/`S4.04`), `.review-packet.md`, `.mcp.json` *(replaced by `mcp_server.py` config)*, `packages/kicanvas-core/` (84 TS files) & `packages/tracespace-vendor/` (58 TS files) *(replaced by `vd-gerber` / `ecad-viewer` in Stages 2 & 6)*. | Accessible read-only via `git tag legacy-d244248`; never copied blindly. |
| **3. `PORT_CLEAN` (Keep Green → Refactor into `crates/` / `apps/` / `vault-seed/`)** | **Existing Rust crates (33 workspace members in `Cargo.toml`):** `hw-ir`, `hw-merge`, `cad-geom`, `cad-transcoder` *(incl. `rs274x.rs`, `eagle_xml.rs`)*, `placement-router` *(`placer.rs`)*, `constraint-mgr`, `bom-analytics`, `pdn-solver`, `standards-engine` *(Py)*, `panelizer`, `wire-harness`, `pcb-diff`, `nine-gates` *(already `0` `.unwrap()` in `src/`!)*, `hw-dlp`, `wasm-sandbox`, **`autorouter`, `cam-pnp`, `cas-store`, `cli`, `compliance-hbom`, `component-kg`, `control-loop`, `eco-engine`, `emc-workbench`, `footprint-synth`, `open-cubo`, `schematic-beautifier`, `silicon-pack`, `sim-compat`, `solver-recovery`, `vd-hid`, `worker-sdk`**. **Already-modernized keep-alive packages (DO NOT PURGE in `S0.02`):** **`packages/mcp-gateway/`** *(already `@modelcontextprotocol/*@^2.5.0` + `zod@^4.2.0`, `6/6` live tests passing!)*, `packages/crossprobe-bus/`, `packages/symbolic-verifier/` *(Rust+Py, passes `verify.ps1`)*, `packages/command-bus/`, `packages/collab/`, `packages/ide-core/`, `packages/sim-worker/`, `packages/ui-apps/`, `packages/webgpu-cad-engine/`, `packages/arch-core/` *(minus `yamlSync.ts`)*, `packages/vd-board-packs/` *(9 Py files)*. **Apps (4):** `apps/workstation/` (`128` files — evolve into `apps/desktop` UI), `apps/tauri-shell/` (`6` files — evolve into `apps/desktop/src-tauri`), `apps/mcp-apps-ui/` (`14` files), `apps/vscode-extension/` (`4` files). **Assets, Fixtures & Seeds:** `assets/` *(incl. `icons/`, fix non-ASCII `"assets/Vajra-Dh\304\253r-Banner.png"` filename)*, `registry/fabs/*` (`eurocircuits`, `jlcpcb`, `lion_circuits`, `oshpark`, `pcbway`, `pcb_power_market` — note `eurocircuits` vs `Hand-Solder` preset!), `fixtures/{golden-buck-mcu, golden-mixed-mcu}/`, `templates/host-mechanics/` (`5` `.kicad_pcb` templates), `third_party/{fonts/, MANIFEST.lock.json}`, `schemas/` (`6` files), `plugins/` (`bom-cost-auditor`, `trace-impedance-calc`), `containers/` (`pack-2a/2b/2c`), `docker/`, `runtime-bundle/` (`108` files — migrate useful seeds to `vault-seed/`), `tests/{fixtures, golden, hardware-adversarial, integration}/` (`24` files — audit & port real tests into 5-tier suite), `skills/` & `.agents/skills/` (`24` skills — audit into `narad/skills/`). | Kept green in place until each stage migrates them cleanly with `clippy -D warnings` and zero test regressions. |
| **4. `PORT_LOGIC_ONLY` (Rewrite Wrapper Cleanly inside `services/vd-host/`)** | **Daemon & domain logic (live in `packages/` today):** `packages/vd-daemon/src/{cam_parity, clash_3d, eco_diff, hardware_governor, canonical_hash, job_fencing, egress_guard, auth_middleware, instance_registry, persistence, spice_compiler, kicad_sch_compiler, broker, propagator, artifact_graph, mcp_protocol_2026, owasp_sanitizer, firmware_cosync, dse_pareto, failure_debugger, sim_to_real, vdz_bundle}.py` + `packages/compilers/firmware-sync/src/sync_pins.py` + `packages/symbolic-verifier/src/{req_feasibility, wcca_engine, power_safety, emc_analog_audit, footgun_engine}.py` + `packages/dfm-dfa-safety/src/{reliability_dru, avl_cpl}.py` + `packages/kg-brain/src/errata_kb.py` + `packages/cubo-engine/` + `packages/ambient-knowledge/` + `packages/part-vault/` + `packages/vajra-bench/` + `workers/pack-2{a,b}-*/*.py` (`4` files). **Keep-alive scripts:** `scripts/{verify.ps1, verify-deep.ps1, verify-truth.py, audit-claims-honesty.py, audit-secrets-and-paths.py, check-links.py, check-spdx-firewall.mjs, check-agpl3-compat.mjs, check-release-sync.mjs, check-actions-lock.mjs, run-gate25.py, bootstrap-monolith.py, validate-skills.py}` *(kept operational and replaced incrementally by `verify_task.py` / `check_repo_hygiene.py` / `check_licenses.py`)*. | Port math & domain logic cleanly into `services/vd-host/` with strict schemas, zero `except: pass`, and real TDD tests. |

> **Target Disposition Note:** `vajra_dhir_master_plan.md` stays **untracked** during `S0.01`; in `S0.02`, move it into `docs/architecture/MASTER_PLAN.md` so the root allowlist stays clean.

### 1.2 Strict Root-Directory Allowlist (`<= 25` Files — Exact Count Verified)

No stray `.txt`, `.md`, `.log`, `.db`, or backup files are permitted at the repository root. Only these exact root entries are allowed (enforced automatically by `scripts/check_repo_hygiene.py`):

| Category | Allowed Root Files (25 total) |
| :--- | :--- |
| **Governance & OSS Standards (10)** | `README.md`, `LICENSE`, `THIRD_PARTY_NOTICES.txt` *(replaces `NOTICE`)*, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `TRADEMARK.md`, `AGENTS.md`, `VERSION` |
| **Toolchains & Manifests (10)** | `mise.toml`, `rust-toolchain.toml`, `Cargo.toml`, `Cargo.lock`, `pyproject.toml`, `uv.lock`, `package.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, `sgconfig.yml` |
| **Git & Environment Hygiene (5)** | `.gitattributes`, `.gitignore`, `.dockerignore`, `.editorconfig`, `.env.example` *(plus `.npmrc` = 26 if kept for local cache config, or fold into `mise.toml`/env)* |
| **Allowed Top-Level Directories (Target State)** | `.github/`, `.ast-grep/`, `.cargo/`, `.vajra-dev/`, `apps/`, `assets/`, `cli/`, `containers/`, `crates/`, `docker/`, `docs/`, `engines/`, `narad/`, `parity/`, `plugins/`, `registry/`, `schemas/`, `scripts/`, `services/`, `templates/`, `tests/`, `third_party/`, `vault-seed/` *(runtime-only, gitignored: `.vd-runtime/`, `.vajra/`, `target/`, `node_modules/`)* |

### 1.3 Professional Open-Source Governance & Engineering Standards

Most OSS governance files **already exist** at `d244248` — **audit & update in place** instead of recreating from scratch:
* **Already Present (Update, Don't Overwrite):** `README.md`, `LICENSE`, `NOTICE`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `TRADEMARK.md`, `AGENTS.md`, `VERSION`, `.github/CODEOWNERS`, `.github/dependabot.yml`, `.github/FUNDING.yml`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/{bug_report.yml, config.yml, feature_request.yml, open_cubo_proposal.yml, rfc_architecture.yml}`, `.github/workflows/` (`5` workflows), and `docs/guides/01..06-*.md`.
* **Add in `S0.02`:** `docs/architecture/SYSTEM_OVERVIEW.md` + ADRs (`0001-rust-single-authority.md`, `0002-hermes-narad-wrapper.md`, `0003-flat-engine-transport.md`, `0004-gpl3-unified-licensing.md`), `docs/audit/{REALITY_AUDIT.md, DISPOSAL_LOG.md}`, and `.github/ISSUE_TEMPLATE/hardware_regression.yml`.
* **Documentation Architecture (`docs/` — Diátaxis + ADRs):** Keep `CLAIMS_REGISTER.md`, `THREAT_MODEL.md`, `KEYMAP.md`, `FAQ.md`, `TROUBLESHOOTING.md`, `VERIFICATION.md`, `ACKNOWLEDGMENTS.md`, `RELEASE_NOTES.md`, `PACKS_AND_STORAGE.md`, `LICENSE_EXCEPTIONS.md`, `SAFETY_CODE_WALKTHROUGH.md` (consolidate duplicates cleanly).
* **Commit & Versioning Hygiene:** Conventional Commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `ci:`, `chore:`, `build:`) + DCO Sign-off (`git commit -s`) + Keep a Changelog + SPDX header on all authored source files.
* **Automated Repo-Hygiene Gate (`scripts/check_repo_hygiene.py`):**
  * Fails CI if any unapproved root file exists (against Part 1.2's exact list).
  * Fails CI if any tracked file matches `*.tmp`, `*.bak`, `*.db`, `*.duckdb`, `*New Text Document*`, `*_OLD*`, `*_COPY*`, `.history/**`, or `projects/**`.
  * Fails CI if any Markdown file has broken local links or if `VERSION` diverges from `Cargo.toml`, `pyproject.toml`, or app `package.json`.
  * Enforces the acyclic import DAG across Rust crates, Python packages, and TypeScript workspaces.

---

## Part 2 — Requirements Traceability Matrix (`R-01` – `R-22`)

Every task in the 11-stage plan traces directly to one or more verifiable requirements below:

| Req ID | Requirement Name | Measurable Acceptance Criterion | Verified By Tasks |
| :--- | :--- | :--- | :--- |
| **`R-01`** | **Sanitized Repo & Common FS** | Zero legacy trash, zero `projects/` in repo, `~/.vajra/` + runtime `projects/<name>/` rebuildable from Git, lossless `.vdz` bundles. | `S0.02`, `S2.02`, `S3.01`, `S3.02` |
| **`R-02`** | **Single-Authority Rust Core & Schemas** | Pure Rust (`i64` nm, `i32` mdeg, 0 `.unwrap()` in `src/`), 100 nm Canonical Hash, PyO3 `vd_core` (1-hop, 0 JSON CLI bounce), JSON Schema validation. | `S1.02`, `S2.01`, `S2.04`, `S2.05`, `S2.06` |
| **`R-03`** | **Cross-OS Deterministic Bootstrap** | Single `engines/lock.toml` + `scripts/bootstrap.py` running identically on Win11, Ubuntu 24.04+, and macOS; offline USB bundle support; `mise.toml` pinned. | `S1.01`, `S1.03` |
| **`R-04`** | **Verified Component Part Vault** | `~/.vajra/vault/parts.duckdb` (`read_only=True`) with `>= 2,000` parts, `>= 25,000` verified pins from KiCad 10.0.9 + offline `jlcparts`/`CDFER` + MLCC DC-bias curves. | `S3.03` |
| **`R-05`** | **Git-for-Electronics (`hgit`)** | `.gitattributes`, Git LFS, `.history/` banned, UUID 3-way merge, 4-domain visual PR diff, Hardware SemVer, `.githooks/pre-commit`, immutable release tags. | `S2.05`, `S3.01` |
| **`R-06`** | **100% Real Vertical EDA Slice** | End-to-end 4L `golden-buck-mcu` flow (Place → Sch → ERC → `ngspice 47` → `FreeRouting 2.6.0` → Rust Gerber X2 → `IPC-D-356A` → `Typst` PDF) with 0 mocks/skips. | `S4.03`, `S4.04` |
| **`R-07`** | **NARAD (`hermes-agent v1.1.2`) + MCP `2026-07-28` + Vision** | Unmodified `hermes-agent v1.1.2` in `narad-venv/`, `HERMES_HOME=~/.vajra/narad/`, stateless MCP `2026-07-28`, 12-channel WebP Vision tiles with `#44299`/`#47742`/`#66829`/`#177635` fixes. | `S5.00`, `S5.01`, `S5.02` |
| **`R-08`** | **Autonomous Blackboard & Prompt-to-Product** | Hub-and-spoke Blackboard (Chief Architect + 7 specialists), `ConflictTicket` FSM, `M0–M3` authority modes, Presence Cursor, `E01–E14` EvalOps passing on real solvers. | `S5.00`, `S5.03`, `S5.04` |
| **`R-09`** | **Unified Tauri v2 Hybrid Studio & Parity** | Native Tauri v2 + React 19 + Dockview (22 Editors, 8 Personas, 14 Menus, 6 Pies, Popouts, `Viewport3D`, `1,272` controls tracked in `parity/inventory.csv`, `>= 95%` live CLI parity). | `S0.03`, `S4.01`, `S4.02`, `S6.01–S6.04` |
| **`R-10`** | **Performance, Low-RAM & Clean-VM Stability** | `ULTRA_LIGHT` `< 3 s` boot / `< 350 MB` RAM; Constraint Manager `< 16 ms`; `emit_to` 30 FPS cap; HUD ghosts 60 FPS; 5k-pad stress & clean-VM install/upgrade/rollback green. | `S4.01`, `S4.02`, `S9.03` |
| **`R-11`** | **Security, Privacy & All Live Audit Fixes** | All numbered defects `D-01..D-N` from `S0.01` `REALITY_AUDIT.md` (incl. remaining `AUDIT_DOSSIER.md` `#1–14`) closed & regression-tested; OS Keychain; Ed25519 real keys; `NDA Airgapped` + `hermes egress`; `KERNEL_LOCK_VIOLATION`; pre-call spend cap. | `S0.04`, `S2.02`, `S2.03`, `S2.06`, `S5.01` |
| **`R-12`** | **Full Multi-Physics, EE Rules & MCAD** | 120+ Pint/SymPy/Z3 EE rules (`18/18` poisoned boards caught, `0` FP), `ngspice`/`Xyce`/`VACASK`/`Qucs-S`, `Padne`/`faer`/`Palace 0.20`/`openEMS v0.37`/`PyChOpMarg`, `build123d>=0.15`/`IDX`/`Elmer`/`CalculiX`/`OpenFOAM v2612`. | `S2.03`, `S7.01`, `S7.02`, `S8.01–S8.03` |
| **`R-13`** | **Hybrid High-Speed Routing & Gerber Engine** | Rust `gerber_viewer 0.8` (`lyon`, no `egui`), Rust `.ses → IPC` importer, `FreeRouting 2.6.0`, proposer-only `KRT` with Rust scorer, `±2.0 ps` skew (`pad_to_die` + `10.94 ps` via), `≤0.30 mm` backdrill, `10°` weave, 2D roughness Z₀. | `S2.04`, `S4.03`, `S7.03`, `S7.04` |
| **`R-14`** | **Firmware Pyramid, RTL Co-Sim & HIL** | `Renode 1.17.1` ↔ `Verilator`/`Yosys`/`SymbiYosys` (`8/8` scenarios), Z3 `pinmux` multi-target codegen, pogo-pin Test-Jig PCB generator, `probe-rs`/RTT, `PyVISA`/`libsigrok`/`OpenOCD` BSDL. | `S5.04`, `S8.04`, `S8.05` |
| **`R-15`** | **6 Fabs, NPI, PLM & Global/India Compliance** | 6 Fab presets (`JLCPCB`, `PCBWay`, `PCB Power India`, `LionCircuits`, `OSH Park`, `Hand-Solder`), `KiKit 1.8.1`, `InvenTree >= 1.8.0`, Build Matrix `A–D`, ECO/SPC/$C_{pk}$, BIS CRS / WPC ETA 6 GHz / TEC MTCTE / CPCB EPR / FCC / CE / UL. | `S1.02`, `S9.01`, `S9.02` |
| **`R-16`** | **Verified Reusable Block & Template Ecosystem** | `15` starter L1 blocks (`S3.03`) scaling to `100+` verified blocks + `20+` SBC/SoM templates (`S9.02`), all passing automated ERC/DRC. | `S3.02`, `S3.03`, `S9.02` |
| **`R-17`** | **Ergonomic 60 FPS Live Engineering HUD** | Real-time HUD ghosts (`Ω/mm/ps`, split-plane halo, decoupling tether, altitude creepage ring, thermal preview, Pin-1 guide) + 1-drag = 1-undo batching. | `S6.02` |
| **`R-18`** | **Closed-Loop Sim-to-Real Calibration** | Ingest physical scope, IR thermal, VNA `.sNp`, TDR coupon, and SPC logs into `calibration.json` per fab/laminate; promote verified blocks to `L2_BENCH_PROVEN`. | `S10.01` |
| **`R-19`** | **Zero-Fake 5-Tier Real Test Pyramid & CI** | Clean-slate 5-tier tests (`unit`, `integration`, `real_solvers`, `e2e_playwright`, `frozen_oracle`), `audit_no_fakes.py = 0`, 3-OS GitHub Actions (`0` skipped in `ci-real`). | `S0.01`, `S0.04`, `S0.05`, `S1.03`, `S4.04`, `S9.03` |
| **`R-20`** | **Elastic Compute Bursting** | Seamless 6-backend Hermes compute (`local`, `docker`, `ssh`, `singularity`, `daytona`, `modal`) with 1-click SSH/Tailscale burst for heavy FEM/CFD/EM jobs. | `S5.03` |
| **`R-21`** | **Supply-Chain Integrity & Native Packaging** | SHA-256 pinned engine lockfile, CycloneDX SBOM, SLSA provenance, signed `.msi` / `.deb` / `.rpm` / `.AppImage` / `.dmg`, minimal clean license hygiene (`GPL-3.0-or-later`). | `S1.01`, `S9.03` |
| **`R-22`** | **Evidence-Gated Releases & Honesty** | 4-State Evidence Ladder (`S0_DRAFT` → `S1_SIM_VERIFIED` → `S2_CAM_VERIFIED` → `S3_BENCH_EVT_VERIFIED`); `v0.0.9` labeled `NOT_FABRICATED_0_OF_3`; `v1.0.0` physical-gated. | `S0.01`, `S9.04`, `S10.01`, `S10.02` |

---

## Part 3 — Complete Real-World Hardware Lifecycle Coverage (`EDA.txt` Doctrine)

Every real-world hardware, firmware, NPI, and regulatory engineering domain is explicitly mapped to automated software artifacts — alongside an honest boundary for what requires a physical lab:

| Hardware Lifecycle Domain | Automated Software Artifact / Rule in Vajra-Dhīr | Stage | Physical-Only Ceiling (Honest) |
| :--- | :--- | :---: | :--- |
| **PRD, IPC Class 1/2/3, regulatory targets** | `board.toml` (`[requirements]`), PRD Pareto 3-option trade study | `S1.02`, `S5.04` | Commercial certification house sign-off |
| **Block diagram, Interface Matrix, Pin-mux** | `SystemAssembly` IR + `icd/pin_contracts.json` + Z3 `pinmux_z3` | `S6.03`, `S8.05` | — |
| **Power tree, sequencing (`RSMRST#→PLT_RST#`)** | `icd/power_seq.toml` verified formally via Z3 state machine | `S7.02` | Millisecond brownout silicon latch-up corners |
| **MLCC DC-bias, NRND/EOL, derating, 2nd-source** | `parts.duckdb` + DC-bias curves + alternates + `InvenTree >= 1.8.0` | `S3.03`, `S9.02` | Silent supplier die-shrink / resin PCNs |
| **Beyond-ERC (pull-ups, TX/RX, MOS gate PD, ESD)** | 120+ Pint/SymPy/Z3 rules + series-passive V propagation | `S7.02` | Undocumented Rev-A silicon errata |
| **Symbol-to-FP & IPC-7351C/7352/7093/7525** | Real `parts.duckdb` pin parity + IPC wizard + segmented QFN stencil | `S3.03`, `S6.02`, `S7.02` | Reflow solder voiding / head-in-pillow |
| **Dev Board vs Form-Factor HDI/SLP/mSAP** | Process tier profiles (`FR-4` / `HDI` / `SLP mSAP`) + debug-jumper mode | `S7.04`, `S9.01` | \$3k–\$15k+ 12L HDI spin & mSAP fab limits |
| **Analog/RF SPICE + WCCA + Monte Carlo** | `ngspice 47` 5-bench + `EEcircuit` WASM + `Xyce 7.10` + `VACASK` + `snp2le` + 5-tier model fidelity badge | `S4.03`, `S8.01` | Vendor-encrypted PSpice / IBIS-AMI models |
| **RTL/FPGA Timing, CDC, Formal, Co-Sim** | `OSS-CAD-Suite` (`Verilator`, `Yosys`, `SymbiYosys`, `Icarus`) ↔ `Renode 1.17.1` | `S8.04` | Metastability on unmodeled async external pins |
| **SI (Impedance, Skew, Stubs, Weave, Eye/COM)** | 2D roughness+etch Z₀ + `±2.0 ps` (`pad_to_die`+`10.94 ps` via) + `≤0.30 mm` backdrill + `10°` weave + `Palace 0.20` + `openEMS v0.37` + `PyChOpMarg >= 3.4` | `S7.04`, `S8.02` | Connector mating wear & cheap-FR4 lot variance |
| **PI (DC IR, current density, AC `\|Z_PDN(f)\|`)** | `Padne` DC + Rust `faer` 2.5D AC + MLCC DC-bias + `FastHenry2`/`FasterCap` + opt `FYPA` | `S8.02` | Real unmodeled firmware worst-case burst profile |
| **Thermal, CFD, Vibration, Drop** | `45/55 °C` Arrhenius + `Elmer FEM` + `CalculiX` Steinberg (`fn ≥ 290 Hz`) + remote `OpenFOAM v2612` | `S7.02`, `S8.03` | TIM contact resistance, blocked vents, screw flex |
| **Pre-EMC / ESD (IEC 61000-4-2)** | 0% split-plane crossing, ≤1.5 mm stitch via, RF fence ≤λ/20, ESD clamp path audit | `S7.02` | 1 m external USB/power cable dipole EMI (chamber!) |
| **Creepage, Clearance, Altitude, CAF, Safety** | `IEC 60664-1`/`62368-1`/`60601-1` (CTI I–IIIb, PD 1–4, `×1.48` @ 5 km, 3D milled slot, CAF) | `S2.03`, `S6.02` | Accredited Hi-Pot / earth-leakage single-fault lab |
| **DRC/LVS/DFM/DFA/DFT/MCAD + 0° CPL** | `vd-cad-geom`, `IPC-D-356A`, `2581check`, `fab_rotation_offsets.toml`, `RSS >= 0.292 mm`, `IDX` | `S2.03`, `S8.03`, `S9.01` | Bare-board AOI/E-test/TDR/microsection & SPI/AOI/AXI |
| **Firmware Pyramid (Static→Host→SIL→RTT→HIL→EOL)** | `-Werror`/`clang-tidy`/`MISRA` + `Unity`/`CMock`/`GTest` + `Renode` fault inject + `probe-rs`/RTT/SWO + `PyVISA`/`libsigrok`/`OpenOCD` BSDL + **Test-Jig PCB generator** | `S8.04`, `S8.05` | Live hardware timing races & pogo-pin wear |
| **EVT/DVT/PVT/MP, Build Matrix A–D, ECO, FA, SPC** | `eco_build_matrix` table, formal ECO ledger, SPC/$C_{pk}$ dashboard, FA/X-ray `(x,y)` pin map, `Typst` 7-step bring-up & cold-R table | `S9.01`, `S9.02`, `S10.01` | Physical pilot line yield (`>=98%` FPY, `<50 PPM`) |
| **India & Global Regulatory Compliance** | Pre-cert packs: **BIS CRS**, **WPC ETA incl. 6 GHz `G.S.R. 47(E)`**, **TEC MTCTE**, **CPCB EPR**, **FCC/CE/UL** | `S9.02` | Accredited lab testing & filing |
| **Closed-Loop `Sim-to-Real` Calibration** | `calibration.json` (`\|predicted − measured\|` per fab/laminate) + `L2_BENCH_PROVEN` promotion | `S10.01`, `S10.02` | Requires real fabricated boards |

---

## Part 4 — Clean-Slate 5-Tier Real Testing Architecture (Zero Fake Carryover)

Because legacy tests are outdated and built on fake browser shims (`node:vm`) and mocked solvers, **zero legacy tests are kept**. All verification is rebuilt from scratch into five strict tiers:

| Tier | Directory | Execution Speed | Strictly Forbidden | What It Proves |
| :--- | :--- | :---: | :--- | :--- |
| **Tier 0: Static & Hygiene** | `scripts/` + CI | `< 45 s` | Any root clutter, broken links, DAG cycles, `except: pass`, `.unwrap()` in `src/`, `TODO`/`FIXME`, hardcoded OS paths, zero-seed keys | Codebase cleanliness, licensing, typing, and anti-fake invariants. |
| **Tier 1: Pure Unit & Property** | `tests/unit/` + `cargo test --lib` | `< 2 min` (3 OSes) | Network, subprocesses, flaky sleeps, `Math.random()` | Exact `i64` nm math, 100 nm Canonical Hash (`proptest`/`hypothesis`), creepage/clearance math, S-expr CST round-trip, `ErrorCode` & JSON schemas. |
| **Tier 2: Integration & Security** | `tests/integration/` | `< 4 min` | Fake in-memory DBs, mocked auth middleware | Real SQLite WAL crash recovery (`kill -9`), real PyO3 `vd_core`, real MCP `2026-07-28` HTTP/SSE, `hgit` 3-way merge, **all numbered `S0.01` / `AUDIT_DOSSIER.md` defect regressions**. |
| **Tier 3: Real External Solvers** | `tests/real_solvers/` | `< 12 min` core / `< 45 min` heavy | **ANY** `unittest.mock`, monkeypatching of solver outputs, or `@pytest.mark.skip` in `ci-real` | Real `kicad-cli 10.0.9`, `ngspice 47`, `FreeRouting 2.6.0`, `Typst 0.15.1`, `build123d>=0.15`, `Palace 0.20`, `openEMS v0.37`, `Renode 1.17.1`, `Verilator`, `KiKit 1.8.1`, `NARAD` (`hermes-agent v1.1.2`). |
| **Tier 4: Real Browser E2E** | `tests/e2e_playwright/` | `< 6 min` | `node:vm`, jsdom substitutes, `.innerHTML` | Real Playwright Chromium against live backend: 8 Personas, popouts, Gerber X2 canvas, `uPlot`, `Viewport3D`, 1-drag=1-`Ctrl+Z`, 21-state darkroom visual matrix. |
| **Tier 5: Frozen Oracle & EvalOps** | `tests/frozen-oracle/` + `narad/evalops/` | SHA-256 locked | Any unapproved modification of oracle fixtures | `18/18` poisoned boards caught & remediated, `0` false positives on 5 golden boards, `14/14` real-solver + vision EvalOps (`E01–E14`). |

---

## Part 5 — Anti-Hallucination AI-Agent Operating Harness

### 5.1 Canonical `AGENTS.md` (`<= 120` lines at Repo Root)

```markdown
# Vajra-Dhīr EDA — Agent Operating Rules (MANDATORY)
- Read `.vajra-dev/LEDGER.json` first. Execute EXACTLY ONE `PENDING` task whose deps are all `DONE`.
- License: GPL-3.0-or-later. NO Architecture Lock. NO Ring 1/Ring 2. NO firewall scripts.
- Repo Hygiene: NEVER create stray files at root, NEVER recreate `projects/` inside the repo, NEVER copy fake legacy tests.
- Agent: `NARAD` = unmodified `NousResearch/hermes-agent v1.1.2` in `.vajra/engines/narad-venv/`.
- Common FS: `~/.vajra/` (or `.vd-portable/`) and runtime user workspaces. `.vajra/` is gitignored & rebuildable.
- NEVER edit `tests/frozen-oracle/` or files outside `task.allowed_paths`.
- NEVER write `except: pass`, `TODO`/`FIXME`/`NotImplementedError`, `.unwrap()` in non-test Rust `src/`,
  `dangerouslySetInnerHTML`/`.innerHTML`, `node:vm` browser fakes, `@pytest.mark.skip` in `ci-real`,
  `shell=True`, `eval(`, `Math.random()`, hardcoded `C:\`/`D:\`/`/home/`/`/Users/`, or zero-seed keys.
- Always probe real tool flags (`--help` / `inspect.signature` / file read) before calling.
- TDD: write failing test(s) -> save `.vajra-dev/evidence/<ID>.red.log` -> implement -> run `green_cmd` ->
  run `python scripts/verify_task.py --task <ID>` -> `git commit -s` (Conventional Commit) -> STOP (never `git push`).
- Hard-Stop (write `.vajra-dev/BLOCKER_<ID>.md`, mark `BLOCKED`): 3 failed attempts, missing host tool,
  >2 files outside `allowed_paths`, weakened invariant/oracle, or irreversible side effect.
```

### 5.2 Automated External Gatekeeper (`scripts/verify_task.py --task <ID>`)

Stdlib-only Python gatekeeper that flips `.vajra-dev/LEDGER.json` to `DONE` **only** when all 7 checks pass:
1. **Scope Check:** `git diff --name-only HEAD` ⊆ `task.allowed_paths` ∪ `.vajra-dev/`.
2. **Oracle Integrity:** `tests/frozen-oracle/SHA256SUMS` matches 100%.
3. **Repo Hygiene Check:** Runs `scripts/check_repo_hygiene.py` (root allowlist, zero trash/backups, version sync, acyclic DAG).
4. **Zero-Fake Diff Scan:** Scans `git diff -U0` added lines via `scripts/audit_no_fakes.py` for forbidden patterns.
5. **Genuine TDD Proof:** `.vajra-dev/evidence/<ID>.red.log` exists and demonstrates a real assertion/behavior failure (not a syntax/import typo).
6. **Live Green Execution:** Executes `task.green_cmd` live and records `.vajra-dev/evidence/<ID>.green.log` with exit code `0`.
7. **Clean Working Tree:** `git status --short` confirms no leaked DBs, caches, `.env`, or untracked junk.

---

## Part 6 — Exact Repository Tree, Acyclic DAG & Data/IPC Contracts

### 6.1 Clean Repository Layout (`vajra-eda/`)

```text
vajra-eda/
├── AGENTS.md · CHANGELOG.md · CODE_OF_CONDUCT.md · CONTRIBUTING.md · LICENSE (GPL-3.0-or-later)
├── README.md · SECURITY.md · THIRD_PARTY_NOTICES.txt · VERSION
├── mise.toml · .editorconfig · .gitattributes · .gitignore · .dockerignore · .env.example
├── Cargo.toml · Cargo.lock · pyproject.toml · uv.lock · package.json · pnpm-workspace.yaml · pnpm-lock.yaml
├── .github/                    # CODEOWNERS, PR/Issue templates, dependabot.yml, ci-{unit,real-core,real-heavy,hygiene}.yml
├── .vajra-dev/                 # LEDGER.json, evidence/*.{red,green}.log, BLOCKER_*.md
├── docs/                       # architecture/ (incl. adr/), guides/, reference/, audit/{REALITY_AUDIT,DISPOSAL_LOG}.md
├── engines/                    # lock.toml · registry.toml · fab_rotation_offsets.toml · oci/Dockerfile
├── crates/                     # PURE RUST (0 Python calls, 0 .unwrap() in src/)
│   ├── vd-types/               # Leaf: i64 nm, i32 mdeg, UUIDv7, ErrorCode (23 codes), 100nm CanonicalHash
│   ├── vd-hw-ir/               # SQLite WAL BoardDB (v1_baseline.sql, tx_intent, user_version, backup, undo)
│   ├── vd-hgit/                # UUID 3-way merge, Hardware SemVer, .vdz zip, pre-commit
│   ├── vd-cad-geom/            # rstar, i_overlay, iTriangle, cavalier_contours, manifold, DRC, net-tie,
│   │                           #   creepage (CTI/PD/alt/slot/CAF), flex_drc, Pre-EMC, IPC-7351/7525, IPC-D-356A
│   ├── vd-kicad-cst/           # Single KiCad S-expr/Prism CST + native Rust Specctra .ses -> IPC importer
│   ├── vd-gerber/              # gerber_parser 0.5 + gerber-types 0.7 + gerber_viewer 0.8 (no egui, lyon tiles!)
│   ├── vd-router/              # placer.rs, pad_to_die + 10.94ps via barrel + backdrill + weave + RF fence scorer
│   ├── vd-pdn/                 # faer 2.5D AC |Z_PDN(f)| + MLCC DC-bias + thermal/Arrhenius + Steinberg
│   ├── vd-mfg/                 # constraint-mgr, bom-analytics, panelizer, wire-harness, pcb-diff, rs274x, eagle_xml, nine-gates
│   └── vd-core-py/             # PyO3 (maturin) `import vd_core` (1 hop, ZERO JSON CLI bounce!)
├── services/vd-host/           # Slim Python 3.14 loopback host (127.0.0.1 + WS + MCP 2026-07-28 + OTel traceparent)
│   ├── workspace_fs.py · engine_transport.py · command_bus.py · auth.py · hardware_governor.py
│   ├── vault.py · mcp_server.py · vision_tiles.py · event_bus.py (typed async pub/sub — 18 Blackboard events)
│   ├── telemetry.py            # Structured JSONL logs, secret scrubber, W3C traceparent, .vd-replay.zip builder
│   ├── adapters/               # 1 thin file per engine (kicad, freerouting, krt, atopile, ngspice, xyce, vacask,
│   │                           #   qucs, snp2le, padne, fasthenry, palace, openems, pychopmarg, build123d, cq_legacy,
│   │                           #   idx, elmer, calculix, openfoam, renode, verilator, hil, kikit, ibom, wireviz, typst,
│   │                           #   inventree, pdf_reader, narad_bridge)
│   └── ee_rules/               # 120+ Z3/SymPy/Pint rules, series-passive V prop, power_seq Z3, errata RAG, WCCA, compliance
├── narad/                      # NARAD AGENT wrapper package (NO fork of hermes-agent v1.1.2!)
│   ├── cli.py                  # `narad`, `narad acp`, `narad serve`, `narad doctor`, `narad update`
│   ├── bootstrap_hermes.py     # Pins NousResearch/hermes-agent v1.1.2 (d8778557d325), sets HERMES_HOME=~/.vajra/narad
│   ├── config.template.yaml    # Exact Hermes keys (vision, aux fallback, skills, egress, 6 backends, cron)
│   ├── skin/vajra-darkroom.yaml# Hermes Skin Engine branding ("NARAD Agent")
│   ├── blackboard.py           # Hub-and-spoke (Chief Architect + 7 specialists), ConflictTicket FSM, write-locks
│   ├── presence.py             # Live canvas Focus Ring / Presence Cursor (yields on gesture_active!)
│   ├── skills/                 # SKILL.md library (L0_DRAFT / L1_SOLVER_PASSED / L2_BENCH_PROVEN tags!)
│   ├── prompts/                # SOUL.md + frozen prefix + partitioned standards vs project ADRs
│   └── evalops/                # E01–E14 real-solver + vision EvalOps scenarios
├── apps/desktop/               # ONE native app: Tauri v2 (wgpu probe, popouts, emit_to 30 FPS, JobObject/pgid, keychain)
│                               #   + React 19 + Dockview (22 Editors, 8 Personas, 14 Menus, Context Bar, 6 Pies, HUD Ghosts)
├── cli/vd_cli/                 # Generated thin live-backend CLI harnesses (`cli-anything-*`, 0 dead scaffolds!)
├── vault-seed/                 # 15 -> 100+ verified blocks + 20+ SBC/SoM templates
├── schemas/                    # board, parts_lock, command, error, vision_tile, ticket, mcp_2026 JSON Schemas
├── parity/                     # candidates.csv, inventory.csv, ignored.csv, screens/
├── tests/                      # frozen-oracle/ (SHA-256 locked!), unit/, integration/, real_solvers/, e2e_playwright/
└── scripts/                    # bootstrap.py, build_vault.py, verify_task.py, audit_no_fakes.py, check_repo_hygiene.py,
                                #   check_parity.py, check_licenses.py, build_notices.py, bench_5k_pad_stress.py
```

**Acyclic Import DAG (CI-Enforced):** `vd-types` → `{vd-hw-ir, vd-cad-geom, vd-kicad-cst, vd-gerber, vd-pdn}` → `{vd-hgit, vd-router, vd-mfg}` → `vd-core-py` → `services/vd-host` → `{narad, cli/vd_cli, apps/desktop}`.

### 6.2 Runtime Common File System (`~/.vajra/` + User Project Workspaces)

* **Global Runtime (`~/.vajra/` or `./.vd-portable/`):** `settings.json`, `vault/{parts.duckdb, blocks/, templates/, calibration.json, step_cache/}`, `engines/{lock.toml, registry.toml, py314/, py312-cad/, narad-venv/, sources/, bin/}`, **`narad/`** *(this IS `HERMES_HOME` — `config.yaml`, keychain refs, `SOUL.md`, `memory.db`, `skills/`, `skins/`, `trajectories/`, `cron.toml`, `logs/`)*, `instances.json` (`0600`/owner DACL), `cache/`, `logs/`.
* **Per-User Project Workspace (`<user-workspace>/<project-name>/` — NEVER inside the `vajra-eda` code repo!):** `.git/`, `.gitattributes` (LF/CRLF + LFS + `merge=kicad-pcb`), `.gitignore` (`.history/` banned!), `.githooks/pre-commit`, `.github/workflows/`, **`board.toml`**, `hw/{src/*.ato, pinmap.json, assembly.toml, board.kicad_{pro,sch,pcb,dru}, sym-lib-table, fp-lib-table, libs/}`, **`locks/parts.lock.json`**, `icd/{pin_contracts.json, power_seq.toml, errata_refs.json}`, `sim/`, `mcad/`, `fw/`, `tests/{hardware_tests.yaml, ...}`, `fab/{..., out/}`, `reviews/`, **`.vajra/`** *(gitignored & rebuildable: `board.db`, `board.db.bak`, `worktrees/`, `cache/`)*.
* **`.vdz` Share Bundle:** Deterministic zstd zip of `<project-name>/` minus `.vajra/cache/` and `fab/out/`.

### 6.3 Core Data, Hashing, `CommandSpec`, `ErrorCode`, `MCP 2026-07-28` & Security

* **`v1_baseline.sql` (`PRAGMA user_version = 1`, WAL, `foreign_keys=ON`, `i64` nm, `i32` mdeg, UUIDv7, UTC ISO-8601):** 25 normalized tables (`meta`, `projects`, `boards`, `sheet_instances`, `components`, `pins` incl. `pad_to_die_um`, `net_classes`, `nets`, `traces`, `vias` incl. `backdrill_stub_nm`, `zones`, `keepouts`, `variants`, `constraints`, `pinmux`, `power_seq`, `undo_journal`, `tx_intent` [`PREPARED|COMMITTING|COMMITTED|ABORTED`], `gate_receipts`, `waivers`, `approvals` [`pending|accepted|rejected|expired|invalidated_rev_drift`], `jobs`, `spend_ledger`, `spatial_reviews`, `eco_build_matrix` [`Config A/B/C/D`, `serial_range`, `gerber_sha256`, `fw_sha256`, `eco_ref`], `_tx_actor_ctx`). Explicit indexes on **every** foreign key.
* **100 nm Canonical Hash:** `((coord_nm + 50) / 100) * 100`, drop deleted/transient/UI fields, NFC Unicode strings, sort by `(table, uuid)`, canonical JSON (no floats), `SHA-256`.
* **`CommandSpec` Envelope:**
  * Input: `{command_id, project_id, base_rev, idempotency_key?, traceparent?, params}`
  * Success: `{ok: true, command_id, new_rev, undo_tx_id?, canonical_sha256?, artifacts, warnings, engine: {id, version, transport, duration_ms}}`
  * Error: `{ok: false, error_code, http_status, message, remediation, entity_uuids, log_ref, traceparent}`
* **`ErrorCode` Enum (23 codes):** `INVALID_JSON`, `INVALID_SCHEMA`, `AUTH_REQUIRED`, `FORBIDDEN_PRINCIPAL`, `ORIGIN_REJECTED`, `SYMLINK_ESCAPE`, `KERNEL_LOCK_VIOLATION`, `STALE_BASE_REV`, `PIN_PARITY_MISMATCH`, `UNKNOWN_NOT_SAFE`, `DRC_VIOLATION`, `ERC_VIOLATION`, `IPC356_MISMATCH`, `UNCONVERGED_EM`, `RSS_CLASH`, `SPEND_CAP_EXCEEDED`, `EGRESS_BLOCKED_NDA`, `ENGINE_UNAVAILABLE`, `ENGINE_TIMEOUT`, `ENGINE_CRASHED`, `TOOL_VERSION_MISMATCH`, `MERGE_CONFLICT`, `GATE8_HUMAN_ONLY`.
* **MCP `2026-07-28`:** Stateless `/mcp` (no `initialize`, no `Mcp-Session-Id`, no deprecated Roots/Sampling/Logging); `server/discover`; headers `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method`, `Mcp-Name` (`400/-32020` on mismatch, `-32021` missing cap, `-32022` bad version); `_meta.traceparent`; `ttlMs` + `cacheScope: "private"`; `io.modelcontextprotocol/tasks` fenced on `base_rev`; MRTR `input_required`; `io.modelcontextprotocol/ui` double-origin CSP sandbox; `RFC 9728`/`8707`/`9207`/CIMD.
* **Security & All `14` `AUDIT_DOSSIER.md` Evidence Defects (plus Any New `S0.01` Findings) Closed:** Note that `AUDIT_DOSSIER.md` (captured at `v0.0.7` / `4ebf75af`) enumerates **14 defect entries** in Section 9 (`#1–14`), NOT 31 — and two items are already fixed at `d244248` (all-zero Ed25519 seed key gone; `nine-gates/src/*.rs` has `0` `.unwrap()`). In `S0.01`, re-audit live code to produce an authoritative numbered defect table (`D-01..D-N`) in `docs/audit/REALITY_AUDIT.md`, and verify every defect has a regression test in `S2.06` (`test_audit_defects_closed.py`): real Ed25519 keys, zero dev bypass env vars, server-side `_auth_principal` enforcement, atomic SQLite rollback on all exceptions, strict `400` on malformed JSON, port-pinned `is_allowed_origin()`, `defusedxml` everywhere, WS frame cap, pre-call LLM spend cap in `spend_ledger`, real segment-to-segment DRC, real `kicad-cli` version reporting, zero `dangerouslySetInnerHTML`/`.innerHTML`, `read_only=True` DuckDB vault, zero `except: pass`, zero `Math.random()` IDs.

---

## Part 7 — `hermes-agent v1.1.2` → **`NARAD Agent`** Complete Blueprint

**Principle:** Zero forking. Run **unmodified `NousResearch/hermes-agent v1.1.2` (MIT, commit `d8778557d325`)** inside `.vajra/engines/narad-venv/` and wrap it cleanly with `narad/` so users experience **`NARAD Agent`** end-to-end while upstream updates remain a single reviewed pin bump.

### 7.1 Isolation, Rebranding & Reused Hermes Capabilities
* **Env Isolation:** `narad/cli.py` sets **`HERMES_HOME=~/.vajra/narad/`** (or `./.vd-portable/narad/`) *before* importing Hermes so the user's `~/.hermes/` is never touched.
* **CLI Surface:** `narad`, `narad acp` (with `realpath` symlink jail), `narad serve`, `narad doctor`, `narad skills ...`, `narad update` (pinned tag bump only; silent auto-update disabled).
* **Headless Integration:** Never embed Hermes's Electron Desktop app or deprecated `web/` dashboard inside Tauri v2. Drive Hermes headless via `narad acp` / `narad serve` / single gateway per host, styled in CLI/TUI via `narad/skin/vajra-darkroom.yaml`. Preserve MIT attribution in `THIRD_PARTY_NOTICES.txt`.
* **Native Hermes Features Reused:** 6 compute backends (`local`, `docker`, `ssh`, `singularity`, `daytona`, `modal`), Skills Engine (`creation_nudge_interval: 0` + `max_skill_chars: 50000` + `skills.external_dirs`), `hermes egress` proxy for `NDA Airgapped` mode, `SOUL.md`, FTS5 `memory.db` (partitioned immutable standards vs mutable project ADRs), frozen prompt prefix, `cron` nightly DRC/stock/PCN/HIL sweeps, `/rollback` checkpoints, and RL trajectory export.

### 7.2 Exact `narad/config.template.yaml` (Fixes `#44299`, `#47742`, `#66829`, `#177635`)

```yaml
# Managed by Vajra-Dhīr — HERMES_HOME=~/.vajra/narad/ (unmodified hermes-agent v1.1.2)
home_mode: "profile"
docker_mount_cwd_to_workspace: false
auto_update: false
model:
  provider: "${NARAD_PROVIDER}"          # ollama | lmstudio | openai | anthropic | gemini | openrouter | offline
  name: "${NARAD_MODEL}"
  supports_vision: ${NARAD_SUPPORTS_VISION}   # probed at connect; kills 120s aux-LLM timeout!
  supports_vision_tool_messages: ${NARAD_TOOL_VISION}  # fixes #47742! false -> user-msg image injection
# IMPORTANT (#44299): omit `auxiliary.vision` completely when supports_vision=true;
# populate ONLY when main model is text-only!
skills:
  creation_nudge_interval: 0             # L0/L1/L2 verifier promotes skills, never blind auto-save
  external_dirs:
    - "${VAJRA_HOME}/vault/skills-verified"
evolution:
  max_skill_chars: 50000                 # default 15,000 rejects real EE skills!
  max_prompt_growth: 1.5
terminal:
  backend: "${NARAD_COMPUTE_BACKEND}"    # local | docker | ssh | singularity | daytona | modal
webapp:
  enabled: false                         # bypasses #177635 browser-chat & deprecated web/ dashboard!
mcp_servers:
  vajra:
    transport: "streamable-http"
    url: "http://127.0.0.1:${VD_PORT}/mcp"
    protocol_version: "2026-07-28"
    headers:
      Authorization: "Bearer ${VD_NARAD_TOKEN}"
```

### 7.3 `NARAD-Vision` (12 Channels), Authority Modes, Blackboard & `E01–E14` EvalOps
* **12 Live WebP Tile Channels** (`max 1536 px`, quality `82`, SHA-256 cached, 3× backoff, per-turn token cap, paired with `{origin_x_nm, origin_y_nm, nm_per_px, layer, rev_id}` affine matrix): (1) Schematic sheets, (2) PCB/BGA fanout zoom, (3) Rust `gerber_viewer` X2 tiles, (4) `kiri`/KiCad 11 diffs, (5) 3D `Viewport3D`/section/Pin-1/flex, (6) `uPlot` SPICE/Bode/FFT/Smith, (7) `PyBERT`/`PyChOpMarg` eye/COM, (8) `Padne`/`faer`/`Palace`/`openEMS`/`Elmer`/`OpenFOAM`/`CalculiX` heatmaps, (9) Datasheet/Errata PDFs (300 dpi), (10) `PyVISA`/`libsigrok` scopes, (11) Factory AOI/AXI X-ray/FA photos, (12) Live UI screenshots.
* **Delivery Routing (`#47742` Safe):** `supports_vision_tool_messages == true` → attach WebP directly in MCP tool result; `false` → stage into immediate follow-up `user` message image block; `supports_vision == false` → route to `auxiliary.vision`.
* **4 Authority Modes & Presence Cursor:** `M0` Off · `M1` Copilot · `M2` Director *(default; pauses at Arch/Power, Floorplan/Stackup, Fab Release)* · `M3` Autopilot *(pauses only at fab order/payment, `git push`, permanent delete, NDA egress)*. Presence Cursor yields immediately on `gesture_active`; `human_locked=true` UUIDs are inviolate; every mutation is `Ctrl+Z` undoable; 16 hot MCP verbs + progressive `defer_loading: true` over all `1,272` controls.
* **Hub-and-Spoke Blackboard:** Chief Architect `NARAD` + 7 specialists (Component/Sch, Analog/PI, Layout/Route, SI/MCAD/Thermal, FW/Twin/HIL, NPI/Fab/Compliance, Read-Only Adversarial QA Gatekeeper with merge veto). `ConflictTicket` FSM: `OPEN → CLAIMED → ARTIFACT_ATTACHED → VERIFIED → CLOSED | STALLED_ESCALATED` (`<= 5` cycles, stall after `2` flat passes → partial-state salvage).
* **14 Real-Solver EvalOps (`E01–E14`):** `E01` ESP32-S3 prompt→fw+PCB, `E02` swapped QFN pinout, `E03` series-passive over-V, `E04` MLCC DC-bias spike, `E05` PM=18° buck, `E06` 240% shunt overload, `E07` `UNCONVERGED_EM` >0.5 dB, `E08` COM <3.0 dB, `E09` 5,000 m altitude 4.44 mm + slot, `E10` BGA `fn<290 Hz` Steinberg, `E11` 0.05 mm RSS clash, `E12` Gerber short (`IPC-D-356A`), `E13` Visual BGA fanout flaw, `E14` Visual datasheet Pin-1/CPL rotation mismatch.

---

## Part 8 — Live-Verified Dec 2026 Cross-OS Engine Matrix (`engines/lock.toml`)

| Engine | Pinned Release | License | `EngineTransport` | Critical Dec 2026 Guardrail |
| :--- | :--- | :--- | :--- | :--- |
| `NousResearch/hermes-agent` | **`v1.1.2`** (`d8778557d325`) | MIT | `LocalSubprocess` | Own smoke gate; `#44299`/`#47742`/`#66829`/`#177635`; `max_skill_chars: 50000`. |
| `KiCad` | **`10.0.9`** + `11.0.0-rc1` lane | GPL-3.0 | `LocalSubprocess` | `kipy 0.9.3` needs GUI; `KiCad 11` drops SWIG & lacks `.ses` import → **Rust `.ses → IPC` importer**. |
| `FreeRouting` | **`v2.6.0`** | GPL-3.0 | `LocalSubprocess` | **MUST pass `-de board.dsn+board.kicad_pro`** (`#508`); `--feature_flags.offline_mode=true`; **`improvement_threshold=2.5` is %**. |
| `KiCadRoutingTools` | **`v0.23.8+`** | MIT | `LocalSubprocess` | **Proposer only!** `vd-cad-geom` scores (bypasses `#2209/#2210/#2224/#1246/#381`). |
| `PCBRouteAgent` | BSD (`arXiv:2611.08175v2`) | BSD | `InProcess` pattern | Do not clone heavy conda `PCBWorld`; keep D3-C fallback escalation. |
| `gerber_parser` / `gerber-types` / `gerber_viewer` | **`0.5.0` / `0.7.0` / `0.8.0`** | MIT/Apache-2.0 | `InProcess` (`vd-gerber`) | Compile `default-features=false` with **`lyon ^1.0`** tessellation (zero `egui`). |
| `atopile` | **`0.15.9+`** (`py314`) | MIT | `InProcess` | `ATO_TELEMETRY=0`; inject KiCad 10/11 paths. |
| `build123d` + `nanocct` + `bd_materials` | **`>=0.15.0`** (Dec 2026) | Apache-2.0 / LGPL | `LocalSubprocess` | **Never mix `OCP` with `nanocct`!** `bd_warehouse` capped `<0.14` → opt `py312-cad`. |
| `ngspice` | **`47`** (Aug 11, 2026) | BSD-3 | `LocalSubprocess` (disposable) | Non-reentrant global C state; verify no `libreadline`; set `SPICE_SCRIPTS`. |
| `Xyce` | **`7.10`** | GPL-3.0 | `LocalContainer`/`SSH` | Prebuilts = `XyceNF` (proprietary) → **build pure OSS `Xyce-7.10` + `Trilinos` in OCI**. |
| `VACASK` + `OpenVAF-Reloaded` | Late 2026 (`vacask-bin`) | **`GPL-3.0-or-later`** | `LocalSubprocess`/`OCI` | Optional RF HB/PSS/PAC/PNOISE/`acstb`. |
| `Qucs-S` | **`26.2.0`** (Dec 1, 2026) | GPL-3.0 | `LocalSubprocess` | Portable Win64/Arm64, Linux AppImage, macOS DMG. |
| `openEMS` + `CSXCAD` | **`v0.37.0` / `0.7.0`** | GPL-3.0 | `LocalSubprocess`/`OCI` | Dropped VTK; Win64 MSVC ZIP has `cp313/cp314` wheels; **force `LC_NUMERIC=C`**. |
| `awslabs/palace` | **`0.20`** (Nov 23, 2026) | Apache-2.0 | `LocalContainer`/`SSH` | `x86_64_v3` (no AVX-512 `SIGILL`), `zmumps` + `libatomic.so.1`, 2-mesh `<=0.5 dB`. |
| `OpenFOAM` | **`v2612`** (Dec 16, 2026) | GPL-3.0 | `LocalContainer`/`SSH` | `chtMultiRegion`, GPU foundations. |
| `Elmer` / `CalculiX` | Current stable | LGPL-2.1 / GPL-2+ | `LocalSubprocess`/`OCI` | `CalculiX` runs as ordinary external CLI subprocess; OCI on macOS. |
| `Renode` | **`1.17.1`** (Dec 2026) | MIT | `LocalSubprocess` (OCI x64 Mac) | Intel Mac dropped; `--hide-monitor --hide-analyzers --hide-log`. |
| `OSS-CAD-Suite` | Daily SHA-256 (`2026-12-30`) | Mixed OSS | `LocalSubprocess` (OCI x64 Mac) | `darwin-x64` dropped; requires system **`perl`** for Verilator. |
| `Typst` | **`0.15.1`** | Apache-2.0 | `LocalSubprocess` | `--font-path` to bundled offline OFL fonts. |
| `KiKit` | **`v1.8.1`** | MIT | `LocalSubprocess` | KiCad `<9` dropped; macOS requires re-sign note or Linux/OCI lane. |
| `WireViz` | **`0.4.1`** | GPL-3.0 | `LocalSubprocess` | Requires system **`graphviz`** (`dot`) probed in `doctor`. |
| `PyChOpMarg` / `PyBERT` | **`>=3.4.0`** / `pyibis-ami>=10` | MIT/BSD | `InProcess` | Invoke `pychopmarg` headless (skip `chaco` GUI). |
| `pypdfium2` (+ opt `PyMuPDF`) | **`5.16.1`** | Apache-2.0/BSD-3 (+opt AGPL) | `InProcess`/`Subproc` | Fast default `pypdfium2`; `pdfplumber` tables; opt `PyMuPDF` external CLI plugin. |
| `InvenTree` | **`>=1.8.0`** (Dec 29, 2026) | MIT | HTTP / `RemoteSSH` | **Pin `>=1.8.0` only** (patches critical `<=1.7.x` privilege-escalation CVEs). |
| `jlcparts` + `CDFER` | Offline Parquet/DuckDB | MIT/Open | `InProcess` (`read_only=True`) | Zero live JLCPCB scraping fragility. |

**Cross-OS Deployment Guards & Observed Windows Host Baseline (`d244248`):** On this Windows host, `PATH` provides `node v24.19.0`, `pnpm`, `python`, `uv`, `rustc`, `cargo`, and `java` — while `kicad-cli`, `ngspice`, `typst`, `renode`, `dot` (`graphviz`), `perl`, and `docker` are **absent from `PATH`**. Portable staging already lives in **`.vd-runtime/`** (`kicad/bin/kicad-cli.exe` = **`10.0.8`**, `msvc/`, `py314/`, `resources/`, `tools/`). `scripts/bootstrap.py` and `engine_transport.py` must probe `.vd-runtime/` / `.vajra/engines/` first before falling back to `PATH`, and re-verify every pinned version in the table above live during `S0.01` before locking `engines/lock.toml`. Ubuntu 24.04+ `libfuse2t64` AppImage note + `.deb`/`.rpm` + NVIDIA/Wayland `wgpu` DMABUF fallback · Windows `\\?\` long paths, owner DACL, `JobObject`, MSVC `link.exe` probe, Defender exclusion note · macOS Gatekeeper / `KiKit` re-sign / Intel Mac OCI · `LC_NUMERIC=C` + `PYTHONUTF8=1` · Offline USB `--export-bundle` / `--from-bundle` · Profiles: `core` (~3 GB), `extended` (~6 GB), `oci-heavy` (~10 GB, optional remote host).

---

## Part 9 — Complete 11-Stage, 46-Task Atomic Execution Plan (`S0.01` → `S10.02`)

> **Execution Contract:** 1 fresh session per task (`<= 3` modules), real TDD `RED → GREEN`, `verify_task.py` exit `0`, Conventional Commit + `git commit -s`, zero `git push`. **Stop-Hook Rule:** keep `scripts/verify.ps1` (and the active Stop hook) green at every single commit until `verify_task.py` replaces it in `S0.04` — update the hook config atomically in the same commit if commands move.
>
> **Mega-Task Split Rule (Honest Session Sizing):** Tasks marked **`[SPLIT]`** below exceed the `<= 3 modules / 1 session` budget and MUST be broken into `.a / .b / .c` sub-entries in `.vajra-dev/LEDGER.json` during `S0.04` before execution: `S2.03` (split: geom core vs DRC/net-tie vs creepage/IPC-D-356A), `S2.05` (1 crate per sub-task: `vd-hgit`, `vd-router`, `vd-pdn`, `vd-mfg`), `S6.02` (HUD ghosts · Sch/PCB · Monaco/xterm · Calc/Constraint Mgr), `S7.02` (electrical/voltage · thermal/EMC · Z3 power-seq/errata), `S8.02` (PI `Padne`/`faer` · EM `Palace`/`openEMS` · Channel `PyChOpMarg`), `S8.03` (MCAD/IDX · thermal/vib `Elmer`/`CalculiX` · CFD `OpenFOAM`), `S9.02` (DOE/ECO/SPC/FA · InvenTree/SBOM/regulatory · 100+ blocks/20+ SoM templates), `S9.03` (EvalOps/stress · installers/SLSA/clean-VM · 21-state Playwright + 3-OS CI).

### Stage 0 — Forensic Snapshot, Safe Sanitization, Governance & Clean-Slate Harness (`5` Tasks)
| Task | Exact Scope (`allowed_paths`) | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S0.01`** | **Pure Read-Only Forensic Snapshot & Immutable Tag:** Create `git tag legacy-d244248`; record dirty/untracked tree (`M .gitignore`, `?? Overhaul.md`, `?? apps/tauri-shell/src-tauri/gen/`, `?? packages/vd-cli-anything/vd_cli_anything.egg-info/`, `?? vajra_dhir_master_plan.md` — leave untracked); probe `PATH` AND `.vd-runtime/` versions verbatim + verify Dec 2026 pinned tags (`hermes-agent v1.1.2`, `KiCad`, `FreeRouting`, `build123d`, `InvenTree`, `ngspice`, `Typst`, `Palace`, `OpenFOAM`); classify all `74` `scripts/test-*` & `24` `tests/` files (real vs `node:vm`/mock); produce numbered live defect table (`D-01..D-N`) replacing stale `AUDIT_DOSSIER.md` counts; write **ONLY** `docs/audit/REALITY_AUDIT.md`. | — | `R-19`, `R-22` | `legacy-d244248` tag exists; `git diff` touches only `docs/audit/REALITY_AUDIT.md`. |
| **`S0.02`** | **Safe Docs Sanitization, Governance Update & Untracked Cleanup (Keep `verify.ps1` Green!):** Verify `legacy-d244248` tag and owner `Q4` license decision (`AGPL-3.0-only` vs `GPL-3.0-or-later`). Delete ONLY obsolete docs/plans (`ARCHITECTURE_LOCK.md`, `EXECUTION_DRIVER_v0.0.9.md`, `phase2_consensus_arbiter.md`, `REMEDIATION_PLAN.md`, `task.md`, `DECISIONS.md`, `GOVERNANCE.md`, `docs/superpowers/`, `docs/packs-repo-template/`, `Overhaul.md`), `vendor/MANIFEST.json`, `fixtures/starter-kg/starter_kg.duckdb` *(only if no live test requires it, else defer to `S3.03`)*, and untracked junk (`projects/rpi5-library-kiosk/software`, `apps/tauri-shell/src-tauri/gen/`, `packages/vd-cli-anything/vd_cli_anything.egg-info/`). Move `vajra_dhir_master_plan.md` → `docs/architecture/MASTER_PLAN.md`. **DO NOT delete `packages/mcp-gateway/`, `packages/nine-gates/`, `packages/symbolic-verifier/`, or `scripts/verify.ps1` here.** Log every removal in `docs/audit/DISPOSAL_LOG.md`. Update existing OSS docs & `.github/` templates in place; add `docs/architecture/adr/0001–0004` + `.github/ISSUE_TEMPLATE/hardware_regression.yml`. | `S0.01` | `R-01`, `R-21` | `DISPOSAL_LOG.md` complete; zero broken local links; **`scripts/verify.ps1` exits `0` (`VERIFY: PASS`)**. |
| **`S0.03`** | **UI Feature Parity Baseline:** Run `scan_ui.py` + `check_parity.py --init` across KiCad (`877+35`) + target engines → `parity/{candidates,inventory,ignored}.csv` + `THIRD_PARTY_NOTICES.txt` baseline. | `S0.02` | `R-09` | Every control target has ID + disposition queue; zero orphan entries. |
| **`S0.04`** | **Anti-Hallucination & Repo-Hygiene Harness:** Create updated `AGENTS.md`, `.vajra-dev/LEDGER.json` (splitting **`[SPLIT]`** tasks into `.a/.b/.c` entries!), `scripts/verify_task.py`, `scripts/audit_no_fakes.py`, `scripts/check_repo_hygiene.py`, `.github/workflows/ci-hygiene.yml`. Update Stop-hook config cleanly only after `verify_task.py` runs `verify.ps1` gates. | `S0.03` | `R-11`, `R-19` | `verify_task.py --self-test` catches planted `except: pass`, root clutter, `projects/` re-entry, scope leak, oracle edit, `.unwrap()`, `node:vm`, and zero-seed key. |
| **`S0.05`** | **Clean-Slate Frozen-Oracle & 5-Tier Test Pyramid Bootstrap:** Establish clean `tests/{unit,integration,real_solvers,e2e_playwright,frozen-oracle}/`; port sanitized golden fixtures (`fixtures/golden-buck-mcu`, `fixtures/golden-mixed-mcu`) + real tests from `tests/integration/` & audited `scripts/test-*` + initial poisoned boards; retire confirmed `node:vm`/mock-only scripts; lock `tests/frozen-oracle/SHA256SUMS`. | `S0.04` | `R-19` | `SHA256SUMS` locked; `audit_no_fakes.py` = `0`; `check_repo_hygiene.py` = `0`. |

### Stage 1 — Cross-OS Bootstrap, Tooling & Exact Schemas (`3` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S1.01`** | Root manifests: `LICENSE` (`GPL-3.0-or-later`), `THIRD_PARTY_NOTICES.txt`, `VERSION`, `mise.toml` (`node 24`, `py 3.14`, `rust`, `uv`, `pnpm`, `wasmtime 51`), `.editorconfig`, `.gitattributes`, `.gitignore`, `.dockerignore`, `.env.example`, `engines/{registry,lock,fab_rotation_offsets}.toml`. | `S0.04` | `R-03`, `R-21` | CRLF/LF test passes; 0 hardcoded OS paths; `check_repo_hygiene.py` exits `0`. |
| **`S1.02`** | `schemas/{board,parts_lock,command,error,vision_tile,ticket,mcp_2026}.schema.json` + `scripts/check_licenses.py` (minimal hygiene, 0 firewall bureaucracy). | `S1.01` | `R-02`, `R-15` | Valid/invalid fixture tests pass; `check_licenses.py` exits `0`. |
| **`S1.03`** | `scripts/bootstrap.py` + `services/vd-host/engine_transport.py` (`--profile core|extended|oci-heavy`, `--doctor`, `--offline`, `--export-bundle`, `--from-bundle`, `LC_NUMERIC=C`, `PYTHONUTF8=1`, `ATO_TELEMETRY=0`, `perl`/`graphviz` probes, real Playwright Chromium). | `S1.02` | `R-03`, `R-19` | `--profile core --doctor` exits `0` printing real versions; `import OCP` raises `ModuleNotFoundError` in `py314`; Playwright screenshots localhost. |

### Stage 2 — Pure Rust Single-Authority Core & `vd_core` PyO3 (`6` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S2.01`** | `crates/vd-types`: `i64` nm (`i128` math), `i32` mdeg, `UUIDv7`, `ErrorCode` (23 codes), **100 nm Canonical Semantic Hash** + `proptest` property suite. | `S1.02` | `R-02` | `12.345600 mm == 12.345640 mm` hash; `12.345700 mm` differs; 0 `.unwrap()`. |
| **`S2.02`** | `crates/vd-hw-ir`: squashed `v1_baseline.sql` (25 tables incl. `eco_build_matrix`, `power_seq`, `tx_intent`, `spend_ledger`), `user_version=1`, `.vd.db.bak`, single undo stack, `KERNEL_LOCK_VIOLATION`, WAL RO pool. | `S2.01` | `R-01`, `R-11` | `kill -9` mid-tx recovers cleanly; non-`IntegrityError` rolls back 100%; agent locked edit fails `KERNEL_LOCK_VIOLATION`. |
| **`S2.03` `[SPLIT]`** | `crates/vd-cad-geom`: `rstar`, `i_overlay`, `iTriangle`, `cavalier_contours`, `manifold`; **real segment-to-segment DRC**, `is_net_tie`, copper balance, MLCC flex, `creepage` (`CTI/PD/×1.48 @ 5 km/milled slots/CAF`), `flex_drc`, Pre-EMC, `IPC-7351`, `IPC-D-356A`. *(Split `.a/.b/.c` in `LEDGER.json`.)* | `S2.01` | `R-11`, `R-12` | Catches touching diagonal traces with distant midpoints; `4.44 mm` @ 5 km; Gerber-only short caught by `IPC-D-356A`. |
| **`S2.04`** | `crates/vd-kicad-cst` (single KiCad CST + **Rust `.ses → IPC` importer**) + `crates/vd-gerber` (`gerber_parser 0.5` + `gerber-types 0.7` + **`gerber_viewer 0.8` `default-features=false` + `lyon` headless tiles**). | `S2.01` | `R-02`, `R-13` | Lossless KiCad 10 round-trip; `.ses` imports tracks/vias; X2 Gerber tessellates with 0 `egui` dep. |
| **`S2.05` `[SPLIT]`** | `crates/{vd-hgit, vd-router, vd-pdn, vd-mfg}` (`hw-merge`, `placer.rs`, `constraint-mgr`, `bom-analytics`, `faer` PDN, `panelizer`, `wire-harness`, `pcb-diff`, `rs274x`, `eagle_xml`, `nine-gates` already 0 `.unwrap()`). *(1 crate per `.a/.b/.c/.d` sub-task.)* | `S2.02–S2.04` | `R-02`, `R-05` | `cargo test --workspace && cargo clippy --workspace --all-targets -- -D warnings` exits `0`. |
| **`S2.06`** | `crates/vd-core-py` (**PyO3 `maturin` `import vd_core`**) + `services/vd-host/{auth, command_bus, hardware_governor, event_bus, telemetry}.py` — **closes ALL numbered defects `D-01..D-N` from `S0.01` `REALITY_AUDIT.md`** (incl. remaining `AUDIT_DOSSIER.md` `#1–14`). | `S2.05` | `R-02`, `R-11` | `tests/integration/test_audit_defects_closed.py` passes (real Ed25519 key, `_auth_principal` enforcement, strict `400` JSON, port-pinned Origin, `defusedxml`, WS cap, pre-call spend cap, OTel `traceparent`, 0 JSON CLI bounce). |

### Stage 3 — Common File System, `hgit` & Real `>= 25,000`-Pin Vault (`3` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S3.01`** | `services/vd-host/workspace_fs.py` (`~/.vajra/` + external user project workspaces, `.vajra/board.db` rebuild from Git, `.githooks/pre-commit`, `.vdz` zip, `hgit` CLI/API, Hardware SemVer). | `S2.06` | `R-01`, `R-05` | Delete `.vajra/` → rebuild `board.db` identically; disjoint 3-way merge 0 conflict; colliding edit halts with Violet Ghost; `.vdz` round-trips. |
| **`S3.02`** | Clean seed migrator (reading read-only from `legacy-d244248` git tag!) for verified reference fixtures (`fixtures/golden-buck-mcu`, `fixtures/golden-mixed-mcu`, `templates/host-mechanics/`, `runtime-bundle/` starter seeds, `packages/vd-board-packs/` packs) into `vault-seed/` and `tests/frozen-oracle/` (**zero** irrelevant `projects/` imported; note `designs/` does not exist in `d244248`). | `S3.01`, `S0.05` | `R-01`, `R-16` | Migrated seeds round-trip with 0 lost nets/parts/coords; `SHA256SUMS` updated and verified. |
| **`S3.03`** | `scripts/build_vault.py` + `services/vd-host/vault.py`: official `KiCad 10.0.9` `.kicad_sym`/`.kicad_mod` + offline `jlcparts`/`CDFER` Parquet + MLCC DC-bias curves + **`15` L1-verified starter blocks** → `~/.vajra/vault/parts.duckdb` (`read_only=True`). | `S1.03`, `S3.01` | `R-04`, `R-16` | `parts >= 2,000`, `pins >= 25,000`, 0 RW lock contention, planted MCU pin swap raises `PIN_PARITY_MISMATCH`. |

### Stage 4 — Slim Tauri v2 App + First **100% REAL** Vertical Slice (`4` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S4.01`** | `apps/desktop/src-tauri`: native `wgpu` probe, Linux NVIDIA/Wayland `DMABUF` guard, **`emit_to` 30 FPS throttler**, `JobObject`/pgid, OS Keychain IPC, owner-DACL loopback auth. | `S2.06` | `R-09`, `R-10` | `test_tauri_emit_to_throttle.rs`; `ULTRA_LIGHT` boots `< 3 s` / `< 350 MB` RAM. |
| **`S4.02`** | Minimal React 19 + Dockview vertical-slice UI + `CommandBus` client + `uPlot` + Rust `vd-gerber` Canvas2D/WebGL2 viewer (0 `.innerHTML`) + unified `Ctrl+Z` + zero nested scrollboxes. | `S4.01`, `S3.03` | `R-09`, `R-10` | Real Playwright Chromium renders Gerber X2 + `uPlot` waveform, 0 console errors. |
| **`S4.03`** | Real adapters: `adapters/{kicad, ngspice, freerouting, typst}.py` (`KiCad 10.0.9`, disposable `ngspice 47` BSD `editline` + 5-tier model fidelity, `FreeRouting 2.6.0` **`-de .dsn+.kicad_pro` + `offline_mode=true` + `%` threshold `2.5` + `ndjson`**, `Typst 0.15.1` offline fonts + cold-R + red watermark). | `S4.02` | `R-06`, `R-13` | All 4 pass real-binary smoke (`0` skipped, `0` mocks, NDA egress blocks FreeRouting). |
| **`S4.04`** | **Real `golden-buck-mcu` (4L) End-to-End Slice** in 1 window: Place → `.ato`/Sch → `kicad-cli` ERC → `ngspice 47` `.OP/.TRAN/.AC` in `uPlot` → PCB sync → `FreeRouting 2.6.0` (0 DRC) → Rust `gerber_viewer` X2 → `IPC-D-356A` proof → `Typst` PDF → `hgit` commit → `Ctrl+Z` + **short & wrong-pin fail-closed tests**. | `S4.03` | `R-06`, `R-19` | 100% REAL green slice with Playwright screenshots, saved artifacts, `audit_no_fakes.py` = `0`. |

### Stage 5 — `hermes-agent v1.1.2` → **`NARAD Agent`**, Vision & Prompt-to-ESP32 (`5` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S5.00`** | **`narad/` Rebrand & Isolation Package:** pin unmodified `NousResearch/hermes-agent v1.1.2` (`d8778557d325`) in `narad-venv/`; `HERMES_HOME=~/.vajra/narad/`; `narad` CLI (`narad`, `acp`, `serve`, `doctor`, pinned `update`); `skin/vajra-darkroom.yaml`; `SOUL.md`; `max_skill_chars: 50000`; `creation_nudge_interval: 0`; `external_dirs`; `webapp.enabled: false` (`#177635`); `hermes egress` hook; upstream MIT credit in `THIRD_PARTY_NOTICES.txt`. | `S4.04` | `R-07`, `R-08` | `narad doctor` exits `0`; `~/.hermes/` untouched; `narad --version` prints `NARAD (hermes-agent 1.1.2)`; 0 upstream files modified. |
| **`S5.01`** | `services/vd-host/mcp_server.py`: stateless **`MCP 2026-07-28`** (`server/discover`, `Mcp-Method`/`Mcp-Name` `-32020`, `-32021/-32022`, `_meta`, MRTR, `Tasks` with `base_rev`, `MCP Apps` CSP sandbox, `cacheScope: "private"`, RFC 9207 `iss`, 0 deprecated Roots/Sampling/Logging) + 3-Tile Router (OS Keychain, pre-call spend cap, `NDA Airgapped` + `hermes egress`). | `S5.00` | `R-07`, `R-11` | `test_mcp_2026_protocol.py` + `test_privacy_router.py` exit `0`. |
| **`S5.02`** | `services/vd-host/vision_tiles.py`: 12-channel WebP tile stream with affine pixel→nm matrix, `supports_vision` probe, `#44299`-safe `auxiliary.vision`, **`#47742`-safe `supports_vision_tool_messages` user-msg fallback**, `narad acp` + `realpath` symlink jail. | `S5.01` | `R-07` | `test_narad_vision_real.py`: `< 5 s`/tile on vision model, 0 120 s timeout, symlink escape `403`, `#47742` regression green. |
| **`S5.03`** | `narad/blackboard.py` + `narad/presence.py` + `M0–M3` modes + Presence Cursor (`gesture_active` yield, `human_locked` immunity, `Ctrl+Z`) + 6 Hermes compute backends + **1-Click Remote SSH/Tailscale Burst UI** + Cron + FTS5 + `L0/L1/L2` tags + RL trajectories. | `S5.02` | `R-08`, `R-20` | Artifact-only ticket close; stall salvage after 2 flat passes; 0 `human_locked` drift. |
| **`S5.04`** | **Prompt → Real ESP32-S3 Product Test (`M3`)**: PRD + 3-option Pareto → blocks → Sch + PCB + compiled ESP-IDF/Zephyr fw → `ngspice` → visual self-critique catching `E13` (BGA fanout flaw) & `E14` (Pin-1/CPL rotation mismatch) → clean `hgit` PR. | `S5.03` | `R-08`, `R-14` | `E01, E13, E14` green on real binaries + saved tiles. |

### Stage 6 — Unified Hybrid Studio UI & `1,272`-Control Parity (`4` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S6.01`** | Full Dockview Shell: 14 Menus, 8 Personas (`Alt+1..8`), 34 px Context Bar, Activity/Side Bars, Bottom Drawer, `Ctrl+Shift+P`/`Ctrl+P`/`Ctrl+K Z`/`Tab`, Non-Destructive Reconciler (`moveTo`+`always`), Tauri `WebviewWindow` popouts (`emit_to` 30 FPS), 6 Pie Menus (`Q/Z/~/./Shift+S/Shift+A`), KiCad/Altium keymaps, Okabe-Ito HiDPI themes. | `S5.04` | `R-09` | Real Playwright `shell_personas_popout.spec.ts`: keep-alive across 8 Personas, popouts, flat RAM over 10 min. |
| **`S6.02`** | Capture/Code/Layout/Library Editors + **60 FPS HUD Ghosts** (`Ω/mm/ps`, split-plane halo, decoupling tether, altitude creepage ring, thermal preview, Pin-1 guide) + `ecad-viewer`/`Prism` Sch + PCB (`is_net_tie`, zones, Appearance/Selection/Properties) + offline Monaco (LRU 8) + `xterm.js` (`portable-pty`) + Tabbed Sym/FP/IPC-7351/`pl_editor`/`bitmap2component`/9-Tab PCB Calc + `< 16 ms` Constraint Manager + 1-drag=1-undo batching. | `S6.01` | `R-09`, `R-17` | Real Playwright interaction + 1-drag=1-`Ctrl+Z` + `test_ipc7351_math.py` green. |
| **`S6.03`** | `Viewport3D` (single `THREE.WebGLRenderer`, off in `ULTRA_LIGHT`, unmodified dynamic `occt-import-js` 60 s idle kill, `0.000 mm` 2D↔3D↔Gerber parity) + `kiri`/KiCad 11 4-domain PR diff + `SystemAssembly` (`@xyflow` + Rust Sugiyama) + rigid-flex 3D fold slider + Variants/Jumpers/Geo Re-Annotate + Z3 `pinmap.json` swap. | `S6.02` | `R-09` | `test_coord_parity_2d_3d_gerber.py` + `viewport3d_crossprobe.spec.ts` green. |
| **`S6.04`** | Burn down remaining `parity/inventory.csv` rows + regenerate live `cli/vd_cli` (`cli-anything-*`) from `CommandRegistry` (0 scaffolds). | `S6.03` | `R-09` | `check_parity.py parity --release` exits `0` (`0` orphans, `>= 95%` CLI parity). |

### Stage 7 — Compiler, 120+ Physics Rules & Hybrid High-Speed Routing (`4` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S7.01`** | `adapters/atopile.py` (`0.15.9+`, `ATO_TELEMETRY=0`, KiCad 10/11 paths) + unidirectional `pinmap.json` reconciler + Sugiyama beautifier. | `S6.04` | `R-12` | Reverse GUI swap never destroys `.ato`. |
| **`S7.02`** | `services/vd-host/ee_rules/`: 120+ Pint/SymPy/Z3 rules (series-passive V prop, MLCC DC-bias, Cu balance, MLCC flex, WCCA/$2^k$, 45/55 °C Arrhenius, Pre-EMC/ESD, IPC-7351C/7525 stencil, **Z3 power-seq `RSMRST#→PLT_RST#`**, exact-rev errata RAG via `pypdfium2` + opt `PyMuPDF`, `uncertainty_band`). | `S7.01` | `R-12` | `18/18` poisoned boards caught & auto-remediated; `0` false positives across 5 frozen boards. |
| **`S7.03`** | `adapters/krt.py` (proposer-only, anti-`#2209/#2210/#2224/#1246` Rust scorer) + `PCBRouteAgent` corridors + opt `OrthoRoute` + `FreeRouting 2.6.0` single-step debug + `human_locked` SHA-256 proofs + 3-pass zone refill. | `S7.02` | `R-13` | Real `kicad-cli` 0 DRC on routed `golden-buck-mcu` + all 4 KRT regressions green. |
| **`S7.04`** | High-speed detailing: `±2.0 ps` serpentine (`pad_to_die_length` + `10.94 ps` via barrel), `≤0.30 mm` backdrill (`121.9 GHz`), `10°` glass-weave zig-zag, VIPPO Type VII, microvia AR ≤0.8:1, `cavalier_contours` teardrops, λ/20 RF fence, **2D roughness+etch-factor impedance solver**. | `S7.03` | `R-13` | `cargo test -p vd-router -p vd-cad-geom` + roughness Z₀ check green. |

### Stage 8 — Full Multi-Physics, MCAD/Thermal/Vib/CFD & Firmware/RTL/HIL (`5` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S8.01`** | Circuit/RF Solvers: browser `EEcircuit` WASM X-Ray + 5-tier model fidelity badges + `adapters/{xyce,vacask,qucs,snp2le}.py` (`Xyce 7.10` OSS OCI, opt `VACASK` GPL-3.0, `Qucs-S 26.2.0`, `snp2le` passivity). | `S7.04` | `R-12` | Catches 240% shunt overload + PM=18° on real `ngspice 47`; `snp2le` & `Xyce` HB smoke pass. |
| **`S8.02`** | PI, EM & Channel SI: `Padne` (S-expr, 0 `pcbnew`) + Rust `faer` AC `\|Z_PDN(f)\|` (DC-bias spike) + `FastHenry2`/`FasterCap` + opt `FYPA` + **`Palace 0.20`** (`x86_64_v3`, 2-mesh `≤0.5 dB`) + **`openEMS v0.37.0`** (`LC_NUMERIC=C`, `gerber2ems`) + `scikit-rf` + `PyChOpMarg >= 3.4.0` (COM ≥3.0 dB, `.ibs`, `Scd21`). | `S8.01` | `R-12` | Reproduces DC-bias spike; catches `UNCONVERGED_EM` & COM fail on real solvers. |
| **`S8.03`** | MCAD, IDX, Thermal, Vib & CFD: `build123d>=0.15 + nanocct` + `bd_materials` + opt isolated `py312-cad` (`CadQuery`/`OCP`/`bd_warehouse`) + opt `FreeCAD` + RSS `≥0.292 mm` clash + `ProSTEP IDX` XML + `Elmer FEM` + `CalculiX` Steinberg (`fn ≥ 290 Hz`) + remote **`OpenFOAM v2612`** `chtMultiRegion`. | `S6.03` | `R-12` | Catches 0.05 mm near-miss, 0.8 mm cutout shift, IDX round-trip, Steinberg fail + `py312-cad` isolation. |
| **`S8.04`** | Firmware Twin & RTL: `Renode 1.17.1` portable (`--hide-monitor --hide-analyzers --hide-log`, auto-`.repl`, PC→`addr2line`, brownout/stuck-SDA faults; Intel Mac OCI) + `OSS-CAD-Suite` (`Verilator`/`Yosys`/`SymbiYosys`/`Icarus`, `perl` probed) + `SimFabric` + SBC Host-Shim. | `S8.01` | `R-14` | `8/8` mixed-signal, power-loss & Verilator↔Renode scenarios green. |
| **`S8.05`** | Multi-target FW codegen (`pinmux_z3` → `.h/.rs/.overlay/.dts/.py`) + **Companion pogo-pin Test-Jig PCB generator** + `Unity/CMock/GTest` host harness + `probe-rs`/RTT + `PyVISA` + `libsigrok` + `OpenOCD` BSDL/SVF + DFT ≥1.27 mm + `CIRCUIT/FIRMWARE/MISMATCH` triager. | `S8.04` | `R-14` | Test-jig Gerber emits cleanly; simulated SCPI/Sigrok/SVF/Test-Jig bench green. |

### Stage 9 — 6 Fabs, NPI, Compliance, PLM, 100+ Blocks & Honest `v0.0.9` (`4` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S9.01`** | **6 Fab Presets** (`JLCPCB`, `PCBWay`, `PCB Power India`, `LionCircuits`, `OSH Park`, `Hand-Solder`) + `KiKit 1.8.1` 10-section/V-score MLCC (macOS note) + `iBOM` + `2581check` + `WireViz 0.4.1` (`graphviz` probed) + `fab_rotation_offsets.toml` 0° CPL auditor + Draftsman ISO/ASME + `vd-ci` SARIF/JUnit. | `S7.04`, `S8.05` | `R-15` | Catches Gerber short (`IPC-D-356A`), V-score fail, unmapped CPL; `vd-ci` exits 1 on poisoned DRC. |
| **`S9.02`** | NPI & Compliance: Build Matrix DOE `A/B/C/D` + ECO + SPC/$C_{pk}$ + FA `(x,y)` photo pinning + **`InvenTree >= 1.8.0`** REST + EMS attrition/MOQ + CycloneDX SBOM + **BIS CRS / WPC ETA 6 GHz (`G.S.R. 47(E)`) / TEC MTCTE / CPCB EPR / FCC / CE / UL** + **`100+` verified blocks + `20+` SBC/SoM templates** (incl. 6–8L ARM/RISC-V SoM laptop carrier). | `S9.01` | `R-15`, `R-16` | 100+ blocks load & pass ERC; compliance PDF compiles offline with `Typst 0.15.1`. |
| **`S9.03`** | Hardening, Stress, Replay & Clean-VM: `14/14` EvalOps (`E01–E14`), `bench_5k_pad_stress.py`, `.vd-replay.zip` (incl. Vision tiles), backup/restore drill, `< 60 s` Bootstrap Wizard + `vd doctor --fix`, signed `.msi`/`.deb`/`.rpm`/`.AppImage`/`.dmg` + SLSA provenance + clean weakest-spec VM (install/upgrade/rollback/uninstall), 21-state darkroom Playwright matrix, **3-tier 3-OS GitHub Actions** (`ci-unit < 2 min`, `ci-real-core < 12 min`, nightly `ci-real-heavy < 45 min`, **0 skipped**). | `S8.02`, `S8.03`, `S9.02` | `R-10`, `R-19`, `R-21` | `14/14` EvalOps + stress budgets + 3-OS CI + clean-VM matrix green. |
| **`S9.04`** | **Honest `v0.0.9` Release:** atomic `0.0.9` bump; `NOT_FABRICATED_0_OF_3` & 4-State Evidence Ladder (`S0..S3`); fresh-session hostile diff review; signed local `v0.0.9` tag (**STOP before `git push`**). | `S9.03` | `R-22` | `verify_task.py` + `audit_no_fakes.py` + `check_repo_hygiene.py` + `check_parity.py --release` + `check_licenses.py` exit `0`. |

### Stage 10 — Physical Reality Gate & Calibration (`v1.0.0`) (`2` Tasks)
| Task | Exact Scope | Deps | Reqs | Hard Exit Gate |
| :--- | :--- | :---: | :---: | :--- |
| **`S10.01`** | Fabricate, assemble & 7-step current-limited bring-up of **Board #1 (ESP32-S3 prompt-to-product)** + **Board #2 (6–8L ARM/RISC-V SoM carrier)** strictly through Vajra-Dhīr + `NARAD-Vision`. | `S9.04` | `R-18`, `R-22` | Scope, IR thermal, VNA `.sNp`, TDR coupon, SPC logs ingested into **`calibration.json`** & `tests/frozen-oracle/`; blocks promoted **`L2_BENCH_PROVEN`**. |
| **`S10.02`** | Close every physical CAM/CPL/model divergence, re-run full regression suite, sign **`BENCH_EVT_VERIFIED`**, unlock honest **`v1.0.0`**. | `S10.01` | `R-22` | Signed physical logs committed + `ci-real` 100% green. |

---

## Part 10 — Ready-to-Execute Copy-Paste Prompts (`S0.01` & `S0.02`)

Because `Q1`, `Q2`, and `Q3` are locked, you can run **`S0.01`** immediately, then immediately run **`S0.02`** in the next fresh session without any pauses or contradictions.

### Session 1 Prompt — `S0.01` (Pure Read-Only Forensic Snapshot & Tag)

```text
Execute ONLY Task S0.01 (Pure Read-Only Forensic Snapshot & Immutable Tag) from vajra_dhir_master_plan.md.
1. Do NOT delete any files, do NOT edit any source code, do NOT touch `vajra_dhir_master_plan.md`
   (leave it untracked), and do NOT write new tests in this session.
2. Create `git tag legacy-d244248` (if not already tagged) and record `git status --short`
   (note uncommitted items are NOT captured by the tag), `git log -n 5 --oneline`,
   top-level directory inventory, and sizes.
3. Probe installed versions verbatim on BOTH `PATH` and `.vd-runtime/`:
   OS, arch, RAM, GPU, node, pnpm, python, uv, rustc, cargo, msvc/cc/clang, kicad-cli,
   ngspice, typst, renode, graphviz (dot), perl, java, docker, playwright.
   If network is available, verify every Dec 2026 pinned release/SHA in Part 8 + run CVE checks.
4. Classify all `74` `scripts/test-*` and `24` `tests/` files (real vs `node:vm`/mock/stub) and
   emit an authoritative numbered live defect table (`D-01..D-N`) verifying which of
   `AUDIT_DOSSIER.md` `#1–14` remain open at `d244248`.
5. Commit ONLY `docs/audit/REALITY_AUDIT.md` with `git commit -s -m "docs(audit): record S0.01 read-only reality audit"` (NO `git push`).
6. Run `scripts/verify.ps1` and verify `VERIFY: PASS`.
7. Print: Task ID (`S0.01`), commit SHA, summary of findings, next task (`S0.02`), and STOP immediately.
```

### Session 2 Prompt — `S0.02` (Safe Docs Sanitization, Governance Update & Untracked Cleanup)

```text
Execute ONLY Task S0.02 (Safe Docs Sanitization, Governance Update & Untracked Cleanup) from vajra_dhir_master_plan.md.
1. Verify `git tag legacy-d244248` exists AND confirm owner `Q4` decision (`GPL-3.0-or-later` vs keep `AGPL-3.0-only`) before editing `LICENSE`.
2. DO NOT delete `packages/mcp-gateway/`, `packages/nine-gates/`, `packages/symbolic-verifier/`, `packages/crossprobe-bus/`, or `scripts/verify.ps1` (Stop hook depends on them; they stay green until replaced in later stages).
3. Remove ONLY confirmed obsolete docs/plans/untracked junk from Bucket 1:
   - Obsolete tracked docs: `ARCHITECTURE_LOCK.md`, `EXECUTION_DRIVER_v0.0.9.md`, `phase2_consensus_arbiter.md`, `REMEDIATION_PLAN.md`, `task.md`, `DECISIONS.md`, `GOVERNANCE.md`, `docs/superpowers/`, `docs/packs-repo-template/`, `vendor/MANIFEST.json`.
   - Untracked clutter: `Overhaul.md`, `projects/rpi5-library-kiosk/software`, `apps/tauri-shell/src-tauri/gen/`, `packages/vd-cli-anything/vd_cli_anything.egg-info/`.
   - Move `vajra_dhir_master_plan.md` -> `docs/architecture/MASTER_PLAN.md`.
4. Write `docs/audit/DISPOSAL_LOG.md` recording every deleted/moved path and rationale.
5. Update existing OSS governance files & `.github/` templates IN PLACE (do not overwrite existing `CODEOWNERS`, `dependabot.yml`, `PULL_REQUEST_TEMPLATE.md`, `ISSUE_TEMPLATE/` blindly); add `.github/ISSUE_TEMPLATE/hardware_regression.yml` and `docs/architecture/adr/0001–0004`.
6. Run `python scripts/check-links.py` AND `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify.ps1` (MUST exit `0`, `VERIFY: PASS`).
7. Commit with `git commit -s -m "chore(repo): sanitize obsolete docs and update OSS governance (S0.02)"` (NO `git push`).
8. Print: Task ID (`S0.02`), commit SHA, exact file counts removed/moved/updated, next task (`S0.03`), and STOP immediately.
```
