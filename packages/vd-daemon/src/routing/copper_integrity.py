"""Fail-closed human-locked copper snapshot & pre-promotion integrity verifier."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import pathlib
import sqlite3
from typing import Any

try:
    from ..kicad_bridge import sync_kicad_pcb_to_hwir
    from ..kicad_routes import _BRIDGE
except ImportError:
    from kicad_bridge import sync_kicad_pcb_to_hwir  # type: ignore[no-redef]
    from kicad_routes import _BRIDGE  # type: ignore[no-redef]

from .geometry_snapshot import (
    _extract_copper_geometry,
    _hash_copper_zone,
    _hash_segment,
    _hash_via,
)


class CopperLockError(RuntimeError):
    """Raised when locked HW-IR copper cannot be matched or preserved cleanly."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


def snapshot_locked_copper(
    con: sqlite3.Connection | None,
    pcb_path: pathlib.Path,
    *,
    strict_hwir_match: bool = True,
) -> dict[str, Any]:
    """
    Snapshots canonical multiset SHA-256 hashes of all `locked = 1` traces/arcs, vias,
    copper zones, and components in HW-IR, failing closed (`LOCK_SNAPSHOT_MISMATCH`)
    if any locked HW-IR entity is missing or modified on the live `.kicad_pcb`.
    """
    locked_trace_hashes: dict[str, str] = {}
    locked_via_hashes: dict[str, str] = {}
    locked_zone_hashes: dict[str, str] = {}
    locked_comp_hashes: dict[str, str] = {}
    locked_nets: set[str] = set()
    locked_refs: set[str] = set()

    pcb_segs, pcb_vias, pcb_zones, _ = _extract_copper_geometry(pcb_path)
    pre_seg_counts = Counter(_hash_segment(s) for s in pcb_segs)
    pre_via_counts = Counter(_hash_via(v) for v in pcb_vias)
    pre_zone_counts = Counter(_hash_copper_zone(z) for z in pcb_zones)

    expected_seg_counts: Counter[str] = Counter()
    expected_via_counts: Counter[str] = Counter()
    expected_zone_counts: Counter[str] = Counter()
    missing_locked: list[str] = []

    if con is not None:
        sync_kicad_pcb_to_hwir(con, pcb_path, actor_kind="import", echo_ring=_BRIDGE.echo_ring)

        rows = con.execute(
            """
            SELECT t.id, n.name, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm
            FROM traces t JOIN nets n ON t.net_id = n.id
            WHERE t.locked = 1 AND COALESCE(t.deleted, 0) = 0
              AND EXISTS (SELECT 1 FROM external_id_map m WHERE m.hwir_uuid = t.id AND m.external_system = 'kicad_pcb')
            """
        ).fetchall()
        avail_segs = Counter(pre_seg_counts)
        for tid, nname, layer, x1, y1, x2, y2, w in rows:
            seg_obj = {
                "layer": str(layer),
                "x1_nm": int(x1),
                "y1_nm": int(y1),
                "x2_nm": int(x2),
                "y2_nm": int(y2),
                "width_nm": int(w),
                "net_name": str(nname),
            }
            h = _hash_segment(seg_obj)
            if avail_segs[h] > 0:
                avail_segs[h] -= 1
                locked_trace_hashes[str(tid)] = h
                expected_seg_counts[h] += 1
                locked_nets.add(str(nname))
            else:
                missing_locked.append(f"trace:{tid}({nname}@{layer})")

        v_cols = {str(r[1]) for r in con.execute("PRAGMA table_info(vias)").fetchall()}
        sl_expr = "v.start_layer" if "start_layer" in v_cols else "'F.Cu'"
        el_expr = "v.end_layer" if "end_layer" in v_cols else "'B.Cu'"
        v_rows = con.execute(
            f"""
            SELECT v.id, n.name, v.x_nm, v.y_nm, v.diameter_nm, v.drill_nm, {sl_expr}, {el_expr}
            FROM vias v JOIN nets n ON v.net_id = n.id
            WHERE v.locked = 1 AND COALESCE(v.deleted, 0) = 0
              AND EXISTS (SELECT 1 FROM external_id_map m WHERE m.hwir_uuid = v.id AND m.external_system = 'kicad_pcb')
            """
        ).fetchall()
        avail_vias = Counter(pre_via_counts)
        for vid, nname, vx, vy, vsz, vdr, sl, el in v_rows:
            via_obj = {
                "x_nm": int(vx),
                "y_nm": int(vy),
                "size_nm": int(vsz),
                "drill_nm": int(vdr),
                "start_layer": str(sl),
                "end_layer": str(el),
                "net_name": str(nname),
            }
            vh = _hash_via(via_obj)
            if avail_vias[vh] > 0:
                avail_vias[vh] -= 1
                locked_via_hashes[str(vid)] = vh
                expected_via_counts[vh] += 1
                locked_nets.add(str(nname))
            else:
                missing_locked.append(f"via:{vid}({nname}@{sl}-{el})")

        has_zones = bool(
            con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='copper_zones'").fetchone()
        )
        if has_zones:
            z_cols = {str(r[1]) for r in con.execute("PRAGMA table_info(copper_zones)").fetchall()}
            if "locked" in z_cols:
                prio_expr = "z.priority" if "priority" in z_cols else "0"
                clr_expr = "z.clearance_nm" if "clearance_nm" in z_cols else "200000"
                zkind_expr = "z.zone_kind" if "zone_kind" in z_cols else "'pour'"
                del_pred = "COALESCE(z.deleted, 0) = 0" if "deleted" in z_cols else "1 = 1"
                z_rows = con.execute(
                    f"""
                    SELECT z.id, COALESCE(n.name, ''), z.layer_name, {zkind_expr}, z.polygon_nm_json, {prio_expr}, {clr_expr}
                    FROM copper_zones z LEFT JOIN nets n ON z.net_id = n.id
                    WHERE z.locked = 1 AND {del_pred}
                      AND EXISTS (SELECT 1 FROM external_id_map m WHERE m.hwir_uuid = z.id AND m.external_system = 'kicad_pcb')
                    """
                ).fetchall()
            else:
                z_rows = []
            avail_zones = Counter(pre_zone_counts)
            for zid, nname, layer, zkind, poly_json, prio, clr in z_rows:
                zone_obj = {
                    "layer": str(layer),
                    "zone_kind": str(zkind),
                    "net_name": str(nname),
                    "priority": int(prio),
                    "clearance_nm": int(clr),
                    "polygon_nm": json.loads(poly_json or "[]"),
                }
                zh = _hash_copper_zone(zone_obj)
                if avail_zones[zh] > 0:
                    avail_zones[zh] -= 1
                    locked_zone_hashes[str(zid)] = zh
                    expected_zone_counts[zh] += 1
                    if nname:
                        locked_nets.add(str(nname))
                else:
                    missing_locked.append(f"zone:{zid}({layer})")

        c_rows = con.execute(
            "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side FROM components WHERE locked = 1 AND COALESCE(deleted, 0) = 0"
        ).fetchall()
        for cid, ref, x, y, rot, side in c_rows:
            ch = hashlib.sha256(f"cmp:{ref}:{x}:{y}:{rot}:{side}".encode()).hexdigest()
            locked_comp_hashes[str(cid)] = ch
            locked_refs.add(str(ref))

        if strict_hwir_match and missing_locked:
            raise CopperLockError(
                "LOCK_SNAPSHOT_MISMATCH",
                f"LOCK_SNAPSHOT_MISMATCH: locked HW-IR copper entity missing or desynced from {pcb_path.name}: {', '.join(missing_locked)}",
            )

    return {
        "trace_hashes": locked_trace_hashes,
        "via_hashes": locked_via_hashes,
        "zone_hashes": locked_zone_hashes,
        "component_hashes": locked_comp_hashes,
        "expected_trace_counts": dict(expected_seg_counts),
        "expected_via_counts": dict(expected_via_counts),
        "expected_zone_counts": dict(expected_zone_counts),
        "locked_nets": sorted(locked_nets),
        "locked_refs": sorted(locked_refs),
    }


def verify_locked_copper_integrity(
    snapshot: dict[str, Any], pcb_path: pathlib.Path
) -> tuple[bool, str | None]:
    """Cryptographically verifies canonical multiset preservation of all locked traces, arcs, vias, and copper zones."""
    segs, vias, zones, _ = _extract_copper_geometry(pcb_path)
    present_seg_counts = Counter(_hash_segment(s) for s in segs)
    present_via_counts = Counter(_hash_via(v) for v in vias)
    present_zone_counts = Counter(_hash_copper_zone(z) for z in zones)

    expected_segs = snapshot.get("expected_trace_counts") or dict(
        Counter(snapshot.get("trace_hashes", {}).values())
    )
    for expected_hash, req_cnt in expected_segs.items():
        if present_seg_counts[expected_hash] < int(req_cnt):
            return (
                False,
                f"COPPER_LOCK_VIOLATION: locked trace/arc sha256={expected_hash[:12]} missing or mutated (expected count {req_cnt}, found {present_seg_counts[expected_hash]})",
            )

    expected_vias = snapshot.get("expected_via_counts") or dict(
        Counter(snapshot.get("via_hashes", {}).values())
    )
    for expected_hash, req_cnt in expected_vias.items():
        if present_via_counts[expected_hash] < int(req_cnt):
            return (
                False,
                f"COPPER_LOCK_VIOLATION: locked via sha256={expected_hash[:12]} missing or layer-span modified (expected {req_cnt}, found {present_via_counts[expected_hash]})",
            )

    expected_zones = snapshot.get("expected_zone_counts") or dict(
        Counter(snapshot.get("zone_hashes", {}).values())
    )
    for expected_hash, req_cnt in expected_zones.items():
        if present_zone_counts[expected_hash] < int(req_cnt):
            return (
                False,
                f"COPPER_LOCK_VIOLATION: locked copper zone sha256={expected_hash[:12]} missing or modified (expected {req_cnt}, found {present_zone_counts[expected_hash]})",
            )

    return True, None


def lock_trace_segment_in_hwir(
    con: sqlite3.Connection,
    pcb_path: pathlib.Path,
    net_name: str | None = None,
    trace_id: str | None = None,
    locked: bool = True,
) -> dict[str, Any]:
    """Locks or unlocks a critical hand-routed trace in HW-IR cleanly with human provenance."""
    sync_kicad_pcb_to_hwir(con, pcb_path, actor_kind="human", echo_ring=_BRIDGE.echo_ring)
    cur = con.cursor()
    if trace_id:
        row = cur.execute(
            "SELECT t.id, n.name, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm "
            "FROM traces t JOIN nets n ON t.net_id = n.id WHERE t.id = ? AND COALESCE(t.deleted,0)=0",
            (trace_id,),
        ).fetchone()
    elif net_name:
        row = cur.execute(
            "SELECT t.id, n.name, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm "
            "FROM traces t JOIN nets n ON t.net_id = n.id WHERE n.name = ? AND COALESCE(t.deleted,0)=0 LIMIT 1",
            (net_name,),
        ).fetchone()
    else:
        row = cur.execute(
            "SELECT t.id, n.name, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm "
            "FROM traces t JOIN nets n ON t.net_id = n.id "
            "JOIN external_id_map m ON m.hwir_uuid = t.id AND m.external_system = 'kicad_pcb' "
            "WHERE COALESCE(t.deleted,0)=0 LIMIT 1"
        ).fetchone()
        if not row:
            row = cur.execute(
                "SELECT t.id, n.name, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm "
                "FROM traces t JOIN nets n ON t.net_id = n.id WHERE COALESCE(t.deleted,0)=0 LIMIT 1"
            ).fetchone()

    if not row:
        return {"ok": False, "error": "No matching trace segment found in HW-IR"}

    tid, rnet, layer, x1, y1, x2, y2, w = row
    try:
        cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        cur.execute(
            "UPDATE traces SET locked = ?, provenance = 'human', rev_lamport = rev_lamport + 1 WHERE id = ?",
            (1 if locked else 0, tid),
        )
        con.commit()
    finally:
        cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
        con.commit()
    h = _hash_segment(
        {
            "layer": str(layer),
            "x1_nm": int(x1),
            "y1_nm": int(y1),
            "x2_nm": int(x2),
            "y2_nm": int(y2),
            "width_nm": int(w),
            "net_name": str(rnet),
        }
    )
    return {
        "ok": True,
        "trace_id": str(tid),
        "net_name": str(rnet),
        "layer": str(layer),
        "x1_nm": int(x1),
        "y1_nm": int(y1),
        "x2_nm": int(x2),
        "y2_nm": int(y2),
        "width_nm": int(w),
        "locked": bool(locked),
        "sha256": h,
    }
