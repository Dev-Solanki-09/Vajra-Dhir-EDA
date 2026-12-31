# Architecture Decision Record 0004 — Unified Licensing (`GPL-3.0-or-later` Proposed)

- **Status:** Proposed — Pending Explicit Owner Sign-Off (`Q4`)
- **Date:** 2026-12-31
- **Context:** Repository currently ships under `AGPL-3.0-only` (`LICENSE`, `Cargo.toml`, `package.json`). Git history (`git shortlog -sn --all`) shows `266` commits by `Vajra-Dhir-EDA` and `1` deletion-only commit (`da123b3`) by `Dev-Solanki-09`.
- **Proposal:** Upon explicit owner confirmation (`Q4`), unify repository license to `GPL-3.0-or-later`, replace heavy firewall scripts with lightweight `scripts/check_licenses.py`, and run `GPL-2.0-only` (`CalculiX`) or optional `AGPL-3.0` (`PyMuPDF`/`FYPA`) strictly as external CLI subprocesses.
- **Current State:** `LICENSE`, `Cargo.toml`, `package.json`, and `scripts/check-spdx-firewall.mjs` remain `AGPL-3.0-only` until `Q4` is explicitly approved.
