# Architecture Decision Record 0004 — Unified Licensing (`GPL-3.0-or-later` Proposed)

- **Status:** Accepted (`Q4` Approved by Owner on 2026-12-31)
- **Date:** 2026-12-31
- **Context:** Repository previously shipped under `AGPL-3.0-only`. Git history (`git shortlog -sn --all`) shows `266` commits by `Vajra-Dhir-EDA` and `1` deletion-only commit (`da123b3`) by `Dev-Solanki-09`.
- **Decision:** Unify repository license to **`GPL-3.0-or-later`** (verbatim FSF GPLv3 text in `LICENSE`), maintain lightweight `scripts/check_licenses.py`, and run `GPL-2.0-only` (`CalculiX`) or optional `AGPL-3.0` (`PyMuPDF`/`FYPA`) strictly as external CLI subprocesses.
- **Current State:** Applied across `LICENSE`, `Cargo.toml`, `package.json`, `pyproject.toml`, `THIRD_PARTY_NOTICES.txt`, `AGENTS.md`, `CLAUDE.md`, and `INVARIANTS.md`.
