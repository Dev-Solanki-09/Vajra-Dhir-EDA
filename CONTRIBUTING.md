# Contributing to Vajra-Dhīr EDA

Thank you for contributing to an open, deterministic hardware and software co-design IDE.

## Core Contributing Standards
1. **Developer Certificate of Origin (DCO):** All commits must include a `Signed-off-by:` trailer (`git commit -s`). No CLA is required.
2. **Review the Specifications:** Read [`AGENTS.md`](AGENTS.md), [`INVARIANTS.md`](INVARIANTS.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md), and [`docs/VERIFICATION.md`](docs/VERIFICATION.md) before submitting structural changes.
3. **License Compliance (`GPL-3.0-or-later`):** Monorepo code is licensed under `GPL-3.0-or-later` ([`LICENSE`](LICENSE)). Third-party dependencies must pass `python scripts/check_licenses.py` and `node scripts/check-spdx-firewall.mjs` (no `CC-BY-NC`, `SSPL-1.0`, or proprietary weights). Runtime exceptions are documented in [`docs/LICENSE_EXCEPTIONS.md`](docs/LICENSE_EXCEPTIONS.md).
4. **Deterministic Offline Tests & Zero Fakes:** All core tests must run offline with zero paid API keys, zero `pytest.skip()` fakes, zero `MagicMock` substitutes for real solvers, zero bare `except: pass`, zero `Math.random()` for IDs/logic, zero `.innerHTML`, and zero non-test `.unwrap()` in Ring 1 Rust crates.
5. **Factual Engineering Claims:** Never alter `human_signoff: PENDING` or mark unfabricated reference boards as physically fabricated without real bench verification reports (`NOT_FABRICATED_0_OF_3` in [`docs/CLAIMS_REGISTER.md`](docs/CLAIMS_REGISTER.md)).

## RFC Workflow
Any change to `HW-IR` SQLite schemas (`crates/vd-hw-ir/schema/`, `packages/hw-ir/schema/`), the stateless MCP `2026-07-28` contract (`schemas/mcp_2026.schema.json`, `schemas/mcp-v2-12verbs.json`), `WorkerContract` (`schemas/worker_contract.v1.json`), or solver isolation boundaries requires an Architecture RFC:
1. Open an issue using the [Architecture RFC template](.github/ISSUE_TEMPLATE/rfc_architecture.yml).
2. Document the concrete failure mode, schema diff, and offline verification plan.
3. Obtain maintainer review before opening the implementation PR.

## Local Verification Commands
Run these checks locally before opening a pull request:
```bash
# Deterministic 13-gate verification (Windows PowerShell / cross-OS pwsh)
pwsh -NoProfile -File scripts/verify.ps1

# Individual hygiene, parity, license & security checks
node scripts/check-actions-lock.mjs
node scripts/check-release-sync.mjs
node scripts/check-spdx-firewall.mjs
python scripts/check_licenses.py
python scripts/check_repo_hygiene.py
python scripts/check_parity.py --release
python scripts/validate-skills.py
python scripts/sync-agent-configs.py --check
python scripts/audit-secrets-and-paths.py
python scripts/audit-claims-honesty.py
python scripts/check-links.py
python scripts/audit_no_fakes.py
```
