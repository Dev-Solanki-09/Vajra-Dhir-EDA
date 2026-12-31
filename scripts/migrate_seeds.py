#!/usr/bin/env python3
"""
Clean, deterministic seed migrator reading read-only from `git tag legacy-d244248`
into `vault-seed/` (S3.02).

Guarantees:
- Never touches user `projects/`, `.history/`, `*.db`, `*.duckdb`, or `*.pdf`.
- Normalizes text line endings to LF for cross-OS deterministic SHA-256 hashes.
- Validates JSON syntax, KiCad `.kicad_pcb` balanced S-expressions, and all
  entries in `tests/frozen-oracle/SHA256SUMS`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE_TAG = "legacy-d244248"
OUT_ROOT = REPO_ROOT / "vault-seed"
ORACLE_DIR = REPO_ROOT / "tests" / "frozen-oracle"
MANIFEST_PATH = OUT_ROOT / "SEED_MANIFEST.json"

MIGRATION_GROUPS: tuple[tuple[str, str], ...] = (
    ("runtime-bundle/libraries/open-cubo/", "blocks/"),
    ("runtime-bundle/libraries/sbc-modules/", "sbc-modules/"),
    ("runtime-bundle/libraries/spice/", "spice/"),
    ("templates/host-mechanics/", "templates/"),
    ("runtime-bundle/packs/fabs/", "fabs/"),
)

FORBIDDEN_PREFIXES = ("projects/", ".history/")
FORBIDDEN_SUFFIXES = (".db", ".duckdb", ".pdf", ".bak", ".tmp")
TEXT_EXTENSIONS = {".json", ".ato", ".lib", ".sub", ".kicad_pcb", ".kicad_sch", ".kicad_pro", ".yaml", ".yml", ".toml", ".md"}


def _git_list_tag_files(tag: str) -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", tag],
        cwd=str(REPO_ROOT),
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def _git_read_blob(tag: str, repo_rel: str) -> bytes:
    return subprocess.check_output(
        ["git", "show", f"{tag}:{repo_rel}"],
        cwd=str(REPO_ROOT),
    )


def _normalize_bytes(rel_path: str, raw: bytes) -> bytes:
    suffix = pathlib.PurePosixPath(rel_path).suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        return text.encode("utf-8")
    return raw


def _validate_seed_content(dest_rel: str, data: bytes) -> None:
    suffix = pathlib.PurePosixPath(dest_rel).suffix.lower()
    if suffix == ".json":
        obj = json.loads(data.decode("utf-8"))
        if not isinstance(obj, (dict, list)):
            raise ValueError(f"Seed JSON must be object or array: {dest_rel}")
    elif suffix == ".kicad_pcb":
        text = data.decode("utf-8")
        if "(kicad_pcb" not in text:
            raise ValueError(f"Missing (kicad_pcb header: {dest_rel}")
        depth = 0
        in_str = False
        escaped = False
        for ch in text:
            if escaped:
                escaped = False
                continue
            if ch == "\\" and in_str:
                escaped = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth < 0:
                    raise ValueError(f"Unbalanced ')' in {dest_rel}")
        if in_str or depth != 0:
            raise ValueError(f"Unbalanced S-expression in {dest_rel} (depth={depth}, in_str={in_str})")


def _verify_frozen_oracle() -> int:
    sums_path = ORACLE_DIR / "SHA256SUMS"
    if not sums_path.is_file():
        raise FileNotFoundError(f"Missing oracle checksums: {sums_path}")
    count = 0
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        expected_sha, rel = s.split(maxsplit=1)
        fp = ORACLE_DIR / rel
        if not fp.is_file():
            raise FileNotFoundError(f"Missing frozen oracle file: {rel}")
        actual_sha = hashlib.sha256(fp.read_bytes()).hexdigest()
        if actual_sha != expected_sha.lower():
            raise ValueError(f"ORACLE_TAMPERED: {rel} expected={expected_sha} actual={actual_sha}")
        count += 1
    return count


def collect_plan(tag: str) -> list[tuple[str, str]]:
    files = _git_list_tag_files(tag)
    plan: list[tuple[str, str]] = []
    for src in files:
        if any(src.startswith(pref) for pref in FORBIDDEN_PREFIXES):
            continue
        if src.lower().endswith(FORBIDDEN_SUFFIXES):
            continue
        for src_prefix, dst_prefix in MIGRATION_GROUPS:
            if src.startswith(src_prefix):
                rel_name = src[len(src_prefix) :]
                plan.append((src, f"{dst_prefix}{rel_name}"))
                break
    plan.sort(key=lambda item: item[1])
    return plan


def migrate(tag: str) -> dict[str, Any]:
    plan = collect_plan(tag)
    if not plan:
        raise RuntimeError(f"No seed files matched in tag {tag}")
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    for src_rel, dst_rel in plan:
        raw = _git_read_blob(tag, src_rel)
        data = _normalize_bytes(dst_rel, raw)
        _validate_seed_content(dst_rel, data)
        out_path = OUT_ROOT / pathlib.PurePosixPath(dst_rel)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        entries.append(
            {
                "source_tag": tag,
                "source_path": src_rel,
                "dest_path": dst_rel,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )

    manifest = {
        "schema_version": 1,
        "source_tag": tag,
        "file_count": len(entries),
        "files": entries,
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    oracle_count = _verify_frozen_oracle()
    return {"file_count": len(entries), "oracle_verified": oracle_count}


def verify(tag: str, strict_tag_match: bool) -> dict[str, Any]:
    if not MANIFEST_PATH.is_file():
        raise FileNotFoundError(f"Missing {MANIFEST_PATH}")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    files = manifest.get("files", [])
    if not isinstance(files, list) or not files:
        raise ValueError("SEED_MANIFEST.json has empty files list")

    expected_paths: set[str] = set()
    for entry in files:
        dst_rel = str(entry["dest_path"])
        src_rel = str(entry["source_path"])
        if any(src_rel.startswith(pref) for pref in FORBIDDEN_PREFIXES):
            raise ValueError(f"Forbidden source path in manifest: {src_rel}")
        if dst_rel.lower().endswith(FORBIDDEN_SUFFIXES):
            raise ValueError(f"Forbidden dest suffix in manifest: {dst_rel}")
        expected_paths.add(dst_rel)
        fp = OUT_ROOT / pathlib.PurePosixPath(dst_rel)
        if not fp.is_file():
            raise FileNotFoundError(f"Missing migrated seed file: {dst_rel}")
        data = fp.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if sha != entry["sha256"]:
            raise ValueError(f"Seed SHA-256 mismatch for {dst_rel}: expected={entry['sha256']} actual={sha}")
        _validate_seed_content(dst_rel, data)
        if strict_tag_match:
            orig = _normalize_bytes(dst_rel, _git_read_blob(tag, src_rel))
            if hashlib.sha256(orig).hexdigest() != sha:
                raise ValueError(f"Seed diverged from {tag}:{src_rel}")

    actual_paths = {
        p.relative_to(OUT_ROOT).as_posix()
        for p in OUT_ROOT.rglob("*")
        if p.is_file() and p.name != "SEED_MANIFEST.json"
    }
    extras = sorted(actual_paths - expected_paths)
    if extras:
        raise ValueError(f"Unmanifested files in vault-seed/: {extras}")

    oracle_count = _verify_frozen_oracle()
    return {"file_count": len(files), "oracle_verified": oracle_count}


def main() -> int:
    ap = argparse.ArgumentParser(description="Migrate verified seeds read-only from legacy-d244248 to vault-seed/.")
    ap.add_argument("--tag", default=SOURCE_TAG)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--strict", action="store_true", help="Also verify exact match against git tag blobs.")
    args = ap.parse_args()

    try:
        if args.verify:
            res = verify(args.tag, strict_tag_match=args.strict)
            print(f"PASS: vault-seed verified ({res['file_count']} files, {res['oracle_verified']} oracle entries)")
        else:
            res = migrate(args.tag)
            print(f"PASS: migrated {res['file_count']} seeds from {args.tag} ({res['oracle_verified']} oracle entries verified)")
        return 0
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
