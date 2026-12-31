"""Strict, zero-mock GitHub repository professionalism, CI hygiene & governance integrity suite."""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"


def test_all_github_workflows_parse_valid_yaml_and_have_permissions() -> None:
    ymls = sorted(WORKFLOWS_DIR.glob("*.yml"))
    assert len(ymls) >= 6, f"Expected >= 6 workflows, found {len(ymls)}"
    for yf in ymls:
        doc = yaml.safe_load(yf.read_text(encoding="utf-8"))
        assert isinstance(doc, dict), f"{yf.name}: workflow must parse as a YAML mapping"
        assert "permissions" in doc and isinstance(doc["permissions"], dict), f"{yf.name}: missing explicit permissions block"
        assert "jobs" in doc and len(doc["jobs"]) >= 1, f"{yf.name}: missing jobs"
        # Ensure zero unpinned echo placeholders in release workflows
        raw = yf.read_text(encoding="utf-8")
        assert "placeholder pending" not in raw.lower(), f"{yf.name}: contains fake placeholder step"


def test_github_owner_and_license_unification_across_docs_and_assets() -> None:
    # Real owner handle check
    codeowners = (REPO_ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert "@Vajra-Dhir-EDA/" not in codeowners
    assert "@Dev-Solanki-09" in codeowners

    funding = (REPO_ROOT / ".github" / "FUNDING.yml").read_text(encoding="utf-8")
    assert "Dev-Solanki-09" in funding

    # License unification: zero stale AGPL-3.0-only claims in public-facing docs/SVGs
    for rel in (
        "README.md",
        "NOTICE",
        "CONTRIBUTING.md",
        "AGENTS.md",
        "CLAUDE.md",
        "INVARIANTS.md",
        "docs/RELEASE_NOTES.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
        "assets/banner-dark.svg",
        "assets/banner-light.svg",
        "assets/social-preview.svg",
    ):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "AGPL-3.0-only" not in txt, f"Stale AGPL-3.0-only found in {rel}"
        assert "GPL-3.0-or-later" in txt, f"Missing canonical GPL-3.0-or-later in {rel}"

    # Zero stale version / Apache-only branding inside SVG assets
    for svg_name in ("banner-dark.svg", "banner-light.svg", "social-preview.svg"):
        txt = (REPO_ROOT / "assets" / svg_name).read_text(encoding="utf-8")
        assert "Apache-2.0 / MIT Ring 1" not in txt and "Ring 1 Apache-2.0" not in txt, f"Stale license pill in {svg_name}"
        assert "v0.0.2" not in txt, f"Stale version in {svg_name}"

    # All asset filenames strictly ASCII
    for p in (REPO_ROOT / "assets").rglob("*"):
        if p.is_file():
            assert p.name.isascii(), f"Non-ASCII filename in assets/: {p.name!r}"


def test_all_skills_have_valid_yaml_frontmatter() -> None:
    skill_files = sorted(list((REPO_ROOT / ".agents" / "skills").glob("*/SKILL.md")) + list((REPO_ROOT / "skills").glob("*/SKILL.md")))
    assert len(skill_files) == 27, f"Expected 24 .agents/skills + 3 skills/ = 27 SKILL.md files, got {len(skill_files)}"
    for sf in skill_files:
        txt = sf.read_text(encoding="utf-8")
        m = re.match(r"^---\r?\n(.*?)\r?\n---", txt, re.DOTALL)
        assert m is not None, f"Missing YAML frontmatter in {sf.relative_to(REPO_ROOT)}"
        fm = yaml.safe_load(m.group(1))
        assert isinstance(fm, dict) and fm.get("name") and fm.get("description"), f"Incomplete frontmatter in {sf}"


def test_no_tracked_build_junk_or_personal_tool_configs() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout.splitlines()
    for rel in tracked:
        assert ".egg-info/" not in rel, f"Tracked egg-info build junk: {rel}"
        assert rel not in {".agents/rules/graphify.md", ".agents/workflows/graphify.md"}, f"Personal tool config tracked: {rel}"
        assert not rel.endswith((".pyc", ".tmp", ".bak", ".log")), f"Tracked temp/cache file: {rel}"
        if rel.startswith("assets/"):
            assert pathlib.PurePosixPath(rel).name.isascii(), f"Non-ASCII tracked asset: {rel}"


def test_audit_no_fakes_supports_base_and_rejects_bad_ref() -> None:
    bad = subprocess.run(
        [sys.executable, "scripts/audit_no_fakes.py", "--base", "definitely-not-a-real-git-ref-xyz"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2, f"Expected exit 2 on invalid --base ref, got {bad.returncode}: {bad.stdout}"


def test_all_ci_hygiene_validators_pass_live() -> None:
    cmds = [
        ["node", "scripts/check-actions-lock.mjs"],
        ["node", "scripts/check-release-sync.mjs"],
        ["node", "scripts/check-spdx-firewall.mjs"],
        ["node", "scripts/check-agpl3-compat.mjs"],
        [sys.executable, "scripts/check_licenses.py"],
        [sys.executable, "scripts/check_repo_hygiene.py"],
        [sys.executable, "scripts/check_parity.py", "--release"],
        [sys.executable, "scripts/validate-skills.py"],
        [sys.executable, "scripts/sync-agent-configs.py", "--check"],
        [sys.executable, "scripts/audit-claims-honesty.py"],
        [sys.executable, "scripts/audit-secrets-and-paths.py"],
        [sys.executable, "scripts/verify_task.py", "--self-test"],
    ]
    for argv in cmds:
        proc = subprocess.run(argv, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"CI validator failed: {' '.join(argv)}\n{proc.stdout}\n{proc.stderr}"
