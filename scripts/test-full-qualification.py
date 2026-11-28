#!/usr/bin/env python3
"""Offline Full Qualification Gate (Suites A-E + Security Invariants)."""

from __future__ import annotations

import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages" / "vajra-bench" / "src"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "vd-daemon" / "src"))

from vajra_bench import run_all_suites  # noqa: E402


def main() -> int:
    bench = run_all_suites()
    print(json.dumps(bench, indent=2))
    return 0 if bench.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
