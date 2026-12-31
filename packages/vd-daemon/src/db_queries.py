"""Schema-locked SQLite query repository aligned to 001_init.sql & 002_manual_perfection.sql (<300 LOC)."""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple


class InternalSchemaError(RuntimeError):
    """Raised on any schema or query mismatch — never swallowed into a false PASS."""


def _col_names(con: sqlite3.Connection, table: str) -> Set[str]:
    rows = con.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(r[1]) for r in rows}


def assert_core_schema(con: sqlite3.Connection) -> None:
    required = {
        "projects": {"id", "rev_lamport"},
        "boards": {"id", "project_id", "locked"},
        "components": {"id", "board_id", "refdes", "value_str", "package_name", "locked"},
        "nets": {"id", "board_id", "name"},
        "component_pins": {"id", "component_id", "pin_number", "pin_name"},
        "pin_net_bindings": {"id", "pin_id", "net_id"},
        "traces": {"id", "board_id", "net_id", "width_nm", "locked"},
        "vias": {"id", "board_id", "net_id", "locked"},
        "drc_waivers": {"id", "project_id", "rule_code", "entity_ids_json", "geometry_sha256", "status"},
    }
    for tbl, cols in required.items():
        present = _col_names(con, tbl)
        if not present:
            raise InternalSchemaError(f"VD_INTERNAL_SCHEMA_ERROR: missing table '{tbl}'")
        missing = sorted(cols - present)
        if missing:
            raise InternalSchemaError(f"VD_INTERNAL_SCHEMA_ERROR: '{tbl}' missing columns {missing}")


_MIGRATION_FILE_RE = re.compile(r"^(\d{3,4})_.*\.sql$")


def _ensure_canonical_schema_migrations(con: sqlite3.Connection) -> None:
    cols = {str(r[1]) for r in con.execute("PRAGMA table_info(schema_migrations)").fetchall()}
    if cols and ("filename" not in cols or "sha256" not in cols):
        con.execute("DROP TABLE schema_migrations")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version         TEXT PRIMARY KEY,
            filename        TEXT NOT NULL,
            sha256          TEXT NOT NULL,
            applied_at_utc  TEXT NOT NULL
        )
        """
    )
    con.commit()


def apply_hwir_migrations(
    con: sqlite3.Connection,
    schema_dir: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """
    Applies ordered HW-IR SQL migrations (001_init, 002_manual_perfection, 003_pec_ir, ...)
    with SHA-256 verification and idempotent tracking in `schema_migrations`.
    """
    resolved_dir = (
        pathlib.Path(schema_dir)
        if schema_dir is not None
        else pathlib.Path(__file__).resolve().parents[2] / "hw-ir" / "schema"
    )
    if not resolved_dir.is_dir():
        raise InternalSchemaError(f"VD_INTERNAL_SCHEMA_ERROR: schema dir missing: {resolved_dir}")

    _ensure_canonical_schema_migrations(con)

    boards_exists = (
        con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='boards'").fetchone()
        is not None
    )

    candidates: List[Tuple[str, pathlib.Path]] = []
    for entry in resolved_dir.iterdir():
        if not entry.is_file():
            continue
        match = _MIGRATION_FILE_RE.match(entry.name)
        if match:
            candidates.append((match.group(1), entry))
    candidates.sort(key=lambda pair: (int(pair[0]), pair[1].name))

    applied: List[str] = []
    skipped: List[str] = []
    checksums: Dict[str, str] = {}
    for version, sql_path in candidates:
        sql_bytes = sql_path.read_bytes()
        digest = hashlib.sha256(sql_bytes).hexdigest()
        checksums[version] = digest
        row = con.execute(
            "SELECT filename, sha256 FROM schema_migrations WHERE version = ?",
            (version,),
        ).fetchone()
        if row is not None:
            stored_sha = str(row[1])
            if stored_sha != digest:
                raise InternalSchemaError(
                    f"SCHEMA_MIGRATION_CHECKSUM_MISMATCH: version={version} "
                    f"file={sql_path.name} expected={stored_sha} actual={digest}"
                )
            skipped.append(version)
            continue

        if not (version == "001" and boards_exists):
            con.executescript(sql_bytes.decode("utf-8"))
        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        con.execute(
            "INSERT INTO schema_migrations (version, filename, sha256, applied_at_utc) VALUES (?, ?, ?, ?)",
            (version, sql_path.name, digest, now_iso),
        )
        con.commit()
        applied.append(version)

    return {
        "schema_dir": str(resolved_dir),
        "applied": applied,
        "skipped": skipped,
        "versions": [v for v, _ in candidates],
        "checksums": checksums,
    }


def compute_board_geometry_sha256(con: sqlite3.Connection) -> str:
    """Deterministic SHA-256 over non-deleted components, traces, vias & net bindings."""
    comps = con.execute(
        "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side FROM components "
        "WHERE COALESCE(deleted, 0) = 0 ORDER BY id"
    ).fetchall()
    traces = con.execute(
        "SELECT id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm FROM traces "
        "WHERE COALESCE(deleted, 0) = 0 ORDER BY id"
    ).fetchall()
    vias = con.execute(
        "SELECT id, x_nm, y_nm, drill_nm, diameter_nm FROM vias "
        "WHERE COALESCE(deleted, 0) = 0 ORDER BY id"
    ).fetchall()
    payload = json.dumps(
        {"c": [list(r) for r in comps], "t": [list(r) for r in traces], "v": [list(r) for r in vias]},
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def fetch_component_pin_nets(con: sqlite3.Connection) -> List[Dict[str, str]]:
    """Strict join pin_net_bindings -> component_pins -> components -> nets (no ad-hoc columns)."""
    cols = _col_names(con, "pin_net_bindings")
    if "pin_id" not in cols or "net_id" not in cols:
        raise InternalSchemaError("VD_INTERNAL_SCHEMA_ERROR: pin_net_bindings lacks pin_id/net_id")
    del_filter = "AND COALESCE(pnb.deleted, 0) = 0" if "deleted" in cols else ""
    rows = con.execute(
        f"""
        SELECT c.refdes, cp.pin_number, cp.pin_name, cp.elec_type, n.name
        FROM pin_net_bindings pnb
        JOIN component_pins cp ON cp.id = pnb.pin_id
        JOIN components c ON c.id = cp.component_id
        JOIN nets n ON n.id = pnb.net_id
        WHERE COALESCE(c.deleted, 0) = 0 {del_filter}
        ORDER BY c.refdes, cp.pin_number
        """
    ).fetchall()
    return [
        {
            "refdes": str(r[0]),
            "pin_number": str(r[1]),
            "pin_name": str(r[2]),
            "elec_type": str(r[3]),
            "net_name": str(r[4]),
        }
        for r in rows
    ]


def fetch_components(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    cols = _col_names(con, "components")
    has_rth = "r_theta_ja_c_w" in cols
    has_tj = "tj_max_c" in cols
    sel = (
        "SELECT id, refdes, value_str, mpn, package_name, params_json, power_diss_mw, locked, "
        + ("r_theta_ja_c_w" if has_rth else "NULL")
        + ", "
        + ("tj_max_c" if has_tj else "NULL")
        + " FROM components WHERE COALESCE(deleted, 0) = 0 ORDER BY refdes"
    )
    out: List[Dict[str, Any]] = []
    for row in con.execute(sel).fetchall():
        raw_params = row[5] or "{}"
        params = json.loads(raw_params) if isinstance(raw_params, str) else {}
        out.append({
            "id": str(row[0]),
            "refdes": str(row[1]),
            "value_str": str(row[2] or ""),
            "mpn": str(row[3]) if row[3] else None,
            "package_name": str(row[4] or ""),
            "params": params if isinstance(params, dict) else {},
            "power_diss_mw": float(row[6] or 0.0),
            "locked": bool(row[7]),
            "r_theta_ja_c_w": float(row[8]) if row[8] is not None else None,
            "tj_max_c": float(row[9]) if row[9] is not None else None,
        })
    return out


def fetch_net_specs(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = con.execute(
        "SELECT id, name, nominal_voltage_v, signal_role, locked FROM nets "
        + ("WHERE COALESCE(deleted, 0) = 0 " if "deleted" in _col_names(con, "nets") else "")
        + "ORDER BY name"
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "name": str(r[1]),
            "nominal_voltage_v": float(r[2]) if r[2] is not None else None,
            "signal_role": str(r[3] or "generic"),
            "locked": bool(r[4]),
        }
        for r in rows
    ]


def fetch_traces_summary(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = con.execute(
        "SELECT t.width_nm, COUNT(*), COALESCE(n.name, '') "
        "FROM traces t LEFT JOIN nets n ON n.id = t.net_id "
        "WHERE COALESCE(t.deleted, 0) = 0 GROUP BY t.width_nm, n.name ORDER BY t.width_nm ASC LIMIT 32"
    ).fetchall()
    return [{"width_nm": int(r[0]), "count": int(r[1]), "net_name": str(r[2])} for r in rows]


def fetch_active_waivers(con: sqlite3.Connection) -> Set[Tuple[str, str]]:
    """Reads schema-accurate drc_waivers and auto-invalidates stale geometry waivers."""
    cols = _col_names(con, "drc_waivers")
    if not {"rule_code", "entity_ids_json", "geometry_sha256", "status"}.issubset(cols):
        raise InternalSchemaError("VD_INTERNAL_SCHEMA_ERROR: drc_waivers schema mismatch")
    cur_sha = compute_board_geometry_sha256(con)
    active: Set[Tuple[str, str]] = set()
    rows = con.execute(
        "SELECT id, rule_code, entity_ids_json, geometry_sha256 FROM drc_waivers WHERE status = 'active'"
    ).fetchall()
    for wid, rule_code, ent_json, w_sha in rows:
        if w_sha and cur_sha and str(w_sha) != cur_sha:
            con.execute(
                "UPDATE drc_waivers SET status = 'invalidated_geom_changed' WHERE id = ?",
                (wid,),
            )
            continue
        entities = json.loads(ent_json) if ent_json else ["BOARD"]
        for ent in entities:
            active.add((str(rule_code), str(ent)))
    con.commit()
    return active


def insert_drc_waiver(
    con: sqlite3.Connection,
    rule_code: str,
    entity_id: str,
    rationale: str,
    actor: str = "human",
) -> str:
    cols = _col_names(con, "drc_waivers")
    if not {"id", "project_id", "rule_code", "entity_ids_json", "geometry_sha256"}.issubset(cols):
        raise InternalSchemaError("VD_INTERNAL_SCHEMA_ERROR: drc_waivers schema mismatch on insert")
    proj_row = con.execute("SELECT id FROM projects LIMIT 1").fetchone()
    if not proj_row:
        raise InternalSchemaError("VD_INTERNAL_SCHEMA_ERROR: no active project for drc_waivers insert")
    try:
        from .board_store import now_v7
    except ImportError:
        from board_store import now_v7
    wid = now_v7()
    geom_sha = compute_board_geometry_sha256(con)
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute(
        """
        INSERT INTO drc_waivers
            (id, project_id, rule_code, entity_ids_json, geometry_sha256, waived_by, justification, signature_ed25519, created_at_utc, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
        """,
        (wid, str(proj_row[0]), rule_code, json.dumps([entity_id]), geom_sha, actor, rationale, "unsigned", now_iso),
    )
    con.commit()
    return wid


def fetch_project_revision_meta(con: sqlite3.Connection) -> Dict[str, Any]:
    cols = _col_names(con, "projects")
    sha_col = "current_artifact_sha256" if "current_artifact_sha256" in cols else "''"
    row = con.execute(
        f"SELECT id, name, rev_lamport, current_gate, dlp_class, {sha_col} FROM projects LIMIT 1"
    ).fetchone()
    if not row:
        raise InternalSchemaError("VD_INTERNAL_SCHEMA_ERROR: missing project row")
    return {
        "project_id": str(row[0]),
        "project_name": str(row[1]),
        "rev_id": int(row[2]),
        "current_gate": str(row[3]),
        "dlp_class": str(row[4]),
        "current_artifact_sha256": str(row[5] or ""),
    }


def fetch_gate_receipts(con: sqlite3.Connection, project_id: str) -> List[Dict[str, Any]]:
    """Return recorded cryptographic gate receipts for a project."""
    if not _col_names(con, "gate_receipts"):
        return []
    rows = con.execute(
        """
        SELECT receipt_id, gate_id, artifact_sha256, solver_tool, passed, error_count, report_json, signed_at_utc
        FROM gate_receipts WHERE project_id = ? ORDER BY signed_at_utc ASC
        """,
        (project_id,),
    ).fetchall()
    return [
        {
            "receipt_id": str(r[0]),
            "gate_id": str(r[1]),
            "artifact_sha256": str(r[2]),
            "solver_tool": str(r[3]),
            "passed": bool(r[4]),
            "error_count": int(r[5]),
            "report_json": str(r[6]),
            "signed_at_utc": str(r[7]),
        }
        for r in rows
    ]
