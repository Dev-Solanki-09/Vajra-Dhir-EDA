# INVARIANTS.md — Vajra-Dhīr EDA Hard Constraints

Derived from [docs/architecture/MASTER_PLAN.md](docs/architecture/MASTER_PLAN.md), [AGENTS.md](AGENTS.md), [Cargo.toml](Cargo.toml), [package.json](package.json), [pyproject.toml](pyproject.toml), [rust-toolchain.toml](rust-toolchain.toml), and [scripts/hooks/vd-guard.sh](scripts/hooks/vd-guard.sh).

## 1. Deterministic Geometry & Identifiers
- Store all PCB/IC planar coordinates as signed `i64` nanometers (`1 mm = 1_000_000 nm`) and angles as signed `i32` millidegrees (`0..360000`).
- Identify hardware entities with immutable UUIDv7 strings (`uuid = "1.16"` with `v7`); never store board geometry as floats in SQLite or JSONL logs.

## 2. Fail-Closed Human Locks
- Every Hardware IR SQLite mutation MUST declare `_tx_actor_ctx` inside its transaction (`packages/hw-ir/schema/001_init.sql`, `crates/vd-hw-ir/schema/v1_baseline.sql`).
- Automated agents, CRDT peers, and compilers MUST NEVER mutate rows marked `locked = 1` (`KERNEL_LOCK_VIOLATION`).

## 3. License & Artifact Isolation
- Monorepo packages (`crates/*`, `packages/*`, `services/*`, `narad/*`, `cli/*`, `apps/*`) are licensed under `GPL-3.0-or-later` (see [LICENSE](LICENSE)) and third-party dependencies MUST pass `python scripts/check_licenses.py` and `node scripts/check-spdx-firewall.mjs` (no non-free/incompatible licenses like `CC-BY-NC-4.0`, `SSPL-1.0`), with runtime exceptions documented in [docs/LICENSE_EXCEPTIONS.md](docs/LICENSE_EXCEPTIONS.md).
- Never commit proprietary ML weights or `.pdf` files outside `docs/public-examples/`.

## 4. Toolchain, CVE & Security Floors
- Toolchain floors: `wasmtime >= 51.0.0`, `react >= 19.3.1`, `inventree >= 1.8.0`, `node >= 24.0.0` (CI runs `26.13.1` LTS), `typescript == 7.0.2`, Rust `1.100.0`, Python `>=3.14,<3.15` (`uv.lock`).
- Zero leaked secrets or personal host paths (`python scripts/audit-secrets-and-paths.py`).
- Loopback-only local services (`127.0.0.1`) and `network_mode: "none"` for external solver workers; single-source pricing in `budget.json`.
- Never use `eval()`, `new Function()`, `subprocess.*(..., shell=True)`, bare `except: pass` (enforced by `.ast-grep/rules/`), or `.unwrap()` in Ring 1 Rust library crates (`scripts/hooks/vd-guard.sh`).

## 5. Verification & Truthfulness
- Keep Ring 1 tests 100% offline with zero paid APIs or external credentials.
- Maintain **Windows (`x64`) + Linux (`x86_64`/`arm64`) + macOS (`arm64`/`x86_64`)** portability: zero hardcoded drive letters, `.exe`-only assumptions, or CUDA-only local LLM assumptions (see [docs/architecture/MASTER_PLAN.md](docs/architecture/MASTER_PLAN.md)).
- Never claim physical board fabrication without bench verification reports (`NOT_FABRICATED_0_OF_3` in [docs/CLAIMS_REGISTER.md](docs/CLAIMS_REGISTER.md)).
- Sign commits with DCO (`git commit -s`) and pass `pwsh/powershell -File scripts/verify.ps1` before closing any task.
