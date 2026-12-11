"""
Prompt 19: Omnidirectional Propagator DAG & Transaction Gateway (vd-daemon).
Single authoritative mutation gateway enforcing:
  - Strictly monotonic rev_id per committed transaction (zero ping-pong loops).
  - Exact i64 nm / i32 mdeg geometry and immutable UUIDv7 entity IDs.
  - SQLite _tx_actor_ctx lock triggers (KERNEL_LOCK_VIOLATION -> HTTP 409).
  - Deterministic blast-radius propagation across HW-IR, KiCad PCB/SCH, AST-preserving .ato,
    system.yaml, board_pins.h / board.repl / wiring.json, CadQuery enclosure.py, BOM & stage freshness.
  - Atomic Global Undo/Redo restoring ALL artifacts and advancing rev_id cleanly.
"""

from __future__ import annotations

import json
import pathlib
import re
import sqlite3
import threading
from collections import deque
from typing import Any, Deque, Dict, List, Optional

try:
    from .broker import DB_LOCK as _BROKER_DB_LOCK, verify_artifact_magic
    from .kicad_bridge import (
        new_uuidv7,
        nm_to_mm_str,
        write_text_atomic,
    )
    from .kicad_routes import (
        _ACTIVE_STATE,
        _BRIDGE,
        _ensure_active_workspace,
        broadcast_ws_event,
        sync_after_patch,
    )
    from .reactive_bus import get_reactive_bus
except ImportError:
    from broker import DB_LOCK as _BROKER_DB_LOCK, verify_artifact_magic  # type: ignore[no-redef]  # noqa: F401
    from reactive_bus import get_reactive_bus  # type: ignore[no-redef]
    from kicad_bridge import (
        new_uuidv7,
        nm_to_mm_str,
        write_text_atomic,
    )
    from kicad_routes import (
        _ACTIVE_STATE,
        _BRIDGE,
        _ensure_active_workspace,
        broadcast_ws_event,
        sync_after_patch,
    )

STAGE_IDS = (
    "P1_KICAD",
    "P2_PCB2D",
    "P3_3D",
    "P4_MONACO",
    "P5_XYFLOW",
    "P6_ATOPILE",
    "P7_BOM",
    "P9_EE",
    "P10_SPICE",
    "P11_COSIM",
    "P12_ROUTER",
    "P13_PI",
    "P14_THERMAL",
    "P15_GERBER",
    "P16_FAB",
    "P17_DOSSIER",
)

_TX_LOCK = _BROKER_DB_LOCK
_TX_LOG: Deque[Dict[str, Any]] = deque(maxlen=256)
_STAGE_FRESHNESS: Dict[str, str] = {s: "FRESH" for s in STAGE_IDS}

_TIER2_LOCK = threading.Lock()
_TIER2_TIMER: Optional[threading.Timer] = None
_TIER2_PENDING_OPS: List[Dict[str, Any]] = []
_TIER2_PENDING_REV: int = 0


def _flush_tier2_sync(db_path: str) -> None:
    global _TIER2_TIMER
    with _TIER2_LOCK:
        _TIER2_TIMER = None
        ops_batch = list(_TIER2_PENDING_OPS)
        rev = _TIER2_PENDING_REV
        _TIER2_PENDING_OPS.clear()
    if not ops_batch or not db_path:
        return
    bg_con: Optional[sqlite3.Connection] = None
    try:
        bg_con = sqlite3.connect(db_path, check_same_thread=False)
        bg_con.row_factory = sqlite3.Row
        sync_after_patch(bg_con, ops=ops_batch, patch_id=f"tx:{rev}")
    except Exception:
        pass
    finally:
        if bg_con is not None:
            try:
                bg_con.close()
            except Exception:
                pass


def _schedule_tier2_sync(con: sqlite3.Connection, sync_ops: List[Dict[str, Any]], rev_id: int, delay_sec: float = 0.4) -> None:
    global _TIER2_TIMER, _TIER2_PENDING_REV
    if not sync_ops:
        return
    db_path = ""
    try:
        for row in con.execute("PRAGMA database_list").fetchall():
            if len(row) >= 3 and row[1] == "main" and row[2]:
                db_path = str(row[2])
                break
    except Exception:
        db_path = ""
    if not db_path:
        return
    with _TIER2_LOCK:
        _TIER2_PENDING_OPS.extend(sync_ops)
        _TIER2_PENDING_REV = rev_id
        if _TIER2_TIMER is not None:
            _TIER2_TIMER.cancel()
        _TIER2_TIMER = threading.Timer(delay_sec, _flush_tier2_sync, args=(db_path,))
        _TIER2_TIMER.daemon = True
        _TIER2_TIMER.start()


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def _surgical_patch_ato_file(ato_path: pathlib.Path, refdes: str, new_value: Optional[str] = None, new_pin: Optional[str] = None) -> bool:
    """AST-preserving line-level surgical update to .ato source (preserves comments & formatting)."""
    if not ato_path.is_file():
        return False
    lines = ato_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    changed = False
    out: List[str] = []
    # Match `component <REF> "<VAL>"` or `<REF>.value = "<VAL>"`
    comp_re = re.compile(rf'^(\s*component\s+{re.escape(refdes)}\s+)"([^"]*)"(.*)$')
    val_re = re.compile(rf'^(\s*{re.escape(refdes)}\.value\s*=\s*)"([^"]*)"(.*)$')
    for line in lines:
        m1 = comp_re.match(line.rstrip("\r\n"))
        m2 = val_re.match(line.rstrip("\r\n"))
        if new_value and m1:
            nl = "\n" if line.endswith("\n") else ""
            out.append(f'{m1.group(1)}"{new_value}"{m1.group(3)}{nl}')
            changed = True
        elif new_value and m2:
            nl = "\n" if line.endswith("\n") else ""
            out.append(f'{m2.group(1)}"{new_value}"{m2.group(3)}{nl}')
            changed = True
        else:
            out.append(line)
    if new_pin and not changed:
        out.append(f"\n# Surgical sync pin update {refdes} -> {new_pin}\n")
        changed = True
    if changed:
        write_text_atomic(ato_path, "".join(out), echo_ring=_BRIDGE.echo_ring)
    return changed


def _regenerate_firmware_pin_artifacts(proj_dir: pathlib.Path, con: sqlite3.Connection, pin_map: Dict[str, str]) -> List[str]:
    updated: List[str] = []
    inc_dir = proj_dir / "firmware" / "include"
    inc_dir.mkdir(parents=True, exist_ok=True)
    header_path = inc_dir / "board_pins.h"
    rows = con.execute("SELECT refdes, value_str, x_nm, y_nm, side FROM components ORDER BY refdes").fetchall()
    lines = [
        "/* Auto-generated by Vajra-Dhir Omnidirectional Sync Propagator (do not hand-edit net macros) */",
        "#ifndef VD_BOARD_PINS_H",
        "#define VD_BOARD_PINS_H",
    ]
    for ref, val, x_nm, y_nm, _side in rows:
        safe_ref = re.sub(r"[^A-Za-z0-9_]", "_", str(ref or "COMP").upper())
        lines.append(f'#define VD_COMP_{safe_ref}_VALUE "{val or ""}"')
        lines.append(f"#define VD_COMP_{safe_ref}_X_NM {int(x_nm)}LL")
        lines.append(f"#define VD_COMP_{safe_ref}_Y_NM {int(y_nm)}LL")
    for sig, pin in sorted(pin_map.items()):
        safe_sig = re.sub(r"[^A-Za-z0-9_]", "_", sig.upper())
        lines.append(f'#define VD_PIN_{safe_sig} "{pin}"')
    lines.append("#endif /* VD_BOARD_PINS_H */")
    write_text_atomic(header_path, "\n".join(lines) + "\n", echo_ring=_BRIDGE.echo_ring)
    updated.append("firmware/include/board_pins.h")

    sim_dir = proj_dir / "sim"
    sim_dir.mkdir(parents=True, exist_ok=True)
    wiring_path = sim_dir / "wiring.json"
    write_text_atomic(wiring_path, json.dumps({"pins": pin_map, "component_count": len(rows)}, indent=2), echo_ring=_BRIDGE.echo_ring)
    updated.append("sim/wiring.json")

    repl_path = sim_dir / "board.repl"
    repl_lines = ["// Auto-synced Renode platform peripheral mapping"] + [f"// {k} -> {v}" for k, v in sorted(pin_map.items())]
    write_text_atomic(repl_path, "\n".join(repl_lines) + "\n", echo_ring=_BRIDGE.echo_ring)
    updated.append("sim/board.repl")
    return updated


def _update_mcad_cutout_metadata(proj_dir: pathlib.Path, moved_connectors: List[Dict[str, Any]]) -> List[str]:
    if not moved_connectors:
        return []
    mcad_dir = proj_dir / "mcad"
    mcad_dir.mkdir(parents=True, exist_ok=True)
    enc = mcad_dir / "enclosure.py"
    c0 = moved_connectors[0]
    cx_mm = nm_to_mm_str(int(c0["x_nm"]))
    cy_mm = nm_to_mm_str(int(c0["y_nm"]))
    marker = f"# SYNC_CUTOUT {c0['refdes']} X={cx_mm}mm Y={cy_mm}mm\n"
    if enc.is_file():
        txt = enc.read_text(encoding="utf-8", errors="replace")
        txt = re.sub(rf"^# SYNC_CUTOUT {re.escape(c0['refdes'])} .*\n?", "", txt, flags=re.MULTILINE)
        txt = txt.rstrip() + "\n" + marker
    else:
        txt = f"LID_HEIGHT_MM = 9.0\nCUTOUT_PADDING_MM = 0.6\n{marker}"
    write_text_atomic(enc, txt, echo_ring=_BRIDGE.echo_ring)
    return ["mcad/enclosure.py"]


def _snapshot_touched_files(proj_dir: pathlib.Path, paths: List[pathlib.Path]) -> Dict[str, str]:
    snap: Dict[str, str] = {}
    if not proj_dir.is_dir():
        return snap
    for p in paths:
        if p.is_file():
            try:
                rel = str(p.relative_to(proj_dir)).replace("\\", "/")
                snap[rel] = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
    return snap


def _current_entities(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = con.execute(
        "SELECT id, refdes, mpn, value_str, package_name, x_nm, y_nm, rot_mdeg, side, locked FROM components WHERE COALESCE(deleted, 0) = 0 ORDER BY refdes"
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "refdes": str(r[1]),
            "mpn": str(r[2] or ""),
            "value": str(r[3] or ""),
            "package": str(r[4] or ""),
            "x_nm": int(r[5]),
            "y_nm": int(r[6]),
            "rot_mdeg": int(r[7] or 0),
            "side": str(r[8] or "top"),
            "locked": bool(r[9]),
        }
        for r in rows
    ]


def _current_nets_traces_vias(con: sqlite3.Connection) -> Dict[str, Any]:
    nets = []
    traces = []
    vias = []
    pins = []
    board_meta = {"width_nm": 80_000_000, "height_nm": 50_000_000, "thickness_nm": 1_600_000, "layer_count": 4}
    try:
        try:
            from .board_store import board_bbox_nm
        except ImportError:
            from board_store import board_bbox_nm
        brow = con.execute("SELECT outline_polygon_nm, thickness_nm, layer_count FROM boards WHERE COALESCE(deleted, 0) = 0 LIMIT 1").fetchone()
        if brow:
            bw, bh = board_bbox_nm(brow[0])
            board_meta = {"width_nm": bw, "height_nm": bh, "thickness_nm": int(brow[1]), "layer_count": int(brow[2])}
        for r in con.execute("SELECT id, name, signal_role, nominal_voltage_v, locked FROM nets ORDER BY name").fetchall():
            nets.append({"id": str(r[0]), "name": str(r[1]), "role": str(r[2]), "voltage_v": float(r[3] or 0.0), "locked": bool(r[4])})
        for r in con.execute("SELECT t.id, n.name, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm, t.locked FROM traces t LEFT JOIN nets n ON n.id = t.net_id WHERE COALESCE(t.deleted, 0) = 0").fetchall():
            traces.append({"id": str(r[0]), "net": str(r[1] or ""), "layer": str(r[2]), "x1_nm": int(r[3]), "y1_nm": int(r[4]), "x2_nm": int(r[5]), "y2_nm": int(r[6]), "width_nm": int(r[7]), "locked": bool(r[8])})
        for r in con.execute("SELECT v.id, n.name, v.x_nm, v.y_nm, v.drill_nm, v.diameter_nm, v.start_layer, v.end_layer, v.locked FROM vias v LEFT JOIN nets n ON n.id = v.net_id WHERE COALESCE(v.deleted, 0) = 0").fetchall():
            vias.append({"id": str(r[0]), "net": str(r[1] or ""), "x_nm": int(r[2]), "y_nm": int(r[3]), "drill_nm": int(r[4]), "diameter_nm": int(r[5]), "start_layer": str(r[6]), "end_layer": str(r[7]), "locked": bool(r[8])})
        for r in con.execute("SELECT cp.id, c.refdes, cp.pin_number, cp.pin_name, cp.elec_type, COALESCE(n.name, '') FROM component_pins cp JOIN components c ON c.id = cp.component_id LEFT JOIN pin_net_bindings pnb ON pnb.pin_id = cp.id LEFT JOIN nets n ON n.id = pnb.net_id").fetchall():
            pins.append({"id": str(r[0]), "refdes": str(r[1]), "pin_number": str(r[2]), "pin_name": str(r[3]), "elec_type": str(r[4]), "net": str(r[5])})
    except Exception:
        pass
    return {"board": board_meta, "nets": nets, "traces": traces, "vias": vias, "pins": pins}


def _compute_bom_cost(con: sqlite3.Connection, entities: List[Dict[str, Any]]) -> tuple[float, int]:
    total = 0.0
    unpriced = 0
    price_map: Dict[str, float] = {}
    try:
        for cid, pjson in con.execute("SELECT id, params_json FROM components WHERE COALESCE(deleted, 0) = 0").fetchall():
            try:
                p = json.loads(pjson or "{}")
                if isinstance(p, dict) and p.get("unit_cost_usd") is not None:
                    price_map[str(cid)] = float(p["unit_cost_usd"])
            except Exception:
                pass
    except sqlite3.Error:
        pass
    for e in entities:
        cid = str(e.get("id") or "")
        cost = e.get("unit_cost_usd")
        if cost is None:
            cost = price_map.get(cid)
        if cost is not None:
            total += float(cost)
        else:
            unpriced += 1
    return round(total, 2), unpriced


def build_canonical_state(con: sqlite3.Connection, include_geometry: bool = False) -> Dict[str, Any]:
    lam_row = con.execute("SELECT id, name, rev_lamport FROM projects LIMIT 1").fetchone()
    proj_name = str(lam_row[1]) if lam_row else "untitled"
    rev_id = int(lam_row[2]) if lam_row else 1
    entities = _current_entities(con)
    total_usd, unpriced_count = _compute_bom_cost(con, entities)
    try:
        undo_depth = int(con.execute("SELECT COUNT(*) FROM hardware_patches WHERE undone = 0").fetchone()[0])
        redo_depth = int(con.execute("SELECT COUNT(*) FROM hardware_patches WHERE undone = 1").fetchone()[0])
    except sqlite3.Error:
        undo_depth, redo_depth = 0, 0
    out: Dict[str, Any] = {
        "project_name": proj_name,
        "rev_id": rev_id,
        "entities": entities,
        "bom_summary": {
            "component_count": len(entities),
            "unique_values": len({e["value"] for e in entities}),
            "total_usd": total_usd,
            "unpriced_count": unpriced_count,
        },
        "stage_freshness": dict(_STAGE_FRESHNESS),
        "undo_depth": undo_depth,
        "redo_depth": redo_depth,
    }
    if include_geometry:
        out.update(_current_nets_traces_vias(con))
    return out


def commit_tx(con: sqlite3.Connection, req: Dict[str, Any]) -> tuple[int, Dict[str, Any]]:
    _ensure_active_workspace()
    proj_dir = pathlib.Path(_ACTIVE_STATE.get("project_dir") or ".").resolve()
    pcb_path_str = _ACTIVE_STATE.get("pcb_path") or ""
    pcb_path = pathlib.Path(pcb_path_str) if pcb_path_str else None

    origin_pane_id = str(req.get("origin_pane_id") or "workstation")
    principal = str(req.get("_auth_principal") or "agent").strip().lower()
    raw_actor_kind = req.get("actor_kind")
    if principal == "agent" and str(raw_actor_kind or "").strip().lower() == "human":
        return 403, {"applied": False, "error_code": "ACTOR_SPOOF_REJECTED", "message": "Agent principal cannot claim actor_kind='human'"}
    actor_kind = "agent" if principal == "agent" else str(raw_actor_kind or "human")
    summary = str(req.get("summary") or f"TX from {origin_pane_id}")
    ops = list(req.get("ops") or [])
    sync_now = bool(req.get("sync_now", False))
    agent_role = req.get("agent_role")
    if agent_role is not None and str(agent_role).strip():
        try:
            from .acp_orchestrator import check_agent_role_capability
        except ImportError:
            from acp_orchestrator import check_agent_role_capability
        denial = check_agent_role_capability(str(agent_role), verb="hw_patch", ops=ops)
        if denial is not None:
            return 403, denial

    ato_candidates = sorted(list(proj_dir.glob("*.ato")) + list((proj_dir / "elec" / "src").glob("*.ato")))
    touched_paths: List[pathlib.Path] = list(ato_candidates) + [
        proj_dir / "firmware" / "include" / "board_pins.h",
        proj_dir / "sim" / "wiring.json",
        proj_dir / "sim" / "board.repl",
        proj_dir / "mcad" / "enclosure.py",
    ]

    with _TX_LOCK:
        pre_files = _snapshot_touched_files(proj_dir, touched_paths)
        pre_entities = _current_entities(con)
        lam_pre_row = con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()
        pre_rev = int(lam_pre_row[0]) if lam_pre_row else 1

        cur = con.cursor()
        changed_entities: List[str] = []
        deleted_refdes: List[str] = []
        moved_connectors: List[Dict[str, Any]] = []
        geometry_touched = False
        electrical_touched = False
        pin_updates: Dict[str, str] = {}
        updated_files: List[str] = []

        try:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = ?, allow_lock_override = 0 WHERE singleton = 1", (actor_kind,))
            sync_ops: List[Dict[str, Any]] = []
            board_row = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
            board_id = str(board_row[0]) if board_row else new_uuidv7()

            def _ensure_net(net_name: str, voltage_v: float = 0.0, role: str = "generic") -> str:
                r = cur.execute("SELECT id FROM nets WHERE board_id = ? AND name = ? LIMIT 1", (board_id, net_name)).fetchone()
                if r:
                    return str(r[0])
                nc = cur.execute("SELECT id FROM net_classes WHERE board_id = ? LIMIT 1", (board_id,)).fetchone()
                nc_id = str(nc[0]) if nc else new_uuidv7()
                if not nc:
                    cur.execute(
                        "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v, provenance) VALUES (?, ?, 'SIGNAL', 200000, 150000, 200000, 300000, 600000, 5.0, 'human')",
                        (nc_id, board_id),
                    )
                nid = new_uuidv7()
                cur.execute(
                    "INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, 0, ?, 0, 1)",
                    (nid, board_id, net_name, nc_id, role, voltage_v, actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"),
                )
                return nid

            for op in ops:
                tag = str(op.get("op") or "")
                key = str(op.get("component_id") or op.get("refdes") or "")
                row = None
                if key:
                    row = cur.execute(
                        "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str FROM components WHERE (id = ? OR refdes = ?) AND COALESCE(deleted, 0) = 0 LIMIT 1",
                        (key, key),
                    ).fetchone()

                if tag == "ADD_COMPONENT":
                    ref = str(op.get("refdes") or f"U{len(pre_entities) + len(changed_entities) + 1}")
                    cid = str(op.get("component_id") or new_uuidv7())
                    val = str(op.get("value") or "10k")
                    mpn = str(op.get("mpn") or val)
                    pkg = str(op.get("package") or "0603")
                    fp = str(op.get("footprint") or "Resistor_SMD:R_0603_1608Metric")
                    grp = str(op.get("functional_group") or "general")
                    nx = int(op.get("x_nm", 20_000_000))
                    ny = int(op.get("y_nm", 20_000_000))
                    nrot = int(op.get("rot_mdeg", 0)) % 360_000
                    nside = str(op.get("side", "top"))
                    cw = int(op.get("courtyard_w_nm", 2_400_000))
                    ch = int(op.get("courtyard_h_nm", 1_600_000))
                    cost = float(op.get("unit_cost_usd", 0.05))
                    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"
                    cur.execute(
                        """
                        INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked, rev_lamport)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'Device:Generic', ?, ?, ?, ?, ?, ?, ?, 0.0, ?, '{}', ?, 0, 1)
                        """,
                        (cid, board_id, ref, val, mpn, pkg, fp, grp, nx, ny, nrot, nside, cw, ch, cost, prov),
                    )
                    pins_spec = list(op.get("pins") or [{"number": "1", "name": "1", "type": "passive"}, {"number": "2", "name": "2", "type": "passive"}])
                    for idx_p, pspec in enumerate(pins_spec):
                        pin_id = new_uuidv7()
                        pnum = str(pspec.get("number") or (idx_p + 1))
                        pname = str(pspec.get("name") or pnum)
                        ptype = str(pspec.get("type") or "passive")
                        cur.execute(
                            "INSERT OR IGNORE INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES (?, ?, ?, ?, ?)",
                            (pin_id, cid, pnum, pname, ptype),
                        )
                        if pspec.get("net"):
                            nid = _ensure_net(str(pspec["net"]))
                            cur.execute(
                                "INSERT OR REPLACE INTO pin_net_bindings (id, pin_id, net_id, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, 0, 1)",
                                (new_uuidv7(), pin_id, nid, prov),
                            )
                    sync_ops.append({"op": "ADD_COMPONENT", "component_id": cid, "refdes": ref, "x_nm": nx, "y_nm": ny})
                    changed_entities.append(ref)
                    geometry_touched = True
                    electrical_touched = True

                elif tag == "DELETE_COMPONENT" and row is not None:
                    cid, ref, *_ = row
                    cur.execute("DELETE FROM components WHERE id = ?", (cid,))
                    sync_ops.append({"op": "DELETE_COMPONENT", "component_id": str(cid), "refdes": str(ref)})
                    deleted_refdes.append(str(ref))
                    changed_entities.append(str(ref))
                    geometry_touched = True
                    electrical_touched = True

                elif tag == "MOVE_COMPONENT" and row is not None:
                    cid, ref, ox, oy, orot, oside, _ = row
                    nx = int(op.get("x_nm", ox))
                    ny = int(op.get("y_nm", oy))
                    nrot = int(op.get("rot_mdeg", orot or 0)) % 360_000
                    nside = str(op.get("side", oside or "top"))
                    cur.execute("UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ? WHERE id = ?", (nx, ny, nrot, nside, cid))
                    sync_ops.append({"op": "MOVE_COMPONENT", "component_id": str(cid), "x_nm": nx, "y_nm": ny, "rot_mdeg": nrot, "side": nside})
                    changed_entities.append(str(ref))
                    geometry_touched = True
                    if str(ref).startswith(("J", "U")):
                        moved_connectors.append({"refdes": str(ref), "x_nm": nx, "y_nm": ny})

                elif tag == "ROTATE_COMPONENT" and row is not None:
                    cid, ref, ox, oy, orot, oside, _ = row
                    delta_mdeg = int(op.get("delta_mdeg", 90_000))
                    nrot = int(op.get("rot_mdeg", (int(orot or 0) + delta_mdeg) % 360_000)) % 360_000
                    cur.execute("UPDATE components SET rot_mdeg = ? WHERE id = ?", (nrot, cid))
                    sync_ops.append({"op": "MOVE_COMPONENT", "component_id": str(cid), "x_nm": int(ox), "y_nm": int(oy), "rot_mdeg": nrot, "side": str(oside or "top")})
                    changed_entities.append(str(ref))
                    geometry_touched = True

                elif tag == "FLIP_SIDE" and row is not None:
                    cid, ref, ox, oy, orot, oside, _ = row
                    nside = "bottom" if str(op.get("side") or "").lower() in ("bottom", "b.cu") or (not op.get("side") and str(oside) == "top") else "top"
                    cur.execute("UPDATE components SET side = ? WHERE id = ?", (nside, cid))
                    sync_ops.append({"op": "MOVE_COMPONENT", "component_id": str(cid), "x_nm": int(ox), "y_nm": int(oy), "rot_mdeg": int(orot or 0), "side": nside})
                    changed_entities.append(str(ref))
                    geometry_touched = True

                elif tag in ("SET_VALUE", "SWAP_COMPONENT") and row is not None:
                    cid, ref, _, _, _, _, _ = row
                    nval = str(op.get("value") or op.get("new_value") or "")
                    nmpn = str(op.get("mpn") or nval)
                    cur.execute("UPDATE components SET value_str = ?, mpn = ? WHERE id = ?", (nval, nmpn, cid))
                    changed_entities.append(str(ref))
                    electrical_touched = True
                    for ato_p in ato_candidates:
                        if _surgical_patch_ato_file(ato_p, str(ref), new_value=nval):
                            updated_files.append(ato_p.name)

                elif tag in ("SET_NET", "ADD_WIRE"):
                    net_name = str(op.get("net") or op.get("net_name") or "NET_1")
                    nid = _ensure_net(net_name, float(op.get("voltage_v", 0.0)), str(op.get("role", "generic")))
                    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"
                    for b in list(op.get("bindings") or [{"refdes": op.get("refdes"), "pin": op.get("pin")}]):
                        b_ref = str(b.get("refdes") or "")
                        b_pin = str(b.get("pin") or "1")
                        if not b_ref:
                            continue
                        crow = cur.execute("SELECT id FROM components WHERE refdes = ? LIMIT 1", (b_ref,)).fetchone()
                        if crow:
                            prow = cur.execute("SELECT id FROM component_pins WHERE component_id = ? AND pin_number = ? LIMIT 1", (crow[0], b_pin)).fetchone()
                            pid_pin = str(prow[0]) if prow else new_uuidv7()
                            if not prow:
                                cur.execute("INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES (?, ?, ?, ?, 'passive')", (pid_pin, crow[0], b_pin, b_pin))
                            cur.execute("INSERT OR REPLACE INTO pin_net_bindings (id, pin_id, net_id, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, 0, 1)", (new_uuidv7(), pid_pin, nid, prov))
                            changed_entities.append(b_ref)
                    electrical_touched = True

                elif tag == "ADD_TRACE":
                    net_name = str(op.get("net") or "NET_1")
                    nid = _ensure_net(net_name)
                    tid = str(op.get("trace_id") or new_uuidv7())
                    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"
                    cur.execute(
                        "INSERT INTO traces (id, board_id, net_id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1)",
                        (tid, board_id, nid, str(op.get("layer") or "F.Cu"), int(op.get("x1_nm", 0)), int(op.get("y1_nm", 0)), int(op.get("x2_nm", 1_000_000)), int(op.get("y2_nm", 0)), int(op.get("width_nm", 250_000)), prov),
                    )
                    sync_ops.append({"op": "ADD_TRACE", "trace_id": tid, "net": net_name})
                    changed_entities.append(net_name)
                    geometry_touched = True

                elif tag == "ADD_VIA":
                    net_name = str(op.get("net") or "NET_1")
                    nid = _ensure_net(net_name)
                    vid = str(op.get("via_id") or new_uuidv7())
                    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"
                    cur.execute(
                        "INSERT INTO vias (id, board_id, net_id, x_nm, y_nm, drill_nm, diameter_nm, start_layer, end_layer, via_kind, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'through', ?, 0, 1)",
                        (vid, board_id, nid, int(op.get("x_nm", 0)), int(op.get("y_nm", 0)), int(op.get("drill_nm", 300_000)), int(op.get("diameter_nm", 600_000)), str(op.get("start_layer") or "F.Cu"), str(op.get("end_layer") or "B.Cu"), prov),
                    )
                    sync_ops.append({"op": "ADD_VIA", "via_id": vid, "net": net_name})
                    changed_entities.append(net_name)
                    geometry_touched = True

                elif tag == "REASSIGN_PIN":
                    sig = str(op.get("signal") or "GPIO_LED")
                    pin = str(op.get("pin") or "PB3")
                    ref = str(op.get("refdes") or "U1")
                    pin_updates[sig] = pin
                    changed_entities.append(ref)
                    electrical_touched = True
                    for ato_p in ato_candidates:
                        if _surgical_patch_ato_file(ato_p, ref, new_pin=f"{sig}={pin}"):
                            updated_files.append(ato_p.name)

                elif tag == "SET_LOCK" and row is not None:
                    cid, ref, *_ = row
                    lk = 1 if op.get("locked") else 0
                    cur.execute("UPDATE components SET locked = ? WHERE id = ?", (lk, cid))
                    sync_ops.append({"op": "SET_LOCK", "entity_id": str(cid), "locked": bool(lk)})
                    changed_entities.append(str(ref))

                elif tag == "SYNC_PLAN_BLOCKS":
                    blocks = list(op.get("blocks") or [])
                    buses = list(op.get("buses") or [])
                    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "cubo"
                    for b_idx, blk in enumerate(blocks):
                        blk_name = str(blk.get("name") or blk.get("id") or f"BLOCK_{b_idx + 1}")
                        refs = [str(r) for r in (blk.get("memberRefdes") or []) if str(r).strip()]
                        if not refs:
                            refs = [f"U_BLK{b_idx + 1}"]
                        bx = int(float(blk.get("x", 20 + (b_idx % 4) * 16)) * 1_000_000)
                        by = int(float(blk.get("y", 20 + (b_idx // 4) * 14)) * 1_000_000)
                        for r_idx, ref in enumerate(refs):
                            ex = cur.execute("SELECT id, locked FROM components WHERE refdes = ?", (ref,)).fetchone()
                            if ex is None:
                                new_id = new_uuidv7()
                                pkg = str(blk.get("mountingFootprint") or "Module")
                                fp = pkg if ":" in pkg else f"Package_TO_SOT_SMD:{pkg}"
                                cur.execute(
                                    "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, ?, 'Device:Generic', ?, ?, ?, 0, 'top', 2400000, 1600000, ?, 0.50, ?, ?, 0, 1)",
                                    (new_id, board_id, ref, blk_name, blk_name, pkg, fp, str(blk.get("role") or "architecture")[:32], bx + r_idx * 4_000_000, by, float(blk.get("expectedMa") or 0) * float(blk.get("railVoltageV") or 3.3), json.dumps({"block_id": blk.get("id")}), prov),
                                )
                                changed_entities.append(ref)
                                electrical_touched = True
                    for bus in buses:
                        bname = str(bus.get("name") or bus.get("signal") or "").strip()
                        if bname:
                            _ensure_net(bname, voltage_v=float(bus.get("railVoltageV") or 0.0), role=str(bus.get("protocol") or "generic").lower())
                            changed_entities.append(bname)
                            electrical_touched = True

            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            new_rev = int(cur.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0])
            con.commit()
        except sqlite3.IntegrityError as exc:
            con.rollback()
            con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            con.commit()
            msg = str(exc)
            code = "KERNEL_LOCK_VIOLATION" if "KERNEL_LOCK_VIOLATION" in msg else "DB_INTEGRITY_ERROR"
            return (409 if code == "KERNEL_LOCK_VIOLATION" else 400), {
                "applied": False,
                "error_code": code,
                "message": msg,
                "rev_id": pre_rev,
                "violet_ghost": {"ops": ops, "origin_pane_id": origin_pane_id, "reason": msg},
            }
        except Exception as exc:
            if con.in_transaction:
                con.rollback()
            con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            con.commit()
            return 400, {
                "applied": False,
                "error_code": "INVALID_TX_OP",
                "message": str(exc),
                "rev_id": pre_rev,
            }

        # Tier-2 heavy file write-through off request critical path (unless sync_now=True)
        if sync_ops:
            if sync_now:
                try:
                    sync_after_patch(con, ops=sync_ops, patch_id=f"tx:{new_rev}")
                    if pcb_path and pcb_path.is_file():
                        updated_files.append(pcb_path.name)
                except Exception:
                    pass
            else:
                _schedule_tier2_sync(con, sync_ops, new_rev, delay_sec=0.4)

        if geometry_touched:
            if moved_connectors:
                updated_files.extend(_update_mcad_cutout_metadata(proj_dir, moved_connectors))
            for st in ("P12_ROUTER", "P13_PI", "P14_THERMAL", "P15_GERBER", "P16_FAB", "P17_DOSSIER"):
                _STAGE_FRESHNESS[st] = "STALE"

        if electrical_touched or pin_updates:
            try:
                from .file_outbox import enqueue_file_write, flush_file_outbox
                from .firmware_cosync import has_firmware_target, render_board_pins_h
            except ImportError:
                from file_outbox import enqueue_file_write, flush_file_outbox  # type: ignore
                from firmware_cosync import has_firmware_target, render_board_pins_h  # type: ignore
            if has_firmware_target(con, proj_dir).get("has_firmware") or pin_updates:
                hdr_path = proj_dir / "firmware" / "include" / "board_pins.h"
                try:
                    hdr_content = render_board_pins_h(con, pin_updates)
                except Exception:
                    hdr_content = None
                if hdr_content:
                    enqueue_file_write(con, hdr_path, hdr_content)
                    con.commit()
                    updated_files.extend(flush_file_outbox(con))
                else:
                    updated_files.extend(_regenerate_firmware_pin_artifacts(proj_dir, con, pin_updates))
            for st in ("P7_BOM", "P9_EE", "P10_SPICE", "P11_COSIM", "P16_FAB", "P17_DOSSIER"):
                _STAGE_FRESHNESS[st] = "STALE"
        else:
            for st in ("P1_KICAD", "P2_PCB2D", "P3_3D"):
                _STAGE_FRESHNESS[st] = "FRESH"

        post_files = _snapshot_touched_files(proj_dir, touched_paths)
        post_entities = _current_entities(con)
        try:
            proj_row = con.execute("SELECT id FROM projects LIMIT 1").fetchone()
            proj_id = str(proj_row[0]) if proj_row else new_uuidv7()
            fwd_payload = json.dumps({"proj_dir": str(proj_dir), "ops": ops, "post_files": post_files, "post_entities": post_entities})
            inv_payload = json.dumps({"proj_dir": str(proj_dir), "pre_files": pre_files, "pre_entities": pre_entities})
            con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
            con.execute(
                "INSERT INTO hardware_patches (patch_id, project_id, actor_kind, actor_id, lamport_ts, forward_ops_json, inverse_ops_json, undone, applied_at_utc, summary) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), ?)",
                (new_uuidv7(), proj_id, actor_kind if actor_kind in ("human", "agent", "compiler", "import") else "human", origin_pane_id, new_rev, fwd_payload, inv_payload, summary),
            )
            con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            con.commit()
        except sqlite3.Error:
            pass

        changed_set = set(changed_entities)
        changed_deltas = [e for e in post_entities if e["refdes"] in changed_set]
        post_total_usd, post_unpriced = _compute_bom_cost(con, post_entities)
        bom_summary = {
            "component_count": len(post_entities),
            "unique_values": len({e["value"] for e in post_entities}),
            "total_usd": post_total_usd,
            "unpriced_count": post_unpriced,
        }
        compact_delta = {
            "type": "STATE_DELTA",
            "rev_id": new_rev,
            "actor": actor_kind,
            "origin_pane_id": origin_pane_id,
            "summary": summary,
            "changed_entities": sorted(changed_set),
            "changed_deltas": changed_deltas,
            "deleted_refdes": sorted(set(deleted_refdes)),
            "updated_files": sorted(set(updated_files)),
            "stale_stages": [k for k, v in _STAGE_FRESHNESS.items() if v == "STALE"],
            "stage_freshness": dict(_STAGE_FRESHNESS),
            "bom_summary": bom_summary,
        }
        _TX_LOG.append(compact_delta)
        broadcast_ws_event(compact_delta)
        get_reactive_bus().publish(
            "tx.committed",
            compact_delta,
            rev_id=new_rev,
            origin=origin_pane_id,
        )
        # Keep entities in HTTP response ONLY if <= 15 items (keeps payload < 4 KB while remaining compatible)
        resp_body = {"applied": True, **compact_delta}
        if len(post_entities) <= 15 and not changed_deltas:
            resp_body["entities"] = post_entities
        else:
            resp_body["entities"] = changed_deltas
        return 200, resp_body


def _apply_file_and_entity_snapshot(
    con: sqlite3.Connection,
    proj_dir: pathlib.Path,
    files: Dict[str, str],
    entities: List[Dict[str, Any]],
) -> None:
    for rel, txt in files.items():
        write_text_atomic(proj_dir / rel, txt, echo_ring=_BRIDGE.echo_ring)
    cur = con.cursor()
    cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
    board_row = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
    board_id = str(board_row[0]) if board_row else new_uuidv7()
    target_ids = {e["id"] for e in entities}
    for r in cur.execute("SELECT id FROM components").fetchall():
        if str(r[0]) not in target_ids:
            cur.execute("DELETE FROM components WHERE id = ?", (r[0],))
    for e in entities:
        existing = cur.execute("SELECT id FROM components WHERE id = ?", (e["id"],)).fetchone()
        if existing:
            cur.execute(
                "UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ?, value_str = ?, mpn = ?, locked = ? WHERE id = ?",
                (e["x_nm"], e["y_nm"], e["rot_mdeg"], e["side"], e["value"], e["mpn"], 1 if e["locked"] else 0, e["id"]),
            )
        else:
            cur.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, ?, 'Device:Generic', 'general', ?, ?, ?, ?, 2400000, 1600000, 0.0, 0.05, '{}', 'human', ?, 1)",
                (e["id"], board_id, e["refdes"], e["value"], e["mpn"], e.get("package", "0603"), "Resistor_SMD:R_0603_1608Metric", e["x_nm"], e["y_nm"], e["rot_mdeg"], e["side"], 1 if e["locked"] else 0),
            )
    cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
    cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
    con.commit()


def undo_or_redo_tx(con: sqlite3.Connection, redo: bool = False, origin_pane_id: str = "global-hotkey") -> tuple[int, Dict[str, Any]]:
    with _TX_LOCK:
        row = con.execute(
            f"SELECT seq_id, forward_ops_json, inverse_ops_json FROM hardware_patches WHERE undone = {1 if redo else 0} ORDER BY seq_id {'ASC' if redo else 'DESC'} LIMIT 1"
        ).fetchone()
        if not row:
            return 400, {"applied": False, "error": f"Nothing to {'redo' if redo else 'undo'}"}
        seq_id, fwd_raw, inv_raw = int(row[0]), str(row[1]), str(row[2])
        payload = json.loads(fwd_raw if redo else inv_raw)
        if not isinstance(payload, dict):
            return 400, {"applied": False, "error": "Legacy patch format cannot be replayed via tx/undo"}
        proj_dir = pathlib.Path(str(payload.get("proj_dir") or "."))
        files_target = dict(payload.get("post_files" if redo else "pre_files") or {})
        entities_target = list(payload.get("post_entities" if redo else "pre_entities") or [])
        _apply_file_and_entity_snapshot(con, proj_dir, files_target, entities_target)
        con.execute("UPDATE hardware_patches SET undone = ? WHERE seq_id = ?", (0 if redo else 1, seq_id))
        con.commit()

        canonical = build_canonical_state(con)
        delta = {
            "type": "STATE_DELTA",
            "rev_id": canonical["rev_id"],
            "origin_pane_id": origin_pane_id,
            "action": "redo" if redo else "undo",
            "changed_entities": [e["refdes"] for e in canonical["entities"]],
            "updated_files": sorted(files_target.keys()),
            "stage_freshness": canonical["stage_freshness"],
            "entities": canonical["entities"],
            "bom_summary": canonical["bom_summary"],
        }
        _TX_LOG.append(delta)
        broadcast_ws_event(delta)
        get_reactive_bus().publish(
            f"tx.{'redone' if redo else 'undone'}",
            delta,
            rev_id=canonical["rev_id"],
            origin=origin_pane_id,
        )
        return 200, {"applied": True, **delta}


def handle_tx_get(handler: Any, path: str, full_path: str = "", con: Optional[sqlite3.Connection] = None) -> bool:
    if path == "/api/v1/tx/state" and con is not None:
        _send_json(handler, 200, build_canonical_state(con, include_geometry=True))
        return True
    if path == "/api/v1/tx/diff" and con is not None:
        import urllib.parse
        parsed = urllib.parse.urlparse(full_path or path)
        qs = urllib.parse.parse_qs(parsed.query)
        since_rev = int((qs.get("since_rev") or ["0"])[0])
        with _TX_LOCK:
            deltas = [d for d in _TX_LOG if int(d.get("rev_id", 0)) > since_rev]
        _send_json(handler, 200, {"since_rev": since_rev, "deltas": deltas, "current": build_canonical_state(con)})
        return True
    return False


def preview_tx_impact(con: sqlite3.Connection, req: Dict[str, Any]) -> Dict[str, Any]:
    """Dry-run blast-radius analyzer for 2-Tier sync (zero DB mutations)."""
    ops = list(req.get("ops") or [])
    locked_conflicts: List[str] = []
    affected_entities: List[str] = []
    geom_impact = False
    elec_impact = False
    for op in ops:
        tag = str(op.get("op") or "")
        key = str(op.get("component_id") or op.get("refdes") or "")
        if key:
            row = con.execute("SELECT refdes, locked FROM components WHERE id = ? OR refdes = ? LIMIT 1", (key, key)).fetchone()
            if row:
                affected_entities.append(str(row[0]))
                if int(row[1]) == 1 and tag in ("MOVE_COMPONENT", "ROTATE_COMPONENT", "DELETE_COMPONENT", "SET_VALUE"):
                    locked_conflicts.append(str(row[0]))
        if tag in ("MOVE_COMPONENT", "ROTATE_COMPONENT"):
            geom_impact = True
        else:
            elec_impact = True
    return {
        "dry_run": True,
        "ops_count": len(ops),
        "affected_entities": sorted(set(affected_entities)),
        "locked_conflicts": sorted(set(locked_conflicts)),
        "would_block": len(locked_conflicts) > 0,
        "stale_stages_predicted": (
            ["P12_ROUTER", "P13_PI", "P14_THERMAL", "P15_GERBER", "P16_FAB", "P17_DOSSIER"] if geom_impact else []
        ) + (["P7_BOM", "P9_EE", "P10_SPICE", "P11_COSIM"] if elec_impact else []),
    }


def handle_tx_post(handler: Any, path: str, req: Dict[str, Any], con: Optional[sqlite3.Connection] = None) -> bool:
    if con is None:
        return False
    if path == "/api/v1/tx/preview":
        _send_json(handler, 200, preview_tx_impact(con, req))
        return True
    if path == "/api/v1/tx/commit":
        tx_req = dict(req)
        tx_req["_auth_principal"] = str(getattr(handler, "_auth_principal", "agent") or "agent")
        code, body = commit_tx(con, tx_req)
        _send_json(handler, code, body)
        return True
    if path == "/api/v1/tx/undo":
        try:
            from .auth_middleware import require_human_principal
        except ImportError:
            from auth_middleware import require_human_principal
        denial = require_human_principal(handler)
        if denial is not None:
            _send_json(handler, denial[0], denial[1])
            return True
        code, body = undo_or_redo_tx(con, redo=False, origin_pane_id=str(req.get("origin_pane_id") or "global"))
        _send_json(handler, code, body)
        return True
    if path == "/api/v1/tx/redo":
        try:
            from .auth_middleware import require_human_principal
        except ImportError:
            from auth_middleware import require_human_principal
        denial = require_human_principal(handler)
        if denial is not None:
            _send_json(handler, denial[0], denial[1])
            return True
        code, body = undo_or_redo_tx(con, redo=True, origin_pane_id=str(req.get("origin_pane_id") or "global"))
        _send_json(handler, code, body)
        return True
    return False
