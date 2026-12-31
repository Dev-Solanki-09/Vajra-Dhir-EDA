<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/banner-light.svg">
    <img alt="Vajra-Dhīr EDA — Open-Source Autonomous &amp; Manual Hardware/Software Co-Design IDE" src="assets/banner-dark.svg" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-hygiene.yml">
    <img src="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-hygiene.yml/badge.svg" alt="CI Hygiene &amp; Anti-Fake Gate">
  </a>
  <a href="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-spec-integrity.yml">
    <img src="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-spec-integrity.yml/badge.svg" alt="Spec &amp; Security CI">
  </a>
  <a href="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-cross-platform-matrix.yml">
    <img src="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-cross-platform-matrix.yml/badge.svg" alt="3-OS Qualification Matrix">
  </a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0--or--later-10B981.svg" alt="License: GPL-3.0-or-later"></a>
  <a href="docs/RELEASE_NOTES.md"><img src="https://img.shields.io/badge/Release-v0.0.9--pre%20Alpha-3B82F6.svg" alt="Release: v0.0.9-pre Alpha"></a>
  <a href="#project-status--radical-transparency"><img src="https://img.shields.io/badge/Hardware-0%2F3%20Physically%20Fabricated-F59E0B.svg" alt="Hardware: 0/3 Physically Fabricated"></a>
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/DCO-Signed--off--by-8B5CF6.svg" alt="DCO Required"></a>
</p>

---

**Vajra-Dhīr EDA** is an open-source **Hardware + Software Co-Design IDE** combining deterministic physics verification, craftsman-grade manual CAD, a VS Code + agent hybrid coding environment, and fail-closed AI engineering agents.

> **Engineering Principle:** *LLMs author architectural intent and structured repairs; deterministic compilers, formal SMT solvers (`Z3`), symbolic physics (`SymPy`/`Pint`), and isolated simulation/EM/FEM engines own math, geometry, and signoff. Never let a model grade its own circuit.*

---

## 30-Second Quick Start

```bash
# Windows
launch.bat

# macOS / Linux
./launch.sh

# Self-contained Portable USB / Directory mode
pnpm start:portable   # or create an empty ./portable.flag file

# Strict Airgap / Offline launch (skips network pack checks completely)
node scripts/launch.mjs --offline
```

`launch.mjs` binds strictly to `127.0.0.1:41900–41950` with single-use exchange-code cookie auth and `NDA_AIRGAPPED` egress blocking. See [`docs/guides/01-first-board-30-minutes.md`](docs/guides/01-first-board-30-minutes.md) for a guided walkthrough.

---

## Project Status & Radical Transparency

| Layer | Current Status (`v0.0.9-pre Alpha`) | Verifiable Artifacts |
|---|---|---|
| **Architecture & Roadmap** | **Pre-Alpha · Software Stages 0–9 Complete (`60/62` ledger tasks)** | [`docs/architecture/MASTER_PLAN.md`](docs/architecture/MASTER_PLAN.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| **Canonical `HW-IR` Schema** | **Schema-Verified (`SQLite WAL`, `i64` nm, `UUIDv7`)** | [`crates/vd-hw-ir/schema/v1_baseline.sql`](crates/vd-hw-ir/schema/v1_baseline.sql), [`packages/hw-ir/schema/001_init.sql`](packages/hw-ir/schema/001_init.sql) |
| **Protocols & Security Model** | **Stateless MCP `2026-07-28` + Fail-Closed Role/Lock Guards** | [`schemas/mcp_2026.schema.json`](schemas/mcp_2026.schema.json), [`schemas/mcp-v2-12verbs.json`](schemas/mcp-v2-12verbs.json), [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) |
| **Physical Hardware Status** | **`NOT_FABRICATED_0_OF_3` (Human Signoff Pending)** | [`docs/CLAIMS_REGISTER.md`](docs/CLAIMS_REGISTER.md), [`capabilities.json`](capabilities.json) |
| **License & Attributions** | **`GPL-3.0-or-later`** | [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt), [`docs/LICENSE_EXCEPTIONS.md`](docs/LICENSE_EXCEPTIONS.md) |

### What Works Today vs. Honest Gaps

| Status | Details (`v0.0.9-pre Alpha`) |
| :--- | :--- |
| **Verified Locally** | Rust `vd-types` / `vd-hw-ir` / `vd-cad-geom` / `vd-transcoder` / `vd-merge` / `vd-placer` / `vd-pdn-solver` / `vd-nine-gates` crates; live `kicad-cli 10.0.8` + `FreeRouting 2.6.0` (JDK 25) + isolated `ngspice` + `Typst 0.15.1` pipeline; DuckDB PartVault; pure-TS desktop vertical slice (`shellModel`, 6 live HUD ghosts, IPC-7351/7525 wizard, Monaco LRU-8, `<16 ms` 5k-net Constraint Manager, `Viewport3D` cap & 2D↔3D↔Gerber parity); `cli/vd_cli/` (`321/322 = 99.7%` release parity); Pint/Z3/`pypdfium2` `ee_rules` (`18/18` poisoned boards caught, `0` FP on `5` clean boards); `14/14` EvalOps (`E01–E14`); 6 fab presets + DOE/ECO/SPC/FA + CycloneDX SBOM + `100` blocks / `20` SBC catalogs; headless Chrome Playwright darkroom tests. |
| **Honest Tool Gaps** | Staged `.vd-runtime/py314/Scripts/ato.exe` exits `-1073741795` (`0xC000001D`) on host CPU (reported honestly as `ENGINE_CRASHED`). Optional external Stage 8 binaries (`xyce`, `vacask`, `qucs-s`, `palace`, `openEMS`, `elmer`, `ccx`, `renode`, `verilator`, `yosys`, `sby`, `probe-rs`, `sigrok-cli`, `openocd`, `freecad`, `foamRun`) and `krt`/`kikit`/`ibom`/`2581check`/`wireviz` are not bundled locally and fail closed with `ENGINE_UNAVAILABLE`. |
| **Pending Physical** | **`S10.01` & `S10.02`** (real PCB fabrication & bench bring-up reports) remain strictly `PENDING` (**`NOT_FABRICATED_0_OF_3`**). |

---

## Repository Map

```text
Vajra-Dhir-EDA/
├── crates/               # Canonical Rust workspace crates (vd-types, vd-hw-ir)
├── packages/             # Rust Ring-1 crates, Python verifiers/daemon & TS packages
├── services/vd-host/     # Stateless MCP 2026-07-28, privacy router, real adapters & ee_rules
├── narad/                # Isolated wrapper around unmodified NousResearch/hermes-agent v1.1.2
├── apps/                 # Workstation (React 19), desktop core TS/Tauri, MCP Apps & VS Code ext
├── cli/vd_cli/           # Regenerated live parity CLI (321/322 = 99.7% release parity)
├── registry/fabs/        # 6 fabrication DFM presets (JLCPCB, PCBWay, OSH Park, LionCircuits, PCB Power, Eurocircuits)
├── vault-seed/           # 37 verified seeds + 100 blocks & 20 SBC/SoM templates (CC0-1.0)
├── schemas/              # Canonical JSON Schemas (board, error, command, MCP 2026, vision tile, ticket)
├── parity/               # Tracked UI-to-CLI control parity inventory (0 orphans)
├── .agents/skills/       # 24 EE & Vajra domain skills (SHA-256 pinned TIER_0 governance)
├── skills/               # 3 bespoke CLI-Anything harness skills
├── assets/               # ASCII-named dark/light banners, social preview & multi-OS icons
├── tests/                # unit, integration, real_solvers, e2e_playwright & frozen-oracle fixtures
├── scripts/              # Deterministic 13-gate verify.ps1, hygiene, SPDX, parity & anti-fake checks
└── .github/workflows/    # SHA-pinned CI Hygiene, Spec/Security, 3-OS Matrix & Release workflows
```

## Verification Commands (Offline, \$0 API Cost)

```bash
# 13-gate deterministic verification (Windows / Linux / macOS pwsh)
pwsh -NoProfile -File scripts/verify.ps1

# Deep repository, CI, license, parity & release checks
node scripts/check-actions-lock.mjs
node scripts/check-release-sync.mjs
node scripts/check-spdx-firewall.mjs
python scripts/check_licenses.py
python scripts/check_repo_hygiene.py
python scripts/check_parity.py --release
python scripts/validate-skills.py
python scripts/sync-agent-configs.py --check
python scripts/audit-claims-honesty.py
python scripts/audit-secrets-and-paths.py
node --test apps/desktop/src/*.test.mjs
python -m pytest tests/unit tests/integration -q
```

---

## Contributing & Community

- **Architecture RFCs:** Open an [Architecture RFC](.github/ISSUE_TEMPLATE/rfc_architecture.yml).
- **Bug & Hardware Regression Reports:** Use [Bug Report](.github/ISSUE_TEMPLATE/bug_report.yml) or [Hardware Regression](.github/ISSUE_TEMPLATE/hardware_regression.yml).
- **Contribute:** Read [`CONTRIBUTING.md`](CONTRIBUTING.md) (DCO `git commit -s` required — no CLA).
- **Security:** Report privately per [`SECURITY.md`](SECURITY.md).
- **Code of Conduct:** [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

## License

**GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** — see [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt), and [`docs/LICENSE_EXCEPTIONS.md`](docs/LICENSE_EXCEPTIONS.md).
