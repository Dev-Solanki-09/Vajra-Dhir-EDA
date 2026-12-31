"""Validate all `.agents/skills/*` bundles and `TIER_0` pinned hashes in `AGENT_MANIFEST.toml`."""

from __future__ import annotations

import pathlib
import sys

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
_NARAD_ROOT = _REPO_ROOT / "packages" / "narad-core"
if str(_NARAD_ROOT) not in sys.path:
    sys.path.insert(0, str(_NARAD_ROOT))

from narad_core.skill_governance import (  # noqa: E402
    SkillGovernanceError,
    compute_skill_manifest,
    load_tier0_pinned_hashes_from_manifest,
    verify_tier0_pinned_hashes,
)


def main() -> int:
    skills_root = _REPO_ROOT / ".agents" / "skills"
    manifest_path = _REPO_ROOT / "AGENT_MANIFEST.toml"
    if not skills_root.is_dir():
        print(f"FAIL: missing {skills_root}")
        return 1

    pinned = load_tier0_pinned_hashes_from_manifest(manifest_path)
    skill_dirs = sorted(p for p in skills_root.iterdir() if p.is_dir())
    errors: list[str] = []

    for sdir in skill_dirs:
        try:
            manifest = compute_skill_manifest(sdir)
        except SkillGovernanceError as exc:
            errors.append(f"{sdir.name}: {exc}")
            continue

        md_text = (sdir / "SKILL.md").read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
        if not md_text.startswith("---"):
            errors.append(f"{sdir.name}: missing YAML frontmatter")
        if sdir.name in pinned:
            check = verify_tier0_pinned_hashes(sdir, pinned)
            if not check["pinned_match"]:
                errors.append(
                    f"{sdir.name}: TIER_0 hash mismatch (manifest={pinned[sdir.name][:12]}..., "
                    f"actual={manifest['bundle_sha256'][:12]}...)"
                )

    for pinned_id in sorted(pinned):
        if not (skills_root / pinned_id).is_dir():
            errors.append(f"{pinned_id}: pinned in AGENT_MANIFEST.toml but missing on disk")

    if errors:
        for err in errors:
            print(f"FAIL: {err}")
        return 1

    print(f"PASS: validated {len(skill_dirs)} skills ({len(pinned)} TIER_0 pinned hashes matched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
