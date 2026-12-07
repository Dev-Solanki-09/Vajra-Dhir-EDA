# Verification Guide — Vajra-Dhīr EDA (`v0.0.8`)

> **Physical Hardware Status:** `0/3 Physically Fabricated` (`NOT_FABRICATED_0_OF_3`). Reference boards in `designs/` are software-verified blueprints pending factory fabrication and bench testing.

## Local Offline Checks

Run checks sequentially for low-memory environments:

```bash
# 1. Release sync, dependency firewall, repo size, secrets, and link hygiene
node scripts/check-release-sync.mjs
node scripts/check-spdx-firewall.mjs
node scripts/check-actions-lock.mjs
node scripts/test-g8-lockfile-spdx.mjs
node scripts/check-repo-size.mjs
python scripts/audit-secrets-and-paths.py
python scripts/check-links.py

# 2. Rust workspace lock check (and tests where C++/MSVC linker is present)
cargo metadata --locked --format-version 1
cargo test --workspace

# 3. Frontend builds & Node/TS packages
pnpm install --offline --frozen-lockfile
pnpm test
pnpm --filter @vajradhir/workstation build

# 4. Python solver, daemon & full qualification harnesses (Python 3.14 / uv.lock)
uv lock --check
python -m pytest packages -q
python scripts/test-full-qualification.py
python scripts/test-live-mcp-harness-plugins.py
node scripts/launch.mjs --headless-check
node scripts/verify-all.mjs
python scripts/test-g6d-e2e-golden-journeys.py

# 5. Stage 1-6 subsystem E2E checks
node scripts/test-cross-integration-e2e.mjs
node scripts/test-canvas-ergonomics-e2e.mjs
node scripts/test-verifier-and-lab-e2e.mjs
node scripts/test-hermes-agent-byok-e2e.mjs
node scripts/test-product-polish-e2e.mjs
node scripts/test-final-torture-gate.mjs
```

## Toolchain Notes

- Rust toolchain pinned at `1.100.0` in `rust-toolchain.toml` (with `wasmtime 51.0.0` in `Cargo.lock`).
- Python workspace pins `requires-python = ">=3.14,<3.15"` in `pyproject.toml` and frozen dependencies in `uv.lock`.
- GitHub Actions runs 3-OS CI (`ubuntu-24.04`, `macos-latest`, `windows-latest`) in `.github/workflows/ci-cross-platform-matrix.yml` alongside `Spec & Security CI`. On minimal Windows hosts lacking MSVC `link.exe`, `cargo metadata --locked` validates workspace dependency resolution while compiled Rust binary execution runs in CI or with Visual Studio C++ Build Tools installed.
