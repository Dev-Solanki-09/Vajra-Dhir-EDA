<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/banner-light.svg">
    <img alt="Vajra-Dhīr EDA — Open-Source Autonomous & Manual Hardware/Software Co-Design IDE" src="assets/banner-dark.svg" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-spec-integrity.yml">
    <img src="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-spec-integrity.yml/badge.svg" alt="Spec & Security CI">
  </a>
  <a href="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-cross-platform-matrix.yml">
    <img src="https://github.com/Dev-Solanki-09/Vajra-Dhir-EDA/actions/workflows/ci-cross-platform-matrix.yml/badge.svg" alt="3-OS Qualification Matrix">
  </a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0--only-10B981.svg" alt="License: AGPL-3.0-only"></a>
  <a href="docs/ARCHITECTURE.md"><img src="https://img.shields.io/badge/Status-Pre--Alpha%20·%20Milestone%201%20(v0.0.8)-3B82F6.svg" alt="Pre-Alpha Milestone 1 (v0.0.8)"></a>
  <a href="#project-status--radical-transparency"><img src="https://img.shields.io/badge/Hardware-0%2F3%20Physically%20Fabricated-F59E0B.svg" alt="Hardware: 0/3 Physically Fabricated"></a>
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/DCO-Signed--off--by-8B5CF6.svg" alt="DCO Required"></a>
</p>

---

**Vajra-Dhīr EDA** is an open-source **Hardware + Software Co-Design IDE** combining deterministic physics verification, craftsman-grade manual CAD, a VS Code + Claude Code hybrid coding environment, and fail-closed AI engineering agents.

> **Engineering Principle:** *LLMs author architectural intent and structured repairs; deterministic compilers, formal SMT solvers (`Z3`), symbolic physics (`SymPy`/`Pint`), and isolated simulation/EM/FEM engines own math, geometry, and signoff. Never let a model grade its own circuit.*

---

## 30-Second Portable Quick Start (Zero Global Installs Required)

```bash
# Windows (double-click launch.bat or run in terminal)
launch.bat

# Optional: create OS desktop & Start Menu shortcut (custom icon, no .vbs)
node scripts/create-shortcut.mjs

# macOS (double-click launch.command) / Linux
./launch.sh

# Self-contained Portable USB / Directory mode (all packs, DBs, py314 venv & cache stay in ./.vd-portable/)
pnpm start:portable   # or create an empty ./portable.flag file

# Strict Airgap / Offline launch (skips network pack checks completely)
node scripts/launch.mjs --offline
```

`launch.mjs` isolates a `uv` Python 3.14 virtual environment (`.vd-runtime/py314/` or `.vd-portable/py314/`, requiring `>=3.14,<3.15` per `pyproject.toml`), builds `apps/workstation/dist` only if missing, binds strictly to `127.0.0.1:41900–41950` with single-use exchange-code cookie auth, and opens a Chromium `--app` window (with OS default browser fallback). For container deployment strictly on loopback `127.0.0.1:41900`, run `docker compose -f docker/docker-compose.portable.yml up`.

---

## Project Status & Radical Transparency


| Layer | Current Status | Verifiable Artifacts in This Repo |
|---|---|---|
| **Architecture Overview (`v0.0.8`)** | **Pre-Alpha · Active Schema Development (0/3 Fabricated)** | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| **Canonical `HW-IR` Schema** | **Schema-Verified (`SQLite WAL`)** | [`packages/hw-ir/schema/001_init.sql`](packages/hw-ir/schema/001_init.sql), [`packages/hw-ir/schema/002_manual_perfection.sql`](packages/hw-ir/schema/002_manual_perfection.sql), [`packages/hw-ir/schema/003_pec_ir.sql`](packages/hw-ir/schema/003_pec_ir.sql) |
| **Protocols & Security Model** | **Schema-Validated** | [`schemas/mcp-v2-12verbs.json`](schemas/mcp-v2-12verbs.json), [`schemas/worker_contract.v1.json`](schemas/worker_contract.v1.json), [`schemas/hw-plugin.v1.json`](schemas/hw-plugin.v1.json), [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) |
| **Release Readiness (`v0.0.8`)** | **Software Reference Blueprints (0/3 Physically Fabricated · Human Signoff Pending)** | [`capabilities.json`](capabilities.json), [`docs/FUTURE_VISION.md`](docs/FUTURE_VISION.md), [`docs/CLAIMS_REGISTER.md`](docs/CLAIMS_REGISTER.md) |
| **License & Acknowledgments** | **AGPL-3.0-only** | [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), [`docs/ACKNOWLEDGMENTS.md`](docs/ACKNOWLEDGMENTS.md), [`docs/LICENSE_EXCEPTIONS.md`](docs/LICENSE_EXCEPTIONS.md) |

### What Works Today vs. Roadmap ([`capabilities.json`](capabilities.json))

| Status | Verified Capabilities (`v0.0.8`) | Source / Truth Reference |
| :--- | :--- | :--- |
| **Works Now** | Deterministic SQLite `i64` nm database + fail-closed human placement locks, plain-text `vajra.toml` + `locks.toml` git truth, `Z3` pinmux & `SymPy`/`Pint` physics audits, `UNKNOWN != SAFE` evidence gating, IEC/IPC/BIS slot-creepage calculator, circuit-graph SPICE compiler + `ngspice`/WASM worker, encrypted `scrypt`+AES-GCM vault, independent child-process auditor, `vajra-bench` Suites A–E qualification, and 5-repo verified bootstrapper. | [`docs/SAFETY_CODE_WALKTHROUGH.md`](docs/SAFETY_CODE_WALKTHROUGH.md), [`capabilities.json`](capabilities.json) |
| **Partial** | Lossless KiCad 10 `.kicad_sch` / `.kicad_pcb` sync works offline (live NNG socket requires KiCad 10+); Rust SA placer works offline (autorouting requires native `KiCadRoutingTools`); Hermes agent offline planner works locally (cloud models opt-in BYOK); Tauri v2 desktop wrapper builds in CI/online environments. | [`packages/vd-daemon/src/router_worker.py`](packages/vd-daemon/src/router_worker.py), [`apps/tauri-shell`](apps/tauri-shell) |
| **Experimental** | Mixed-signal MCU + SPICE co-simulation (`cosim_engine`), WebGL2 3D PCB preview & parametric enclosure extrusion (`CadQuery` external). | [`packages/vd-daemon/src/cosim_engine.py`](packages/vd-daemon/src/cosim_engine.py) |
| **Future** | Full-wave EM/FEM field solvers (`openEMS`, `Palace`, `ElmerFEM`), open silicon/ASIC tapeout packs (`LibreLane`), and physically fabricated bench validation (`0/3` fabricated today). | [`docs/FUTURE_VISION.md`](docs/FUTURE_VISION.md) |

---

## Why Build This? (The 5 Structural Failures in Current AI Hardware Tools)

1. **Silent Datasheet Hallucinations:** LLMs blur pinouts across IC variants and ignore MLCC DC-bias collapse or silicon errata.  
   → **Vajra-Dhīr Fix:** Zero-trust local `datasheet-lens` PDF cropper (SHA-256 + 300-dpi bounding boxes) verified by a **Dual-Context Isolated Auditor** (`Square-Harness` pattern) plus a DuckDB non-linear Component Knowledge Graph.
2. **Broken Manual + AI Co-Editing:** Auto-routers and AI edits silently overwrite human placement and copper pours.  
   → **Vajra-Dhīr Fix:** One canonical SQLite WAL `HW-IR` (`i64` integer nanometers, immutable UUIDv7), kernel-level `KERNEL_LOCK_VIOLATION` SQLite triggers protecting `locked=1` human edits, and a UUID 3-way Git merge driver (`hw-merge`) with rotated-courtyard collision detection.
3. **Hardware–Firmware Disconnect:** Swapping a GPIO pin to untangle PCB routing silently breaks embedded firmware.  
   → **Vajra-Dhīr Fix:** Bidirectional pin-to-firmware co-sync (`board_pins.h` / Zephyr `.dts` / Rust `embassy` HAL) compiled and verified inside `Renode` + `ngspice` before fabrication, inside one hybrid Monaco + ACP (`vd-agent` / Claude Code / Codex / Ollama) IDE.
4. **Heavy GPU / Cloud Lock-In & License Traps:** Proprietary SaaS tools lock up NDA IP.
   → **Vajra-Dhīr Fix:** **Core Workstation** runs locally on CPU-only laptops (WebGPU with automatic WebGL2 fallback, zero Docker required, unified `AGPL-3.0-only`); `NDA_AIRGAPPED` hard-blocks outbound agent egress; external Ring-2 solvers require zero-egress OCI containers (`--network=none`; `gVisor` on Linux when configured, VM-backed OCI on Windows/macOS, failing closed with `ERR_UNSUPPORTED_RING2_ISOLATION` if unavailable).
5. **Toy Manual Editors:** Engineers refuse tools that can't handle real layout craft.  
   → **Vajra-Dhīr Fix:** Hardware-accelerated WebGPU/WebGL2 + Rust/WASM geometry engine (`rstar`, `i_overlay`, `iTriangle`, `cavalier_contours`; optional CSG planned via `Apache-2.0` `manifold3d`) + 3-Channel KiCad 10 bridge (`.kicad_sch` S-expr + optional live NNG IPC + headless `kicad-cli`).

---

### The 9-Gate Fail-Closed Pipeline
`G1 Spec Lock` → `G2 Open-CUBO + Z3/SymPy/Footguns` → `G3 Isolated Datasheet Auditor` → `G4 Virtual Lab & Firmware Twin` → `G5 Multi-Candidate Place & Route (Pareto)` → `G6 Multi-Physics Signoff Loop` → `G7 Deep DFM/DFA/IPC-2221/MCAD/DFT` → **`G8 Mandatory Human Cryptographic Release Signoff`** → `G9 Post-Silicon Bench HIL & Offline Harness²`

## Repository Map

```text
vajra-dhir-eda/
├── docs/                                   # Architecture, Security, Verification, Offline User Guides & FAQ
├── assets/                                 # Dark/Light Banners & Multi-OS App Icons (.svg/.ico/.icns/.png)
├── schemas/                                # MCP v2 12-verb, WorkerContract & Plugin JSON Schemas
├── packages/
│   ├── hw-ir/                              # Canonical SQLite WAL Kernel, UUIDv7, i64 nm, Lock Triggers
│   ├── hw-merge/                           # 3-Way Semantic Merge Driver for *.vd-ir.jsonl
│   ├── hw-dlp/                             # DLP Firewall, Secret Sanitizer, NDA Airgap Broker
│   ├── wasm-sandbox/                       # Wasmtime 51 Component Model Sandbox (Code Mode)
│   ├── cad-geom/                           # High-precision R-Tree spatial index & differential pairs
│   ├── placement-router/                   # Multi-threaded Rayon Simulated Annealing Placer
│   ├── cad-transcoder/                     # KiCad 10 3-Channel IPC Bridge & 5s Echo Suppression
│   ├── crossprobe-bus/                     # Sub-millisecond CrossProbeBus (IPC & UI)
│   ├── mcp-gateway/                        # Harness MCP v2 Gateway (12 Typed EDA Verbs)
│   ├── component-kg/                       # MLCC DC-Bias Derating, Inductor Saturation & Datasheet KG
│   ├── open-cubo/                          # Parametric Block Synthesizer (Buck, LDO, USB-PD, ESD)
│   ├── symbolic-verifier/                  # 25 EE Footguns (FG-01..25) & Symbolic Pinmux Constraint Solver
│   ├── narad-core/                         # Narad Agent 0.0.1 (Memory, Skills, ICM, Subagents, Worktrees)
│   ├── vd-board-packs/                     # 7-Layer .vd-board/ SBC Digital Twins & Bare-Pad Validator
│   ├── nine-gates/                         # Fail-Closed 9-Gate Hardware Signoff State Machine
│   ├── eco-engine/                         # Geographical RefDes Re-Annotation & Staging Tray ECO
│   ├── sim-compat/                         # Vendor SPICE Compat, AST Transpiler & Encrypted Model Shield
│   ├── cam-pnp/                            # IPC-7525B Stencil Aperture DFM & Pick-and-Place Feeder Opt
│   ├── pdn-solver/                         # 2.5D DC Power Integrity, IR-Drop & IPC-2152 Thermal PDN Solver
│   ├── pcb-diff/                           # Pure-MIT Visual Layer-by-Layer PCB Diff & ECO Visualizer
│   ├── wire-harness/                       # Pure-MIT Declarative Cable & Wire Harness Compiler
│   ├── panelizer/                          # Pure-MIT Automated PCB Panelization & Perforation Generator
│   ├── constraint-mgr/                     # Netclass Width/Clearance, Diff-Pair Skew & Delay Bounds (`i64` nm)
│   ├── bom-analytics/                      # Assembly Variants (DNP), Extended Feeder Fee & Risk Scorer
│   ├── silicon-pack/                       # Future/Experimental LibreLane Pack-2C Contract & C2P2B Bridge
│   ├── standards-engine/                   # IEC 62368-1 / IEC 60664-1 / BIS-IS Clearance & Slot Creepage
│   ├── vajra-bench/                        # Offline 5-Suite Qualification Benchmark Harness (Suites A–E)
│   ├── collab/                             # Yjs CRDT Projection w/ Fail-Closed Peer Locks & `hw.lock` Digest
│   ├── vd-daemon/                          # Local Loopback Python Daemon (127.0.0.1:41900), Live MCP v2 & ACP Broker
│   ├── worker-sdk/                         # Ring 2 Stateless WorkerContract Interface & Isolation Gate
│   ├── cli/                                # Unified `vd` Developer Command Line Tool
│   └── ui-apps/                            # Portable MCP UI (Waveform & Interactive Lenses)
├── apps/
│   ├── workstation/                        # Canonical Silicon Darkroom Studio & Narad Mode B (React 19, Dockview MIT, WebGL2/Canvas2D)
│   ├── tauri-shell/                        # Tauri v2 Desktop Wrapper (HttpOnly bootstrap + process-tree teardown)
│   ├── mcp-apps-ui/                        # MCP Apps Interactive UI Shell
│   └── vscode-extension/                   # VS Code Companion Extension
├── scripts/                                # 83-Gate Classified Verification & Playwright E2E Harnesses
└── .github/workflows/                      # Automated DDL, Schema, DCO & License Firewall CI
```

### Quick Verification Commands (100% Offline, $0 API Cost)

```bash
# 1. Dependency lock & SPDX license firewall
node scripts/check-spdx-firewall.mjs
cargo metadata --locked --format-version 1 > /dev/null

# 2. Full 7-suite Truth Gate & 16-gate Playwright + daemon signoff
python scripts/verify-truth.py
python scripts/test-dual-mode-narad-complete.py

# 3. Quick start after cloning or downloading ZIP (installs deps, builds workstation UI, starts loopback daemon on 127.0.0.1:41900)
pnpm studio

# 4. Optional: sync external open-source upstream reference projects into vendor/ and workers/sources/
pnpm setup:projects
```

---

## Get Involved (Contributors & Reviewers Wanted)

We welcome **Rust systems engineers, mixed-signal PCB designers, KiCad/atopile power users, WebGPU/React graphics builders, and formal-verification/security researchers**:

- **Critique the Architecture:** Open an [Architecture RFC](../../issues/new?template=rfc_architecture.yml) or join [GitHub Discussions](../../discussions).
- **Contribute an Open-CUBO Block:** Propose a silicon-verified sub-circuit via an [Open-CUBO Proposal](../../issues/new?template=open_cubo_proposal.yml).
- **Pick a Milestone 1 Task:** Read [`CONTRIBUTING.md`](CONTRIBUTING.md) (all commits require DCO `git commit -s` — no CLA required).

---

## License & Isolation Policy

- **Repository License:** GNU Affero General Public License v3.0 (`AGPL-3.0-only`, see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE)).
- **External Open-Source Engines:** Open-source engines (`KiCad`, `openEMS`, `ElmerFEM`, `CalculiX`, `PyMuPDF`, `KiBot`, `QEMU`, `iverilog`, `PICSimLab`, `OpenModelica`, `surfer`, `IIC-OSIC-TOOLS`, etc.) integrate via the cleanest technical boundary (in-process Python/Rust/WASM or isolated OS subprocess/container when crash/guest isolation is beneficial). Optional ABI-pinned CAD/compiler wheels (`cadquery-ocp`, `build123d`, `atopile`, `kicode`) run in a secondary `.vd-runtime/py312-cad/` venv alongside the core `.vd-runtime/py314/` (`>=3.14,<3.15`) environment.
