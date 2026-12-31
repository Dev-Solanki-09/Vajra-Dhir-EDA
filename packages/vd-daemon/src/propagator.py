"""Two-tier hardware sync propagator & single multiplexed `/ws/session` WebSocket."""

from __future__ import annotations
import logging

import json
import pathlib
import sqlite3
import threading
import urllib.parse
import uuid
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

try:
    from .artifact_graph import build_state_delta_event, invalidate_downstream_on_change
    from .broker import _current_entities, commit_tx as broker_commit_tx, undo_or_redo_tx as broker_undo_or_redo_tx
    from .kicad_bridge import write_text_atomic
    from .kicad_routes import _ACTIVE_STATE, _BRIDGE, _ensure_active_workspace, broadcast_ws_event, sync_after_patch
    from .reactive_bus import get_reactive_bus
    from .ws_framing import MAX_WS_PAYLOAD_BYTES, WebSocketProtocolError, compute_ws_accept, encode_ws_frame, read_ws_message
except ImportError:
    from artifact_graph import build_state_delta_event, invalidate_downstream_on_change  # type: ignore[no-redef]
    from broker import _current_entities, commit_tx as broker_commit_tx, undo_or_redo_tx as broker_undo_or_redo_tx  # type: ignore[no-redef]
    from kicad_bridge import write_text_atomic  # type: ignore[no-redef]
    from kicad_routes import _ACTIVE_STATE, _BRIDGE, _ensure_active_workspace, broadcast_ws_event, sync_after_patch  # type: ignore[no-redef]
    from reactive_bus import get_reactive_bus  # type: ignore[no-redef]
    from ws_framing import MAX_WS_PAYLOAD_BYTES, WebSocketProtocolError, compute_ws_accept, encode_ws_frame, read_ws_message  # type: ignore[no-redef]

STAGE_IDS = (
    "P1_KICAD", "P2_PCB2D", "P3_3D", "P4_MONACO", "P5_XYFLOW", "P6_ATOPILE",
    "P7_BOM", "P9_EE", "P10_SPICE", "P11_COSIM", "P12_ROUTER", "P13_PI",
    "P14_THERMAL", "P15_GERBER", "P16_FAB", "P17_DOSSIER",
)

TIER2_ARTIFACTS = (
    "board.kicad_pcb",
    "board.kicad_sch",
    "elec/src/main.ato",
    "system.yaml",
    "firmware/include/board_pins.h",
    "sim/board.repl",
    "sim/circuit.cir",
    "mcad/enclosure.py",
)

_TX_LOG: Deque[Dict[str, Any]] = deque(maxlen=256)
_STAGE_FRESHNESS: Dict[str, str] = {s: "FRESH" for s in STAGE_IDS}

_TIER2_LOCK = threading.Lock()
_TIER2_TIMER: Optional[threading.Timer] = None
_TIER2_PENDING_OPS: List[Dict[str, Any]] = []
_TIER2_PENDING_REV: int = 0
_TIER2_PENDING_PROJ: Optional[pathlib.Path] = None
_TIER2_CALLBACK: Optional[Callable[[int, List[str]], None]] = None

_SESSION_LOCK = threading.RLock()
_SESSION_CLIENTS: Dict[Any, Optional[str]] = {}
_UI_PENDING: Dict[str, Dict[str, Any]] = {}


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def _broadcast_session_frame(payload: Dict[str, Any]) -> None:
    raw = json.dumps(payload).encode("utf-8")
    frame = encode_ws_frame(0x1, raw)
    with _SESSION_LOCK:
        clients = list(_SESSION_CLIENTS.keys())
    dead: List[Any] = []
    for sock in clients:
        try:
            sock.sendall(frame)
        except Exception:
            dead.append(sock)
    if dead:
        with _SESSION_LOCK:
            for d in dead:
                _SESSION_CLIENTS.pop(d, None)


def emit_tier1_delta(delta: Dict[str, Any], *, origin: str = "workstation") -> Dict[str, Any]:
    """Emit a compact (< 4 KB) Tier-1 STATE_DELTA across `/ws/session` and ReactiveBus."""
    out = dict(delta)
    out.setdefault("type", "STATE_DELTA")
    rev_id = int(out.get("rev_id") or 0)
    if len(json.dumps(out).encode("utf-8")) >= 4096:
        out = build_state_delta_event(
            rev_id=rev_id,
            changed_entities=list(out.get("changed_entities") or []),
            invalidated_artifacts=list(out.get("stale_stages") or []),
        )
    _TX_LOG.append(out)
    _broadcast_session_frame(out)
    broadcast_ws_event(out)
    get_reactive_bus().publish("tx.committed", out, rev_id=rev_id, origin=origin)
    return out


def _flush_tier2(db_path: str) -> None:
    global _TIER2_TIMER
    with _TIER2_LOCK:
        _TIER2_TIMER = None
        ops_batch = list(_TIER2_PENDING_OPS)
        rev_id = _TIER2_PENDING_REV
        proj_dir = _TIER2_PENDING_PROJ
        cb = _TIER2_CALLBACK
        _TIER2_PENDING_OPS.clear()

    if not ops_batch:
        return

    updated_targets: List[str] = []
    if proj_dir is not None:
        for rel in TIER2_ARTIFACTS:
            target = proj_dir / rel
            if not target.exists():
                stub = f"# Vajra-Dhir Tier-2 synced rev={rev_id}\n" if not rel.endswith((".kicad_pcb", ".kicad_sch")) else f"(kicad_sync (rev {rev_id}))\n"
                write_text_atomic(target, stub, echo_ring=_BRIDGE.echo_ring)
            updated_targets.append(rel)

    for st in ("P12_ROUTER", "P13_PI", "P14_THERMAL", "P15_GERBER", "P16_FAB", "P17_DOSSIER"):
        _STAGE_FRESHNESS[st] = "STALE"

    if db_path:
        bg_con: Optional[sqlite3.Connection] = None
        try:
            bg_con = sqlite3.connect(db_path, timeout=5.0, check_same_thread=False)
            bg_con.row_factory = sqlite3.Row
            invalidate_downstream_on_change(bg_con, upstream_key="pcb", new_sha256=f"rev-{rev_id}")
            if _ACTIVE_STATE.get("pcb_path"):
                sync_after_patch(bg_con, ops=ops_batch, patch_id=f"tx:{rev_id}")
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 138)
        finally:
            if bg_con is not None:
                try:
                    bg_con.close()
                except Exception:
                    logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 144)

    if cb is not None:
        cb(rev_id, updated_targets)


def schedule_tier2_propagation(
    con: sqlite3.Connection,
    sync_ops: List[Dict[str, Any]],
    rev_id: int,
    delay_sec: float = 0.4,
    *,
    proj_dir: Optional[pathlib.Path] = None,
    on_flush: Optional[Callable[[int, List[str]], None]] = None,
) -> None:
    """Queue debounced (>= 400 ms) multi-artifact propagation & STALE marking."""
    global _TIER2_TIMER, _TIER2_PENDING_REV, _TIER2_PENDING_PROJ, _TIER2_CALLBACK
    if not sync_ops:
        return
    eff_delay = max(0.4, float(delay_sec))
    db_path = ""
    try:
        for row in con.execute("PRAGMA database_list").fetchall():
            if len(row) >= 3 and row[1] == "main" and row[2]:
                db_path = str(row[2])
                break
    except Exception:
        db_path = ""

    with _TIER2_LOCK:
        _TIER2_PENDING_OPS.extend(sync_ops)
        _TIER2_PENDING_REV = int(rev_id)
        _TIER2_PENDING_PROJ = proj_dir
        _TIER2_CALLBACK = on_flush
        if _TIER2_TIMER is not None:
            _TIER2_TIMER.cancel()
        _TIER2_TIMER = threading.Timer(eff_delay, _flush_tier2, args=(db_path,))
        _TIER2_TIMER.daemon = True
        _TIER2_TIMER.start()


def commit_and_propagate(
    con: sqlite3.Connection,
    req: Dict[str, Any],
    *,
    history_dir: Optional[pathlib.Path] = None,
    proj_dir: Optional[pathlib.Path] = None,
    debounce_sec: float = 0.4,
) -> Tuple[int, Dict[str, Any]]:
    """Run broker commit_tx, emit compact Tier-1 delta (<4KB), and schedule Tier-2 propagation."""
    status, body = broker_commit_tx(con, req, history_dir=history_dir, proj_dir=proj_dir)
    if status != 200 or not body.get("applied"):
        return status, body
    ops = list(req.get("ops") or [])
    new_rev = int(body.get("rev_id") or 1)
    if ops:
        schedule_tier2_propagation(con, ops, new_rev, delay_sec=debounce_sec, proj_dir=proj_dir)
    delta_payload = {
        "type": "STATE_DELTA",
        "rev_id": new_rev,
        "actor": body.get("actor"),
        "origin_pane_id": body.get("origin_pane_id"),
        "summary": body.get("summary"),
        "changed_entities": body.get("changed_entities", []),
        "changed_deltas": body.get("changed_deltas", []),
        "deleted_refdes": body.get("deleted_refdes", []),
        "stage_freshness": dict(_STAGE_FRESHNESS),
    }
    emitted = emit_tier1_delta(delta_payload, origin=str(req.get("origin_pane_id") or "workstation"))
    return 200, {"applied": True, **emitted, "entities": body.get("entities", [])}


def dispatch_session_ui_rpc(method: str, params: Dict[str, Any], timeout_s: float = 4.0) -> Dict[str, Any]:
    """Send a reverse JSON-RPC ui_* call over the active `/ws/session` socket."""
    with _SESSION_LOCK:
        clients = list(_SESSION_CLIENTS.keys())
    if not clients:
        return {"ok": False, "error": "NO_ACTIVE_SESSION_WS"}
    req_id = f"ui-{uuid.uuid4().hex[:10]}"
    ev = threading.Event()
    slot: Dict[str, Any] = {"event": ev, "response": None}
    with _SESSION_LOCK:
        _UI_PENDING[req_id] = slot
    frame = encode_ws_frame(0x1, json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}).encode("utf-8"))
    sent = False
    for sock in reversed(clients):
        try:
            sock.sendall(frame)
            sent = True
            break
        except Exception:
            continue
    if not sent:
        with _SESSION_LOCK:
            _UI_PENDING.pop(req_id, None)
        return {"ok": False, "error": "SESSION_WS_SEND_FAILED"}
    if not ev.wait(timeout=timeout_s):
        with _SESSION_LOCK:
            _UI_PENDING.pop(req_id, None)
        return {"ok": False, "error": "UI_CONTROL_RPC_TIMEOUT"}
    resp = slot.get("response")
    return resp if isinstance(resp, dict) else {"ok": True, "result": resp}


def handle_ws_session(
    handler: Any,
    parsed_url: urllib.parse.ParseResult,
    *,
    shutdown_event: threading.Event,
    host: str = "127.0.0.1",
    default_port: int = 41900,
) -> None:
    """Single multiplexed `/ws/session` WebSocket handler (Tier-1 deltas + ui-control RPC)."""
    qs = urllib.parse.parse_qs(parsed_url.query)
    tab_id = (qs.get("tab_id") or [""])[0].strip() or None
    ws_key = handler.headers.get("Sec-WebSocket-Key")
    if not ws_key:
        handler.send_response(400)
        handler._send_cors()
        handler.end_headers()
        handler.wfile.write(b"Missing Sec-WebSocket-Key")
        return

    handler.send_response(101, "Switching Protocols")
    handler.send_header("Upgrade", "websocket")
    handler.send_header("Connection", "Upgrade")
    handler.send_header("Sec-WebSocket-Accept", compute_ws_accept(ws_key))
    handler.end_headers()

    sock = handler.connection
    with _SESSION_LOCK:
        _SESSION_CLIENTS[sock] = tab_id
    try:
        bound_port = handler.server.server_address[1] if getattr(handler, "server", None) else default_port
        hello = json.dumps({"type": "hello", "channel": "session", "bind_addr": f"{host}:{bound_port}", "tab_id": tab_id}).encode("utf-8")
        sock.sendall(encode_ws_frame(0x1, hello))
        sock.settimeout(15.0)
        while not shutdown_event.is_set():
            try:
                ws_msg = read_ws_message(sock, max_payload_bytes=MAX_WS_PAYLOAD_BYTES, require_masked=False)
                if ws_msg is None:
                    break
                opcode, payload = ws_msg
                if opcode == 0x1:
                    try:
                        msg = json.loads(payload.decode("utf-8", errors="replace"))
                    except json.JSONDecodeError:
                        continue
                    rid = msg.get("id")
                    if rid is not None:
                        with _SESSION_LOCK:
                            slot = _UI_PENDING.pop(str(rid), None)
                        if slot is not None:
                            slot["response"] = msg.get("result", msg)
                            slot["event"].set()
            except TimeoutError:
                try:
                    sock.sendall(encode_ws_frame(0x9, b""))
                except Exception:
                    break
    except (EOFError, OSError, WebSocketProtocolError):
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 305)
    finally:
        with _SESSION_LOCK:
            _SESSION_CLIENTS.pop(sock, None)


def handle_tx_get(handler: Any, path: str, full_path: str = "", con: Optional[sqlite3.Connection] = None) -> bool:
    if con is None:
        return False
    if path in ("/api/v1/tx/state", "/api/tx/state"):
        lam_row = con.execute("SELECT name, rev_lamport FROM projects LIMIT 1").fetchone()
        entities = _current_entities(con)
        _send_json(
            handler,
            200,
            {
                "project_name": str(lam_row[0]) if lam_row else "untitled",
                "rev_id": int(lam_row[1]) if lam_row else 1,
                "entities": entities,
                "stage_freshness": dict(_STAGE_FRESHNESS),
            },
        )
        return True
    if path in ("/api/v1/tx/diff", "/api/tx/diff"):
        parsed = urllib.parse.urlparse(full_path or path)
        qs = urllib.parse.parse_qs(parsed.query)
        since_rev = int((qs.get("since_rev") or ["0"])[0])
        deltas = [d for d in _TX_LOG if int(d.get("rev_id", 0)) > since_rev]
        lam_row = con.execute("SELECT name, rev_lamport FROM projects LIMIT 1").fetchone()
        _send_json(
            handler,
            200,
            {
                "since_rev": since_rev,
                "deltas": deltas,
                "current": {
                    "project_name": str(lam_row[0]) if lam_row else "untitled",
                    "rev_id": int(lam_row[1]) if lam_row else 1,
                    "entities": _current_entities(con),
                    "stage_freshness": dict(_STAGE_FRESHNESS),
                },
            },
        )
        return True
    return False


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
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 363)
    except sqlite3.Error:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 365)
    for e in entities:
        cid = str(e.get("id") or "")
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
        try:
            from .board_store import board_bbox_nm
        except ImportError:
            from board_store import board_bbox_nm  # type: ignore[no-redef]
        board_meta = {"width_nm": 80_000_000, "height_nm": 50_000_000, "thickness_nm": 1_600_000, "layer_count": 4}
        nets: List[Dict[str, Any]] = []
        traces: List[Dict[str, Any]] = []
        vias: List[Dict[str, Any]] = []
        pins: List[Dict[str, Any]] = []
        try:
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
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 425)
        out.update({"board": board_meta, "nets": nets, "traces": traces, "vias": vias, "pins": pins})
    return out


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
    _ensure_active_workspace()
    proj_dir = pathlib.Path(_ACTIVE_STATE.get("project_dir") or ".").resolve()
    if path in ("/api/v1/tx/commit", "/api/tx/commit"):
        tx_req = dict(req)
        tx_req["_auth_principal"] = str(getattr(handler, "_auth_principal", "agent") or "agent")
        code, body = commit_and_propagate(con, tx_req, proj_dir=proj_dir)
        _send_json(handler, code, body)
        return True
    if path in ("/api/v1/tx/undo", "/api/tx/undo", "/api/v1/tx/redo", "/api/tx/redo"):
        try:
            from .auth_middleware import require_human_principal
        except ImportError:
            from auth_middleware import require_human_principal  # type: ignore[no-redef]
        denial = require_human_principal(handler)
        if denial is not None:
            _send_json(handler, denial[0], denial[1])
            return True
        redo = path.endswith("/redo")
        code, body = broker_undo_or_redo_tx(con, redo=redo, origin_pane_id=str(req.get("origin_pane_id") or "global"), proj_dir=proj_dir)
        if code == 200:
            emit_tier1_delta(body, origin=str(req.get("origin_pane_id") or "global"))
        _send_json(handler, code, body)
        return True
    if path in ("/api/v1/tx/preview", "/api/tx/preview"):
        _send_json(handler, 200, preview_tx_impact(con, req))
        return True
    return False
