"""TDD tests for Task 3.4A: 4-tier skill governance, SEP-2640 limits, and TIER_0 pinned hashes."""

from __future__ import annotations

import pathlib
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_NARAD_ROOT = _REPO_ROOT / "packages" / "narad-core"
_DAEMON_SRC = _REPO_ROOT / "packages" / "vd-daemon" / "src"
for _p in (_NARAD_ROOT, _DAEMON_SRC):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

STARTER_SKILLS = (
    "vd-datasheet-vision-extractor",
    "vd-cli-anything-meta-harness",
    "vd-part-selector-vault",
    "vd-spec-architect",
)


def _write_skill(root: pathlib.Path, name: str, body: str = "Concise instructions.\n") -> pathlib.Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Test skill {name}\n---\n\n{body}",
        encoding="utf-8",
    )
    return skill_dir


def test_tier3_blocks_script_execution() -> None:
    from narad_core.skill_governance import SkillTrustTier, can_execute_skill_script

    assert can_execute_skill_script(SkillTrustTier.TIER_3, human_approved=False) is False
    assert can_execute_skill_script(SkillTrustTier.TIER_3, human_approved=True) is False
    assert can_execute_skill_script(SkillTrustTier.TIER_2, human_approved=False) is False
    assert can_execute_skill_script(SkillTrustTier.TIER_2, human_approved=True) is True
    assert can_execute_skill_script(SkillTrustTier.TIER_0) is True


def test_skill_md_500_lines_rejected(tmp_path: pathlib.Path) -> None:
    from narad_core.skill_governance import SkillGovernanceError, compute_skill_manifest

    # Frontmatter adds 5 lines + 495 body lines = 500 lines total -> MUST reject (>= 500)
    skill_dir = _write_skill(tmp_path, "vd-too-long", body=("line\n" * 495))
    with pytest.raises(SkillGovernanceError, match="500"):
        compute_skill_manifest(skill_dir)


def test_skill_file_count_and_byte_bounds_enforced(tmp_path: pathlib.Path) -> None:
    from narad_core.skill_governance import (
        MAX_SKILL_BYTES,
        MAX_SKILL_FILES,
        SkillGovernanceError,
        compute_skill_manifest,
    )

    many_dir = _write_skill(tmp_path, "vd-too-many-files")
    refs = many_dir / "references"
    refs.mkdir()
    for i in range(MAX_SKILL_FILES):
        (refs / f"r{i:04d}.txt").write_text("x", encoding="utf-8")
    # 1 SKILL.md + 512 refs = 513 files > MAX_SKILL_FILES (512)
    with pytest.raises(SkillGovernanceError, match="512"):
        compute_skill_manifest(many_dir)

    big_dir = _write_skill(tmp_path, "vd-too-big")
    assets = big_dir / "assets"
    assets.mkdir()
    (assets / "blob.bin").write_bytes(b"\x00" * (MAX_SKILL_BYTES + 1))
    with pytest.raises(SkillGovernanceError, match="16"):
        compute_skill_manifest(big_dir)


def test_unsigned_runtime_digest_cannot_elevate_to_tier0(tmp_path: pathlib.Path) -> None:
    from narad_core.skill_governance import (
        SkillTrustTier,
        compute_skill_manifest,
        verify_tier0_pinned_hashes,
    )

    skill_dir = _write_skill(tmp_path, "vd-unsigned-demo")
    manifest = compute_skill_manifest(skill_dir)
    digest = manifest["bundle_sha256"]

    # Without repo-pinned hash, digest is integrity-only -> NOT TIER_0
    unpinned = verify_tier0_pinned_hashes(skill_dir, {})
    assert unpinned["pinned_match"] is False
    assert unpinned["tier"] != SkillTrustTier.TIER_0
    assert unpinned["scripts_allowed"] is False

    # Wrong pinned hash -> NOT TIER_0
    mismatch = verify_tier0_pinned_hashes(skill_dir, {"vd-unsigned-demo": "0" * 64})
    assert mismatch["pinned_match"] is False
    assert mismatch["tier"] != SkillTrustTier.TIER_0

    # Exact repo-pinned hash match -> TIER_0
    matched = verify_tier0_pinned_hashes(skill_dir, {"vd-unsigned-demo": digest})
    assert matched["pinned_match"] is True
    assert matched["tier"] == SkillTrustTier.TIER_0
    assert matched["scripts_allowed"] is True


@pytest.mark.anyio
async def test_sep2640_skills_extension_lists_and_gets_4_starter_skills() -> None:
    import mcp.types as mt
    from mcp import Client
    from mcp_protocol_2026 import (
        SkillGetParams,
        SkillGetResult,
        SkillsListResult,
        build_mcp_server,
    )

    from narad_core.skill_governance import compute_skill_manifest

    skills_root = _REPO_ROOT / ".agents" / "skills"
    expected_digests = {}
    for sid in STARTER_SKILLS:
        sdir = skills_root / sid
        assert (sdir / "SKILL.md").is_file(), f"Missing starter skill: {sid}"
        expected_digests[sid] = compute_skill_manifest(sdir)["bundle_sha256"]

    class _SkillsListReq(mt.Request[mt.RequestParams | None, str]):
        method: str = "skills/list"
        params: mt.RequestParams | None = None

    class _SkillsGetReq(mt.Request[SkillGetParams, str]):
        method: str = "skills/get"
        params: SkillGetParams

    srv = build_mcp_server(con=None, principal_id="agent")
    async with Client(srv) as client:
        listed = await client.session.send_request(_SkillsListReq(), SkillsListResult)
        listed_data = listed.model_dump(by_alias=True)
        by_id = {item["skillId"]: item for item in listed_data["skills"]}
        for sid in STARTER_SKILLS:
            assert sid in by_id, f"{sid} missing from skills/list"
            assert by_id[sid]["bundleSha256"] == expected_digests[sid]
            assert by_id[sid]["uri"] == f"skill://{sid}/SKILL.md"

        got = await client.session.send_request(
            _SkillsGetReq(params=SkillGetParams(skill_id=STARTER_SKILLS[0])),
            SkillGetResult,
        )
        got_data = got.model_dump(by_alias=True)
        assert got_data["skillId"] == STARTER_SKILLS[0]
        assert got_data["bundleSha256"] == expected_digests[STARTER_SKILLS[0]]
        assert len(got_data["body"]) > 20


def test_agent_manifest_tier0_pins_and_config_sync() -> None:
    import subprocess
    import tomllib

    manifest_path = _REPO_ROOT / "AGENT_MANIFEST.toml"
    claude_path = _REPO_ROOT / "CLAUDE.md"
    assert manifest_path.is_file(), "AGENT_MANIFEST.toml missing"
    assert claude_path.is_file(), "CLAUDE.md missing"

    data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    pins = data.get("skills", {}).get("tier0_pinned_sha256", {})
    from narad_core.skill_governance import SkillTrustTier, verify_tier0_pinned_hashes

    for sid in STARTER_SKILLS:
        assert sid in pins, f"AGENT_MANIFEST.toml missing TIER_0 pin for {sid}"
        res = verify_tier0_pinned_hashes(_REPO_ROOT / ".agents" / "skills" / sid, pins)
        assert res["pinned_match"] is True
        assert res["tier"] == SkillTrustTier.TIER_0

    for script_args in (
        ["scripts/validate-skills.py"],
        ["scripts/sync-agent-configs.py", "--check"],
    ):
        proc = subprocess.run(
            [sys.executable, *script_args],
            cwd=str(_REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{script_args} failed: {proc.stdout}\n{proc.stderr}"


def test_cli_parity_auditor_passes() -> None:
    import subprocess

    proc = subprocess.run(
        [sys.executable, "scripts/audit-cli-parity.py"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"audit-cli-parity failed: {proc.stdout}\n{proc.stderr}"

