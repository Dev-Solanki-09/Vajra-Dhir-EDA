"""Append-only SHA-256 Artifact Dependency Graph for automatic staleness invalidation (<300 LOC)."""

from __future__ import annotations

import datetime
import json
import sqlite3
from typing import Any, Dict, List


_DDL = """
CREATE TABLE IF NOT EXISTS artifact_dependencies (
    artifact_id              TEXT PRIMARY KEY,
    project_id               TEXT NOT NULL,
    artifact_kind            TEXT NOT NULL,
    artifact_sha256          TEXT NOT NULL,
    upstream_sha256_map_json TEXT NOT NULL,
    status                   TEXT NOT NULL CHECK(status IN ('VALID','STALE_INVALIDATED')),
    recorded_at_utc          TEXT NOT NULL
);
"""

_DOWNSTREAM_BY_UPSTREAM = {
    "schematic": ("spice", "erc", "netlist", "drc", "gerber", "approval"),
    "pcb": ("drc", "pdn", "mcad_clash", "gerber", "ibom", "approval"),
    "stackup": ("impedance", "drc", "pdn", "gerber"),
    "enclosure": ("mcad_clash", "gerber", "approval"),
}


def ensure_artifact_table(con: sqlite3.Connection) -> None:
    con.executescript(_DDL)
    con.commit()


def record_artifact(
    con: sqlite3.Connection,
    *,
    artifact_id: str,
    project_id: str,
    artifact_kind: str,
    artifact_sha256: str,
    upstream_sha256_map: Dict[str, str],
) -> Dict[str, Any]:
    ensure_artifact_table(con)
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute(
        """
        INSERT OR REPLACE INTO artifact_dependencies
            (artifact_id, project_id, artifact_kind, artifact_sha256, upstream_sha256_map_json, status, recorded_at_utc)
        VALUES (?, ?, ?, ?, ?, 'VALID', ?)
        """,
        (
            artifact_id,
            project_id,
            artifact_kind,
            artifact_sha256,
            json.dumps(upstream_sha256_map, sort_keys=True),
            now_iso,
        ),
    )
    con.commit()
    return {
        "artifact_id": artifact_id,
        "artifact_kind": artifact_kind,
        "artifact_sha256": artifact_sha256,
        "status": "VALID",
    }


def invalidate_downstream_on_change(
    con: sqlite3.Connection,
    *,
    upstream_key: str,
    new_sha256: str,
) -> List[str]:
    """Marks downstream SPICE/DRC/Gerber/Approval artifacts STALE_INVALIDATED when upstream changes."""
    ensure_artifact_table(con)
    target_kinds = set(_DOWNSTREAM_BY_UPSTREAM.get(upstream_key, ()))
    invalidated: List[str] = []
    rows = con.execute(
        "SELECT artifact_id, artifact_kind, upstream_sha256_map_json FROM artifact_dependencies WHERE status = 'VALID'"
    ).fetchall()
    for aid, akind, up_json in rows:
        up_map = json.loads(up_json or "{}")
        recorded = up_map.get(upstream_key)
        if (recorded and recorded != new_sha256) or (akind in target_kinds and not recorded):
            con.execute(
                "UPDATE artifact_dependencies SET status = 'STALE_INVALIDATED' WHERE artifact_id = ?",
                (aid,),
            )
            invalidated.append(str(aid))
    if invalidated:
        con.commit()
    return invalidated


def get_artifact_freshness_summary(con: sqlite3.Connection) -> Dict[str, Any]:
    ensure_artifact_table(con)
    rows = con.execute(
        "SELECT artifact_id, artifact_kind, status, recorded_at_utc FROM artifact_dependencies ORDER BY recorded_at_utc DESC"
    ).fetchall()
    stale = [r[0] for r in rows if r[2] == "STALE_INVALIDATED"]
    return {
        "all_fresh": len(stale) == 0,
        "stale_artifacts": stale,
        "artifacts": [
            {"artifact_id": r[0], "kind": r[1], "status": r[2], "recorded_at_utc": r[3]}
            for r in rows
        ],
    }
