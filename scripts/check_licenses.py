"""Minimal license hygiene check (zero firewall bureaucracy)."""

from __future__ import annotations

import json
import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
ALLOWED_REPO_LICENSES = {"AGPL-3.0-only", "GPL-3.0-or-later"}


def main() -> int:
    errors: list[str] = []

    if not (REPO_ROOT / "LICENSE").is_file():
        errors.append("Missing LICENSE file")
    if not (REPO_ROOT / "THIRD_PARTY_NOTICES.txt").is_file():
        errors.append("Missing THIRD_PARTY_NOTICES.txt")

    pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    pkg_lic = str(pkg.get("license", ""))
    if pkg_lic not in ALLOWED_REPO_LICENSES:
        errors.append(f"Unexpected package.json license: {pkg_lic}")

    cargo_txt = (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    m = re.search(r'(?m)^license\s*=\s*"([^"]+)"', cargo_txt)
    cargo_lic = m.group(1) if m else ""
    if cargo_lic not in ALLOWED_REPO_LICENSES:
        errors.append(f"Unexpected Cargo.toml license: {cargo_lic}")

    if pkg_lic and cargo_lic and pkg_lic != cargo_lic:
        errors.append(f"License drift: package.json={pkg_lic} vs Cargo.toml={cargo_lic}")

    if errors:
        for e in errors:
            print(f"FAIL: {e}")
        return 1

    print(f"PASS: license hygiene clean (repo={pkg_lic}, notices=THIRD_PARTY_NOTICES.txt)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
