"""Strict, zero-mock S9.04 release honesty, ledger completeness & zero-fake meta-test."""

from __future__ import annotations

import ast
import json
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

STAGE6_TO_9_TESTS = [
    "apps/desktop/src/shell.test.mjs",
    "apps/desktop/src/s602_deep.test.mjs",
    "apps/desktop/src/s603_deep.test.mjs",
    "tests/integration/test_ipc7351_math.py",
    "tests/e2e_playwright/test_s602_editors_hud.py",
    "tests/integration/test_coord_parity_2d_3d_gerber.py",
    "tests/e2e_playwright/test_viewport3d_crossprobe.py",
    "tests/integration/test_vd_cli_parity.py",
    "tests/real_solvers/test_atopile_adapter.py",
    "tests/unit/test_ee_rules_electrical.py",
    "tests/unit/test_ee_rules_thermal_emc.py",
    "tests/integration/test_poison_boards_18.py",
    "tests/real_solvers/test_krt_and_freerouting.py",
    "tests/real_solvers/test_circuit_rf_solvers.py",
    "tests/real_solvers/test_pi_solvers.py",
    "tests/real_solvers/test_em_solvers.py",
    "tests/real_solvers/test_channel_si.py",
    "tests/real_solvers/test_mcad_idx.py",
    "tests/real_solvers/test_thermal_vib.py",
    "tests/real_solvers/test_openfoam_cfd.py",
    "tests/real_solvers/test_renode_verilator.py",
    "tests/integration/test_hil_and_testjig.py",
    "tests/real_solvers/test_fab_pack_presets.py",
    "tests/integration/test_npi_doe_eco.py",
    "tests/real_solvers/test_compliance_pdfs.py",
    "tests/integration/test_vault_blocks_100.py",
    "tests/integration/test_evalops_14.py",
    "tests/e2e_playwright/test_darkroom_21_states.py",
]


def test_v009_manifest_sync_and_honest_hardware_status() -> None:
    ver = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert ver == "0.0.9"
    assert json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["version"] == "0.0.9"
    assert re.search(r'(?m)^version\s*=\s*"0\.0\.9"$', (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8"))
    assert re.search(r'(?m)^version\s*=\s*"0\.0\.9"$', (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [0.0.9]" in changelog and "NOT_FABRICATED_0_OF_3" in changelog

    # Claims register MUST NOT fabricate physical board completion
    claims = (REPO_ROOT / "docs" / "CLAIMS_REGISTER.md").read_text(encoding="utf-8")
    assert "NOT_FABRICATED_0_OF_3" in claims
    assert "BENCH_EVT_VERIFIED" not in claims

    # Ledger: ALL software tasks S0..S9 (60/62) DONE; physical S10.01 & S10.02 strictly PENDING!
    ledger = json.loads((REPO_ROOT / ".vajra-dev" / "LEDGER.json").read_text(encoding="utf-8"))
    tasks = ledger["tasks"]
    assert len(tasks) == 62
    pending = [t["id"] for t in tasks if t["status"] != "DONE"]
    assert pending == ["S10.01", "S10.02"], f"Unexpected non-DONE tasks: {pending}"


def test_ast_zero_fake_audit_across_all_stage6_to_9_tests() -> None:
    banned_re = re.compile(
        r"pytest\.mark\.skip|pytest\.skip\s*\(|pytest\.mark\.xfail|unittest\.mock|MagicMock|monkeypatch|\bnode:vm\b|\.innerHTML\s*=|\bMath\.random\s*\("
    )
    for rel in STAGE6_TO_9_TESTS:
        p = REPO_ROOT / rel
        assert p.is_file(), f"Missing Stage 6-9 test file: {rel}"
        text = p.read_text(encoding="utf-8")
        hit = banned_re.search(text)
        assert hit is None, f"Forbidden fake/mock/skip pattern {hit.group(0)!r} found in {rel}"

        if rel.endswith(".py"):
            tree = ast.parse(text, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert) and isinstance(node.test, ast.Constant) and node.test.value is True:
                    raise AssertionError(f"Trivial 'assert True' found in {rel}:{node.lineno}")


def test_release_governance_cli_gates_all_exit_zero() -> None:
    for argv in (
        [sys.executable, "scripts/verify_task.py", "--self-test"],
        [sys.executable, "scripts/check_repo_hygiene.py"],
        [sys.executable, "scripts/check_licenses.py"],
        [sys.executable, "scripts/check_parity.py", "--release"],
        [sys.executable, "scripts/audit_no_fakes.py"],
        ["node", "scripts/check-release-sync.mjs"],
    ):
        proc = subprocess.run(argv, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"Gate failed: {' '.join(argv)}\n{proc.stdout}\n{proc.stderr}"
