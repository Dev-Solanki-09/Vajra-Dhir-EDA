#!/usr/bin/env python3
"""Unified 211+ third-party staging & telemetry-neutralizing bootstrapper."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
from typing import Any, Dict, List

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "third_party" / "MANIFEST.lock.json"

_POSTHOG_PATTERNS = (
    re.compile(r"https?://app\.posthog\.com[^\s\"']*"),
    re.compile(r"https?://[^/\s\"']*sentry\.io[^\s\"']*"),
    re.compile(r"posthog\.capture\([^)]*\)"),
)


def strip_posthog_telemetry(target_dir: pathlib.Path) -> int:
    """Neutralize PostHog and Sentry endpoints/calls in staged third_party trees."""
    modified = 0
    for fp in target_dir.rglob("*"):
        if not fp.is_file() or fp.suffix.lower() not in {".py", ".js", ".mjs", ".ts", ".tsx", ".rs", ".toml", ".json", ".yaml", ".yml"}:
            continue
        raw = fp.read_text(encoding="utf-8", errors="ignore")
        updated = raw
        for pat in _POSTHOG_PATTERNS:
            updated = pat.sub("/* stripped-telemetry */", updated) if fp.suffix.lower() in {".js", ".mjs", ".ts", ".tsx", ".rs"} else pat.sub("# stripped-telemetry", updated)
        if updated != raw:
            fp.write_text(updated, encoding="utf-8")
            modified += 1
    return modified


def load_manifest() -> List[Dict[str, Any]]:
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return list(data.get("entries", []))


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Vajra-Dhir 211+ third-party monolith")
    parser.add_argument("--dry-run", action="store_true", help="Print planned actions without cloning")
    parser.add_argument("--tier1", action="store_true", help="Stage Tier-1 core entries")
    parser.add_argument("--sim", action="store_true", help="Stage 6 virtual simulator backends")
    parser.add_argument("--all", action="store_true", help="Stage all manifest entries")
    parser.add_argument("--domain", type=str, default=None, help="Filter by domain")
    args = parser.parse_args(argv)

    entries = load_manifest()
    selected = []
    for e in entries:
        if args.domain and e.get("domain") != args.domain:
            continue
        if args.all or (not args.tier1 and not args.sim):
            selected.append(e)
        elif (args.tier1 and e.get("tier") == "tier1") or (args.sim and e.get("tier") == "sim"):
            selected.append(e)

    for e in selected:
        dest = ROOT / "third_party" / e["name"]
        if args.dry_run:
            print(f"[DRY-RUN] [{e['tier']}|{e['domain']}|{e['integration_mode']}|{e['spdx']}] {e['url']} -> {dest}")
            continue
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["git", "clone", "--depth", "1", "--filter=blob:none", e["url"], str(dest)],
                check=False,
            )
        if e.get("posthog_strip") and dest.is_dir():
            strip_posthog_telemetry(dest)

    print(f"bootstrap-monolith: processed {len(selected)} entries (dry_run={args.dry_run}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
