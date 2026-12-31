"""Deterministic Plain-Text Git Truth (vajra.toml + locks.toml) & Lock Reconciliation (<300 LOC)."""

from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import tomllib
from typing import Any, Dict, List

try:
    from .security.safe_io import atomic_write_text
except ImportError:
    from security.safe_io import atomic_write_text  # type: ignore[no-redef]


def _toml_str(val: str) -> str:
    escaped = str(val).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _entity_digest(kind: str, row: Dict[str, Any]) -> str:
    payload = json.dumps({"k": kind, **row}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def serialize_git_truth(con: sqlite3.Connection, project_dir: pathlib.Path) -> Dict[str, Any]:
    """Writes deterministic vajra.toml and locks.toml with integer nm/mdeg coordinates and zero timestamps."""
    proj = con.execute("SELECT id, name, rev_lamport, current_gate, dlp_class FROM projects LIMIT 1").fetchone()
    if not proj:
        raise ValueError("Missing active project row")
    proj_id, proj_name, rev_lamport, gate, dlp = str(proj[0]), str(proj[1]), int(proj[2]), str(proj[3]), str(proj[4])

    comps = con.execute(
        "SELECT id, refdes, value_str, COALESCE(mpn, ''), package_name, x_nm, y_nm, rot_mdeg, side, provenance, locked "
        "FROM components WHERE COALESCE(deleted, 0) = 0 ORDER BY refdes, id"
    ).fetchall()
    nets = con.execute(
        "SELECT id, name, nominal_voltage_v, signal_role, locked FROM nets ORDER BY name, id"
    ).fetchall()
    traces = con.execute(
        "SELECT t.id, COALESCE(n.name, ''), t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm, t.locked "
        "FROM traces t LEFT JOIN nets n ON n.id = t.net_id WHERE COALESCE(t.deleted, 0) = 0 ORDER BY t.id"
    ).fetchall()
    vias = con.execute(
        "SELECT v.id, COALESCE(n.name, ''), v.x_nm, v.y_nm, v.drill_nm, v.diameter_nm, v.start_layer, v.end_layer, v.locked "
        "FROM vias v LEFT JOIN nets n ON n.id = v.net_id WHERE COALESCE(v.deleted, 0) = 0 ORDER BY v.id"
    ).fetchall()

    v_lines = [
        "# Vajra-Dhir Plain-Text Hardware Truth Manifest (Deterministic i64 nm / i32 mdeg)",
        "schema_version = 1",
        "",
        "[project]",
        f"id = {_toml_str(proj_id)}",
        f"name = {_toml_str(proj_name)}",
        f"rev_lamport = {rev_lamport}",
        f"current_gate = {_toml_str(gate)}",
        f"dlp_class = {_toml_str(dlp)}",
        "",
    ]

    l_lines = [
        "# Vajra-Dhir Human Lock Manifest — Automated tools and external edits must respect locked=1 entities",
        "schema_version = 1",
        "",
    ]

    locked_entries = 0
    for cid, ref, val, mpn, pkg, x, y, rot, side, prov, locked in comps:
        v_lines.extend([
            "[[components]]",
            f"id = {_toml_str(cid)}",
            f"refdes = {_toml_str(ref)}",
            f"value = {_toml_str(val)}",
            f"mpn = {_toml_str(mpn)}",
            f"package = {_toml_str(pkg)}",
            f"x_nm = {int(x)}",
            f"y_nm = {int(y)}",
            f"rot_mdeg = {int(rot)}",
            f"side = {_toml_str(side)}",
            f"provenance = {_toml_str(prov)}",
            f"locked = {'true' if locked else 'false'}",
            "",
        ])
        if locked:
            locked_entries += 1
            dig = _entity_digest("component", {"id": cid, "x_nm": int(x), "y_nm": int(y), "rot_mdeg": int(rot), "side": side})
            l_lines.extend([
                "[[locked_entities]]",
                f"kind = {_toml_str('component')}",
                f"id = {_toml_str(cid)}",
                f"label = {_toml_str(ref)}",
                f"x_nm = {int(x)}",
                f"y_nm = {int(y)}",
                f"rot_mdeg = {int(rot)}",
                f"side = {_toml_str(side)}",
                f"sha256 = {_toml_str(dig)}",
                "",
            ])

    for nid, nname, vnom, role, nlock in nets:
        v_lines.extend([
            "[[nets]]",
            f"id = {_toml_str(nid)}",
            f"name = {_toml_str(nname)}",
            f"signal_role = {_toml_str(role or 'generic')}",
            f"nominal_voltage_mv = {int(round(float(vnom) * 1000)) if vnom is not None else -1}",
            f"locked = {'true' if nlock else 'false'}",
            "",
        ])

    for tid, nname, layer, x1, y1, x2, y2, w, tlock in traces:
        v_lines.extend([
            "[[traces]]",
            f"id = {_toml_str(tid)}",
            f"net = {_toml_str(nname)}",
            f"layer = {_toml_str(layer)}",
            f"x1_nm = {int(x1)}",
            f"y1_nm = {int(y1)}",
            f"x2_nm = {int(x2)}",
            f"y2_nm = {int(y2)}",
            f"width_nm = {int(w)}",
            f"locked = {'true' if tlock else 'false'}",
            "",
        ])
        if tlock:
            locked_entries += 1
            dig = _entity_digest("trace", {"id": tid, "layer": layer, "x1_nm": int(x1), "y1_nm": int(y1), "x2_nm": int(x2), "y2_nm": int(y2), "width_nm": int(w)})
            l_lines.extend([
                "[[locked_entities]]",
                f"kind = {_toml_str('trace')}",
                f"id = {_toml_str(tid)}",
                f"label = {_toml_str(f'{nname}:{layer}')}",
                f"sha256 = {_toml_str(dig)}",
                "",
            ])

    for vid, nname, vx, vy, drill, dia, sl, el, vlock in vias:
        v_lines.extend([
            "[[vias]]",
            f"id = {_toml_str(vid)}",
            f"net = {_toml_str(nname)}",
            f"x_nm = {int(vx)}",
            f"y_nm = {int(vy)}",
            f"drill_nm = {int(drill)}",
            f"diameter_nm = {int(dia)}",
            f"start_layer = {_toml_str(sl)}",
            f"end_layer = {_toml_str(el)}",
            f"locked = {'true' if vlock else 'false'}",
            "",
        ])
        if vlock:
            locked_entries += 1
            dig = _entity_digest("via", {"id": vid, "x_nm": int(vx), "y_nm": int(vy), "drill_nm": int(drill), "diameter_nm": int(dia)})
            l_lines.extend([
                "[[locked_entities]]",
                f"kind = {_toml_str('via')}",
                f"id = {_toml_str(vid)}",
                f"label = {_toml_str(nname)}",
                f"sha256 = {_toml_str(dig)}",
                "",
            ])

    project_dir.mkdir(parents=True, exist_ok=True)
    vajra_path = project_dir / "vajra.toml"
    locks_path = project_dir / "locks.toml"
    vajra_text = "\n".join(v_lines)
    locks_text = "\n".join(l_lines)
    atomic_write_text(vajra_path, vajra_text)
    atomic_write_text(locks_path, locks_text)
    return {
        "ok": True,
        "vajra_toml": str(vajra_path),
        "locks_toml": str(locks_path),
        "vajra_sha256": hashlib.sha256(vajra_text.encode("utf-8")).hexdigest(),
        "locks_sha256": hashlib.sha256(locks_text.encode("utf-8")).hexdigest(),
        "locked_count": locked_entries,
        "component_count": len(comps),
        "trace_count": len(traces),
        "via_count": len(vias),
    }


def reconcile_external_locks(con: sqlite3.Connection, project_dir: pathlib.Path) -> Dict[str, Any]:
    """Detects external edits colliding with locks.toml BEFORE silent overwrite."""
    locks_path = project_dir / "locks.toml"
    if not locks_path.is_file():
        return {"ok": True, "conflicts": [], "checked": 0}

    data = tomllib.loads(locks_path.read_text(encoding="utf-8"))
    locked = data.get("locked_entities") or []
    conflicts: List[Dict[str, Any]] = []

    for ent in locked:
        kind = str(ent.get("kind") or "")
        eid = str(ent.get("id") or "")
        expected = str(ent.get("sha256") or "")
        label = str(ent.get("label") or eid)
        if kind == "component":
            row = con.execute(
                "SELECT x_nm, y_nm, rot_mdeg, side, COALESCE(deleted, 0) FROM components WHERE id = ?",
                (eid,),
            ).fetchone()
            if not row or int(row[4]) == 1:
                conflicts.append({"kind": kind, "id": eid, "label": label, "reason": "DELETED_OR_MISSING_LOCKED_ENTITY"})
                continue
            cur_dig = _entity_digest("component", {"id": eid, "x_nm": int(row[0]), "y_nm": int(row[1]), "rot_mdeg": int(row[2]), "side": str(row[3])})
            if cur_dig != expected:
                conflicts.append({"kind": kind, "id": eid, "label": label, "reason": "MODIFIED_LOCKED_COORDINATES", "expected_sha256": expected, "actual_sha256": cur_dig})
        elif kind == "trace":
            row = con.execute(
                "SELECT layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, COALESCE(deleted, 0) FROM traces WHERE id = ?",
                (eid,),
            ).fetchone()
            if not row or int(row[6]) == 1:
                conflicts.append({"kind": kind, "id": eid, "label": label, "reason": "DELETED_OR_MISSING_LOCKED_TRACE"})
                continue
            cur_dig = _entity_digest("trace", {"id": eid, "layer": str(row[0]), "x1_nm": int(row[1]), "y1_nm": int(row[2]), "x2_nm": int(row[3]), "y2_nm": int(row[4]), "width_nm": int(row[5])})
            if cur_dig != expected:
                conflicts.append({"kind": kind, "id": eid, "label": label, "reason": "MODIFIED_LOCKED_TRACE", "expected_sha256": expected, "actual_sha256": cur_dig})
        elif kind == "via":
            row = con.execute(
                "SELECT x_nm, y_nm, drill_nm, diameter_nm, COALESCE(deleted, 0) FROM vias WHERE id = ?",
                (eid,),
            ).fetchone()
            if not row or int(row[4]) == 1:
                conflicts.append({"kind": kind, "id": eid, "label": label, "reason": "DELETED_OR_MISSING_LOCKED_VIA"})
                continue
            cur_dig = _entity_digest("via", {"id": eid, "x_nm": int(row[0]), "y_nm": int(row[1]), "drill_nm": int(row[2]), "diameter_nm": int(row[3])})
            if cur_dig != expected:
                conflicts.append({"kind": kind, "id": eid, "label": label, "reason": "MODIFIED_LOCKED_VIA", "expected_sha256": expected, "actual_sha256": cur_dig})

    if conflicts:
        return {
            "ok": False,
            "error_code": "LOCK_CONFLICT",
            "conflicts": conflicts,
            "checked": len(locked),
            "resolution_options": ["restore_locked_from_truth", "accept_external_override"],
        }
    return {"ok": True, "conflicts": [], "checked": len(locked)}
