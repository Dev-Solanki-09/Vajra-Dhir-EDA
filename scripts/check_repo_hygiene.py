"""Repository hygiene gate: trash patterns, projects/ ban, VERSION sync, and link health."""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

BANNED_TRACKED_PATTERNS = (
    re.compile(r"\.(tmp|bak)$", re.I),
    re.compile(r"New Text Document", re.I),
    re.compile(r"_(OLD|COPY)\b"),
    re.compile(r"(^|/)\.history(/|$)"),
    re.compile(r"^projects/"),
    re.compile(r"\.db$"),
)

# Legacy fixtures/starter-kg/starter_kg.duckdb is explicitly tracked until S3.03 replacement.
ALLOWED_DUCKDB = {"fixtures/starter-kg/starter_kg.duckdb"}


def check_tracked_paths(paths: list[str]) -> list[str]:
    errors: list[str] = []
    for rel in paths:
        norm = rel.replace("\\", "/")
        for pat in BANNED_TRACKED_PATTERNS:
            if pat.search(norm):
                errors.append(f"Banned tracked path '{norm}' matches {pat.pattern}")
        if norm.endswith(".duckdb") and norm not in ALLOWED_DUCKDB:
            errors.append(f"Unexpected tracked DuckDB file: '{norm}'")
    return errors


def read_manifest_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    vfile = REPO_ROOT / "VERSION"
    if vfile.is_file():
        versions["VERSION"] = vfile.read_text(encoding="utf-8").strip()
    pkg = REPO_ROOT / "package.json"
    if pkg.is_file():
        versions["package.json"] = str(json.loads(pkg.read_text(encoding="utf-8")).get("version", ""))
    cargo = REPO_ROOT / "Cargo.toml"
    if cargo.is_file():
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', cargo.read_text(encoding="utf-8"))
        if m:
            versions["Cargo.toml"] = m.group(1)
    pyp = REPO_ROOT / "pyproject.toml"
    if pyp.is_file():
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyp.read_text(encoding="utf-8"))
        if m:
            versions["pyproject.toml"] = m.group(1)
    return versions


def check_frozen_oracle_sha256() -> list[str]:
    sums = REPO_ROOT / "tests" / "frozen-oracle" / "SHA256SUMS"
    if not sums.is_file():
        return []
    import hashlib

    errors: list[str] = []
    for raw in sums.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            errors.append(f"Malformed SHA256SUMS line: {line}")
            continue
        expected, rel = parts[0].lower(), parts[1].strip().lstrip("./")
        target = sums.parent / rel
        if not target.is_file():
            errors.append(f"Missing frozen-oracle file: {rel}")
            continue
        actual = hashlib.sha256(target.read_bytes().replace(b"\r\n", b"\n")).hexdigest().lower()
        if actual != expected:
            errors.append(f"SHA256 mismatch on frozen-oracle/{rel}: expected {expected[:12]} got {actual[:12]}")
    return errors


def main() -> int:
    errors: list[str] = []
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    tracked = [p for p in proc.stdout.splitlines() if p.strip()]
    errors.extend(check_tracked_paths(tracked))

    versions = read_manifest_versions()
    unique_v = set(versions.values())
    if len(unique_v) > 1:
        errors.append(f"Version drift across manifests: {versions}")

    errors.extend(check_frozen_oracle_sha256())

    # Reuse existing link checker when present.
    link_script = REPO_ROOT / "scripts" / "check-links.py"
    if link_script.is_file():
        lk = subprocess.run(
            [sys.executable, str(link_script)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if lk.returncode != 0:
            errors.append(f"check-links.py failed: {lk.stdout.strip()} {lk.stderr.strip()}")

    if errors:
        print(f"FAIL: repo hygiene found {len(errors)} issue(s):")
        for e in errors:
            print(f"  - {e}")
        return 1

    v = next(iter(unique_v), "unknown")
    print(f"PASS: repo hygiene clean (tracked={len(tracked)}, version={v}, links=OK, oracle=OK)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
