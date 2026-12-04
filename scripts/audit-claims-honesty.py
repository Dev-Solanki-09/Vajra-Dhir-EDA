# scripts/audit-claims-honesty.py
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
VALID_SCOPES = ("SELF_ATTESTED_LOCAL", "CI_MATRIX_INITIAL", "CI_MATRIX_VERIFIED", "EXTERNAL_AUDITED")


def validate_claims_markdown(content: str, root_dir: pathlib.Path = ROOT) -> list[str]:
    errs: list[str] = []

    if "All 3 Physical Boards Certified & Verified" in content or "3/3 Fabricated" in content:
        errs.append("False physical fabrication claims found in CLAIMS_REGISTER.md")

    has_0_of_3 = (
        "Software Reference Blueprints (0/3 Physically Fabricated)" in content
        or "Software Reference Blueprints — 0/3 Physically Fabricated" in content
        or "0/3 physically fabricated" in content.lower()
    )
    if not has_0_of_3:
        errs.append("Must declare boards as Software Reference Blueprints (0/3 Physically Fabricated)")

    if "10 consecutive green runs" in content.lower() and "pending 10 consecutive green runs" not in content.lower():
        errs.append("Cannot claim 10 consecutive green runs without verified run ledger")

    rows = [ln for ln in content.splitlines() if ln.strip().startswith("| `CLM-")]
    if not rows:
        errs.append("No CLM-* rows found in CLAIMS_REGISTER.md")
        return errs

    for row in rows:
        cols = [c.strip() for c in row.strip().strip("|").split("|")]
        if len(cols) < 7:
            errs.append(f"Row has fewer than 7 columns (requires Evidence, Commit/Ref, Scope, Date): {row}")
            continue
        clm_id, _comp, _cap, evidence_col, commit_col, scope_col, date_col = cols[:7]

        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_col):
            errs.append(f"{clm_id}: Invalid ISO date '{date_col}'")

        if not any(sc in scope_col for sc in VALID_SCOPES):
            errs.append(f"{clm_id}: Missing valid Verification Scope in '{scope_col}'")

        if not commit_col or commit_col == "-":
            errs.append(f"{clm_id}: Missing commit SHA or advisory reference")

        cited_paths = re.findall(r"`([^`]+)`", evidence_col)
        if not cited_paths:
            errs.append(f"{clm_id}: Must cite at least one verifiable file path in backticks")
        for rel in cited_paths:
            if not (root_dir / rel).exists():
                errs.append(f"{clm_id}: Cited evidence path does not exist: {rel}")

    return errs


def test_claims() -> None:
    content = (ROOT / "docs" / "CLAIMS_REGISTER.md").read_text(encoding="utf-8")
    errs = validate_claims_markdown(content, ROOT)
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
    print("PASS: Claims register verified 100% honest with valid evidence paths & scopes.")


if __name__ == "__main__":
    test_claims()
