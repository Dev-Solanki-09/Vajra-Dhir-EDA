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

REGISTERED_BACKEND_MODULES: Dict[str, Dict[str, Any]] = {
    "acp_broker": {"stage": "agent", "depends_on": ("pcb",)},
    "acp_orchestrator": {"stage": "agent", "depends_on": ("pcb", "schematic")},
    "agent_routes": {"stage": "agent", "depends_on": ("pcb",)},
    "approval_ledger": {"stage": "approval", "depends_on": ("pcb", "schematic")},
    "artifact_graph": {"stage": "core", "depends_on": ()},
    "atopile_engine": {"stage": "schematic", "depends_on": ("schematic",)},
    "auth_middleware": {"stage": "core", "depends_on": ()},
    "autonomous_loop": {"stage": "agent", "depends_on": ("pcb", "schematic")},
    "board_3d": {"stage": "mcad_clash", "depends_on": ("pcb", "enclosure")},
    "board_store": {"stage": "core", "depends_on": ()},
    "bootstrap_routes": {"stage": "core", "depends_on": ()},
    "broker": {"stage": "core", "depends_on": ()},
    "calc_routes": {"stage": "impedance", "depends_on": ("stackup",)},
    "cam_parity": {"stage": "gerber", "depends_on": ("pcb",)},
    "clash_3d": {"stage": "mcad_clash", "depends_on": ("pcb", "enclosure")},
    "core_routes": {"stage": "core", "depends_on": ()},
    "cosim_engine": {"stage": "firmware", "depends_on": ("schematic", "pcb")},
    "cosim_routes": {"stage": "firmware", "depends_on": ("schematic", "pcb")},
    "drc_geometry": {"stage": "drc", "depends_on": ("pcb", "stackup")},
    "dse_pareto": {"stage": "dse", "depends_on": ("schematic",)},
    "eco_diff": {"stage": "diff", "depends_on": ("pcb", "schematic")},
    "ee_audit_routes": {"stage": "erc", "depends_on": ("schematic", "pcb")},
    "evidence": {"stage": "approval", "depends_on": ("schematic", "pcb")},
    "fab_pack_engine": {"stage": "gerber", "depends_on": ("pcb", "stackup", "enclosure")},
    "fab_routes": {"stage": "gerber", "depends_on": ("pcb",)},
    "failure_debugger": {"stage": "drc", "depends_on": ("pcb", "schematic")},
    "firmware_cosync": {"stage": "firmware", "depends_on": ("schematic",)},
    "independent_auditor": {"stage": "approval", "depends_on": ("drc", "erc", "spice")},
    "intelligence_core": {"stage": "agent", "depends_on": ("schematic",)},
    "job_runner": {"stage": "core", "depends_on": ()},
    "kicad_bridge": {"stage": "pcb", "depends_on": ("pcb",)},
    "kicad_sch_compiler": {"stage": "schematic", "depends_on": ("schematic",)},
    "m1_fab_readiness": {"stage": "gerber", "depends_on": ("pcb",)},
    "mcad_thermal_worker": {"stage": "mcad_clash", "depends_on": ("pcb", "enclosure")},
    "ngspice_runner": {"stage": "spice", "depends_on": ("schematic",)},
    "physics_overlays": {"stage": "pdn", "depends_on": ("pcb", "stackup")},
    "pi_worker": {"stage": "pdn", "depends_on": ("pcb", "stackup")},
    "plugin_host": {"stage": "core", "depends_on": ()},
    "propagator": {"stage": "core", "depends_on": ()},
    "reactive_bus": {"stage": "core", "depends_on": ()},
    "report_engine": {"stage": "approval", "depends_on": ("drc", "erc", "gerber")},
    "router_worker": {"stage": "pcb", "depends_on": ("pcb", "stackup")},
    "spice_compiler": {"stage": "spice", "depends_on": ("schematic",)},
    "spice_synth": {"stage": "spice", "depends_on": ("schematic",)},
    "sync_propagator": {"stage": "core", "depends_on": ()},
}


def build_state_delta_event(
    *,
    rev_id: int,
    changed_entities: List[str],
    invalidated_artifacts: List[str],
) -> Dict[str, Any]:
    """Builds a bounded (< 4 KB) STATE_DELTA event for WS /ws/sync broadcast."""
    payload: Dict[str, Any] = {
        "type": "STATE_DELTA",
        "rev_id": int(rev_id),
        "changed_entities": [str(x) for x in changed_entities[:32]],
        "invalidated_artifacts": [str(x) for x in invalidated_artifacts[:32]],
        "truncated": len(changed_entities) > 32 or len(invalidated_artifacts) > 32,
    }
    while len(json.dumps(payload).encode("utf-8")) >= 4096 and (
        payload["changed_entities"] or payload["invalidated_artifacts"]
    ):
        if len(payload["changed_entities"]) >= len(payload["invalidated_artifacts"]):
            payload["changed_entities"].pop()
        else:
            payload["invalidated_artifacts"].pop()
        payload["truncated"] = True
    return payload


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
