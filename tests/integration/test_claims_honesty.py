import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("audit_claims_honesty", ROOT / "scripts" / "audit-claims-honesty.py")
assert _spec and _spec.loader
audit_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit_mod)


def test_real_claims_register_passes() -> None:
    content = (ROOT / "docs" / "CLAIMS_REGISTER.md").read_text(encoding="utf-8")
    errs = audit_mod.validate_claims_markdown(content, ROOT)
    assert errs == [], f"Expected zero errors, got {errs}"


def test_fake_missing_evidence_fails() -> None:
    bad = """# Claims Register
> Software Reference Blueprints (0/3 Physically Fabricated)
| Claim ID | Component | Verified Capability | Evidence Artifact(s) | Commit / Advisory Reference | Verification Scope | Date |
|---|---|---|---|---|---|---|
| `CLM-999` | Fake | Fake capability | `scripts/does-not-exist.py` | `deadbeef` | `CI_MATRIX_INITIAL` | 2026-11-28 |
"""
    errs = audit_mod.validate_claims_markdown(bad, ROOT)
    assert any("does not exist" in e for e in errs), f"Expected missing-evidence failure, got {errs}"


def test_fake_3_of_3_fabricated_fails() -> None:
    bad = """# Claims Register
> 3/3 Fabricated
| Claim ID | Component | Verified Capability | Evidence Artifact(s) | Commit / Advisory Reference | Verification Scope | Date |
|---|---|---|---|---|---|---|
| `CLM-999` | Fake | Fake capability | `Cargo.lock` | `deadbeef` | `SELF_ATTESTED_LOCAL` | 2026-11-28 |
"""
    errs = audit_mod.validate_claims_markdown(bad, ROOT)
    assert any("False physical fabrication" in e for e in errs), f"Expected fabrication claim failure, got {errs}"
