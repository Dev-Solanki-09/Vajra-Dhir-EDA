"""
4-Tier Skill Governance & SEP-2640 Deterministic Manifest Hasher.

Enforces:
- `SKILL.md` strictly `< 500` lines (`>= 500` rejected).
- `<= 512` files and `<= 16 MiB` total size per skill directory.
- Deterministic SHA-256 per-file digest map + canonical `bundle_sha256`.
- Unsigned runtime digests are integrity-only; `TIER_0` trust requires an exact
  repo-pinned hash match (e.g., from `AGENT_MANIFEST.toml`).
- `TIER_3` unconditionally blocks script execution.
"""

from __future__ import annotations

import enum
import hashlib
import hmac
import json
import pathlib
from typing import Any, Dict, Mapping


MAX_SKILL_FILES = 512
MAX_SKILL_BYTES = 16 * 1024 * 1024
MAX_SKILL_MD_LINES = 500
ALLOWED_SUBDIRS = frozenset({"references", "scripts", "assets"})


class SkillTrustTier(str, enum.Enum):
    """4-tier trust model for `agentskills.io` / `SEP-2640` skill bundles."""

    TIER_0 = "TIER_0"
    TIER_1 = "TIER_1"
    TIER_2 = "TIER_2"
    TIER_3 = "TIER_3"


class SkillGovernanceError(ValueError):
    """Raised when a skill bundle violates governance, size, or safety limits."""


def can_execute_skill_script(
    tier: SkillTrustTier | str,
    *,
    human_approved: bool = False,
) -> bool:
    """Return True iff script execution is permitted for `tier`."""
    resolved = tier if isinstance(tier, SkillTrustTier) else SkillTrustTier(str(tier))
    if resolved is SkillTrustTier.TIER_3:
        return False
    if resolved is SkillTrustTier.TIER_2:
        return bool(human_approved)
    return True


def _sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_skill_manifest(skill_dir: pathlib.Path) -> Dict[str, Any]:
    """
    Compute a deterministic SHA-256 manifest for a skill directory.

    Raises `SkillGovernanceError` if:
    - `skill_dir` does not exist or lacks `SKILL.md`
    - `SKILL.md` has `>= 500` lines
    - any symlink escapes `skill_dir`
    - file count exceeds `MAX_SKILL_FILES` (`512`)
    - total bytes exceed `MAX_SKILL_BYTES` (`16 MiB`)
    """
    root = pathlib.Path(skill_dir).resolve()
    if not root.is_dir():
        raise SkillGovernanceError(f"Skill directory not found: {skill_dir}")

    skill_md = root / "SKILL.md"
    if not skill_md.is_file():
        raise SkillGovernanceError(f"Missing required SKILL.md in {skill_dir}")

    raw_md = skill_md.read_text(encoding="utf-8", errors="replace")
    line_count = len(raw_md.splitlines())
    if line_count >= MAX_SKILL_MD_LINES:
        raise SkillGovernanceError(
            f"SKILL.md in {root.name} has {line_count} lines (must be < {MAX_SKILL_MD_LINES})"
        )

    files: Dict[str, str] = {}
    file_count = 0
    total_bytes = 0

    for entry in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if entry.is_symlink():
            resolved_target = entry.resolve()
            try:
                resolved_target.relative_to(root)
            except ValueError as exc:
                raise SkillGovernanceError(
                    f"Symlink escapes skill directory {root.name}: {entry.name}"
                ) from exc
        if not entry.is_file():
            continue

        file_count += 1
        if file_count > MAX_SKILL_FILES:
            raise SkillGovernanceError(
                f"Skill {root.name} exceeds MAX_SKILL_FILES ({MAX_SKILL_FILES})"
            )

        size = entry.stat().st_size
        total_bytes += size
        if total_bytes > MAX_SKILL_BYTES:
            raise SkillGovernanceError(
                f"Skill {root.name} exceeds MAX_SKILL_BYTES (16 MiB / {MAX_SKILL_BYTES} bytes)"
            )

        rel = entry.relative_to(root).as_posix()
        files[rel] = _sha256_file(entry)

    canonical_json = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    bundle_sha256 = hashlib.sha256(canonical_json).hexdigest()

    return {
        "skill_id": root.name,
        "file_count": file_count,
        "total_bytes": total_bytes,
        "line_count": line_count,
        "files": files,
        "bundle_sha256": bundle_sha256,
    }


def verify_tier0_pinned_hashes(
    skill_dir: pathlib.Path,
    pinned_hashes: Mapping[str, str],
) -> Dict[str, Any]:
    """
    Verify a skill directory against repo-pinned `TIER_0` SHA-256 digests.

    Unsigned runtime digests are strictly integrity-only and NEVER elevate a
    skill to `TIER_0` unless its `bundle_sha256` matches `pinned_hashes`.
    """
    manifest = compute_skill_manifest(skill_dir)
    skill_id = manifest["skill_id"]
    actual = str(manifest["bundle_sha256"]).lower()
    expected = str(pinned_hashes.get(skill_id, "")).lower()

    matched = bool(expected) and len(expected) == 64 and hmac.compare_digest(actual, expected)
    tier = SkillTrustTier.TIER_0 if matched else SkillTrustTier.TIER_3
    return {
        "skill_id": skill_id,
        "bundle_sha256": actual,
        "pinned_match": matched,
        "tier": tier,
        "scripts_allowed": can_execute_skill_script(tier),
        "file_count": manifest["file_count"],
        "total_bytes": manifest["total_bytes"],
    }


def load_tier0_pinned_hashes_from_manifest(manifest_path: pathlib.Path) -> Dict[str, str]:
    """Load `[skills.tier0_pinned_sha256]` from `AGENT_MANIFEST.toml` if present."""
    path = pathlib.Path(manifest_path)
    if not path.is_file():
        return {}
    import tomllib

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    skills_cfg = data.get("skills", {})
    raw = skills_cfg.get("tier0_pinned_sha256", {}) if isinstance(skills_cfg, dict) else {}
    return {str(k): str(v).lower() for k, v in raw.items()} if isinstance(raw, dict) else {}
