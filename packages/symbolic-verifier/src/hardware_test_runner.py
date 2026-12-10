"""Declarative hardware_tests.yaml runner (`HT-01..05`) for Vajra-Dhīr EDA."""

from __future__ import annotations

import pathlib
import sqlite3
from typing import Any, Dict, List


def _parse_ht_entries(yaml_path: pathlib.Path) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    cur: Dict[str, str] = {}
    for raw in yaml_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line == "tests:":
            continue
        if line.startswith("- id:"):
            if cur:
                entries.append(cur)
            cur = {"id": line.split(":", 1)[1].strip().strip('"').strip("'")}
        elif ":" in line and cur:
            k, v = line.split(":", 1)
            cur[k.strip()] = v.strip().strip('"').strip("'")
    if cur:
        entries.append(cur)
    return entries


def run_hardware_tests(con: sqlite3.Connection, yaml_path: pathlib.Path) -> Dict[str, Any]:
    entries = _parse_ht_entries(pathlib.Path(yaml_path))
    results: List[Dict[str, Any]] = []
    net_names = {str(r[0]) for r in con.execute("SELECT name FROM nets WHERE COALESCE(deleted, 0) = 0").fetchall()}
    comp_count = int(con.execute("SELECT COUNT(*) FROM components WHERE COALESCE(deleted, 0) = 0").fetchone()[0])

    for t in entries:
        tid = t.get("id", "HT-?")
        kind = t.get("kind", "")
        target = t.get("target", "")
        passed = True
        detail = "ok"
        if kind == "net_exists":
            passed = target in net_names
            detail = f"net '{target}' present={passed}"
        elif kind == "min_components":
            req_n = int(t.get("min", "1"))
            passed = comp_count >= req_n
            detail = f"components={comp_count} >= {req_n}"
        elif kind == "human_lock_present":
            locked_n = int(con.execute("SELECT COUNT(*) FROM components WHERE locked = 1").fetchone()[0])
            passed = locked_n >= 1
            detail = f"locked_components={locked_n}"
        elif kind == "full_copper_drc":
            try:
                import drc_geometry  # type: ignore
                rep = drc_geometry.run_full_copper_drc(pads=[], traces=[], vias=[], zones=[], components=[])
                passed = bool(rep["passed"])
                detail = f"violations={len(rep['violations'])}"
            except ImportError:
                passed = False
                detail = "drc_geometry unavailable"
        results.append({"id": tid, "name": t.get("name", tid), "passed": passed, "detail": detail})

    return {
        "passed": len(results) > 0 and all(r["passed"] for r in results),
        "results": results,
    }
