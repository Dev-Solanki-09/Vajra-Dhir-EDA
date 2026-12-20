"""Check governance consistency across `AGENT_MANIFEST.toml`, `AGENTS.md`, and `CLAUDE.md`."""

from __future__ import annotations

import argparse
import pathlib
import sys
import tomllib

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify agent governance config sync.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero on drift.")
    _ = parser.parse_args()

    manifest_path = _REPO_ROOT / "AGENT_MANIFEST.toml"
    agents_path = _REPO_ROOT / "AGENTS.md"
    claude_path = _REPO_ROOT / "CLAUDE.md"

    errors: list[str] = []
    for p in (manifest_path, agents_path, claude_path):
        if not p.is_file():
            errors.append(f"Missing required governance file: {p.name}")
    if errors:
        for err in errors:
            print(f"FAIL: {err}")
        return 1

    manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    agents_txt = agents_path.read_text(encoding="utf-8")
    claude_txt = claude_path.read_text(encoding="utf-8")

    skills_root = _REPO_ROOT / ".agents" / "skills"
    actual_dirs = [p.name for p in skills_root.iterdir() if p.is_dir()]
    actual_total = len(actual_dirs)
    actual_ee = sum(1 for n in actual_dirs if n.startswith("ee-"))
    actual_vd = sum(1 for n in actual_dirs if n.startswith("vd-"))

    harness = manifest.get("harness", {})
    if harness.get("skills_count") != actual_total:
        errors.append(f"AGENT_MANIFEST.toml skills_count={harness.get('skills_count')} != actual {actual_total}")
    if harness.get("ee_skills_count") != actual_ee:
        errors.append(f"AGENT_MANIFEST.toml ee_skills_count={harness.get('ee_skills_count')} != actual {actual_ee}")
    if harness.get("vd_skills_count") != actual_vd:
        errors.append(f"AGENT_MANIFEST.toml vd_skills_count={harness.get('vd_skills_count')} != actual {actual_vd}")

    required_tokens = ("AGPL-3.0-only", "i64", "UUIDv7", "KERNEL_LOCK_VIOLATION", "NOT_FABRICATED_0_OF_3")
    for doc_name, doc_txt in (("AGENTS.md", agents_txt), ("CLAUDE.md", claude_txt)):
        for tok in required_tokens:
            if tok not in doc_txt:
                errors.append(f"{doc_name} missing required invariant token: {tok}")

    if "AGENT_MANIFEST.toml" not in claude_txt:
        errors.append("CLAUDE.md must reference AGENT_MANIFEST.toml")

    if errors:
        for err in errors:
            print(f"FAIL: {err}")
        return 1

    print(
        f"PASS: agent configs in sync ({actual_total} skills: {actual_ee} ee-* + {actual_vd} vd-*)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
