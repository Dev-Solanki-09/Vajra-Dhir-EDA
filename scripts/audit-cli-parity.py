"""Audit PEP-420 CLI-Anything parity and `vd harness` dispatcher integrity."""

from __future__ import annotations

import pathlib
import sys

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    errors: list[str] = []
    pkg_root = _REPO_ROOT / "packages" / "vd-cli-anything"
    ns_root = pkg_root / "cli_anything"

    if (ns_root / "__init__.py").exists():
        errors.append("PEP-420 violation: packages/vd-cli-anything/cli_anything/__init__.py must NOT exist")

    bespoke = ("vajra", "vault", "kicad")
    for name in bespoke:
        hdir = ns_root / name
        skill_md = _REPO_ROOT / "skills" / f"cli-anything-{name}" / "SKILL.md"
        if not hdir.is_dir():
            errors.append(f"Missing bespoke harness directory: {hdir}")
        if not skill_md.is_file():
            errors.append(f"Missing mirrored skill file: {skill_md}")

    for py_file in sorted(pkg_root.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        txt = py_file.read_text(encoding="utf-8", errors="replace")
        if "import argparse" in txt or "from argparse" in txt:
            errors.append(f"Forbidden argparse import in {py_file.relative_to(_REPO_ROOT)}")

    cli_rs = _REPO_ROOT / "packages" / "cli" / "src" / "main.rs"
    if not cli_rs.is_file():
        errors.append("Missing packages/cli/src/main.rs")
    else:
        rs_txt = cli_rs.read_text(encoding="utf-8", errors="replace")
        for needle in ("harness", "mcp", "print-config"):
            if needle not in rs_txt:
                errors.append(f"packages/cli/src/main.rs missing expected dispatcher token: {needle}")

    if errors:
        for err in errors:
            print(f"FAIL: {err}")
        return 1

    print(f"PASS: CLI-Anything PEP-420 parity OK ({len(bespoke)} bespoke harnesses + zero argparse)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
