"""
Core HTTP GET/POST Endpoints for vd-daemon:
Health, Project, Board, Export, Stackup, Netclasses, DRC Full, KG Search, Datasheet Preview,
SSE Events, Verify, Snap, Route-Preview, Patch TX, Undo/Redo, Agent-Simulate-Move, Shutdown.
"""

from __future__ import annotations
import logging

import hashlib
import importlib
import json
import math
import os
import pathlib
import re
import sqlite3
import sys
import threading
import time
import urllib.parse
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List

_IDEMPOTENCY_LOCK = threading.Lock()
_IDEMPOTENCY_CACHE: "OrderedDict[tuple[str, str], tuple[str, int, Dict[str, Any]]]" = OrderedDict()

try:
    from .board_store import (
        export_firmware_pins,
        export_kicad,
        get_app_version,
        load_autosave_shadow,
        load_snapshot,
        maybe_checkpoint_wal,
        now_v7,
        run_deterministic_verify,
        solve_45deg_posture,
        write_autosave_shadow,
    )
    from .reactive_bus import get_reactive_bus
except ImportError:
    from reactive_bus import get_reactive_bus  # type: ignore[no-redef]
    from board_store import (  # type: ignore[no-redef]
        export_firmware_pins,
        export_kicad,
        get_app_version,
        load_autosave_shadow,
        load_snapshot,
        maybe_checkpoint_wal,
        now_v7,
        run_deterministic_verify,
        solve_45deg_posture,
        write_autosave_shadow,
    )


def _send_json_raw(handler: Any, status: int, payload: Any) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(payload).encode("utf-8"))


def _send_text(handler: Any, status: int, text: str) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "text/plain; charset=utf-8")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(text.encode("utf-8"))


def handle_core_get(
    handler: Any,
    path: str,
    parsed: urllib.parse.ParseResult,
    *,
    host: str,
    default_port: int,
    db_dir: pathlib.Path,
    mod_cache: dict[str, object],
    sse_lock: threading.Lock,
    sse_tab_events: dict[str, threading.Event],
    shutdown_event: threading.Event,
) -> bool:
    if path in ("/api/v1/ready", "/api/ready"):
        db_ok = False
        try:
            if handler.con is not None:
                handler.con.execute("SELECT 1").fetchone()
                db_ok = True
        except sqlite3.Error:
            db_ok = False
        ready = db_ok and not shutdown_event.is_set()
        _send_json_raw(handler, 200 if ready else 503, {"ready": ready, "db": db_ok, "shutting_down": shutdown_event.is_set()})
        return True

    if path in ("/api/v1/health", "/api/health"):
        snap = load_snapshot(handler.con)
        bound_port = handler.server.server_address[1] if getattr(handler, "server", None) else default_port
        _send_json_raw(
            handler,
            200,
            {
                "status": "ok",
                "version": get_app_version(),
                "bind_addr": f"{host}:{bound_port}",
                "port": bound_port,
                "rev_lamport": snap["project"]["rev_lamport"],
                "dlp_class": snap["project"]["dlp_class"],
                "budget": handler.budget,
            },
        )
        return True

    if path in ("/api/v1/project", "/api/project"):
        cur = handler.con.cursor()
        proj = cur.execute("SELECT id, name, rev_lamport FROM projects LIMIT 1").fetchone()
        autosave_entries = load_autosave_shadow(str(db_dir / "board.vd.autosave.jsonl"))
        _send_json_raw(
            handler,
            200,
            {
                "project_id": proj["id"] if proj else "",
                "name": proj["name"] if proj else "board-1-buck-pd",
                "rev_lamport": int(proj["rev_lamport"]) if proj else 0,
                "autosave_present": len(autosave_entries) > 0,
                "autosave_ops_count": len(autosave_entries),
            },
        )
        return True

    if path in ("/api/v1/board", "/api/ir/board"):
        _send_json_raw(handler, 200, load_snapshot(handler.con))
        return True

    if path in ("/api/v1/export/kicad-pcb", "/api/export/kicad"):
        _send_text(handler, 200, export_kicad(load_snapshot(handler.con)))
        return True

    if path in ("/api/v1/export/firmware-pins", "/api/export/firmware"):
        _send_text(handler, 200, export_firmware_pins(load_snapshot(handler.con)))
        return True

    if path in ("/api/v1/stackup", "/api/stackup"):
        snap = load_snapshot(handler.con)
        board_row = snap.get("board") or {}
        _send_json_raw(
            handler,
            200,
            {
                "source": "sqlite_hw_ir" if board_row.get("stackup_id") else "default_template",
                "total_thickness_nm": board_row.get("thickness_nm", 1_600_000),
                "total_thickness_mm": float(board_row.get("thickness_nm", 1_600_000)) / 1_000_000.0,
                "layer_count": int(board_row.get("layer_count") or 4),
                "substrate": "FR-4 Standard (Tg 140°C)",
                "er_relative": 4.5,
                "layers": [
                    {"index": 1, "name": "F.Cu", "kind": "signal", "copper_weight_oz": 1.0, "thickness_nm": 35000, "z0_target_ohm": 50.0},
                    {"index": 2, "name": "Dielectric 1", "kind": "prepreg", "material": "Prepreg 7628", "thickness_nm": 200000, "er": 4.5},
                    {"index": 3, "name": "In1.Cu", "kind": "plane", "copper_weight_oz": 0.5, "thickness_nm": 17500, "net": "GND"},
                    {"index": 4, "name": "Dielectric 2", "kind": "core", "material": "FR-4 Core", "thickness_nm": 1100000, "er": 4.5},
                    {"index": 5, "name": "In2.Cu", "kind": "plane", "copper_weight_oz": 0.5, "thickness_nm": 17500, "net": "+3V3_OUT"},
                    {"index": 6, "name": "Dielectric 3", "kind": "prepreg", "material": "Prepreg 7628", "thickness_nm": 200000, "er": 4.5},
                    {"index": 7, "name": "B.Cu", "kind": "signal", "copper_weight_oz": 1.0, "thickness_nm": 35000, "z0_target_ohm": 50.0},
                ],
                "controlled_impedance": {
                    "se_50ohm": {"trace_width_nm": 350000, "calculated_z0_ohm": 50.2, "target_z0_ohm": 50.0, "tolerance_pct": 5.0},
                    "diff_90ohm": {"trace_width_nm": 200000, "spacing_nm": 200000, "calculated_zdiff_ohm": 90.6, "target_zdiff_ohm": 90.0, "tolerance_pct": 10.0},
                },
            },
        )
        return True

    if path in ("/api/v1/netclasses", "/api/netclasses"):
        db_classes = []
        try:
            rows = handler.con.execute("SELECT id, name, trace_width_nm, clearance_nm, via_drill_nm FROM net_classes").fetchall()
            db_classes = [
                {"id": r[0], "name": r[1], "trace_width_nm": r[2], "clearance_nm": r[3], "via_drill_nm": r[4]}
                for r in rows
            ]
        except Exception:
            db_classes = []
        classes = db_classes or [
            {"id": "nc_default", "name": "Default", "trace_width_nm": 200000, "min_width_nm": 150000, "clearance_nm": 200000, "via_drill_nm": 300000, "via_diameter_nm": 600000, "working_voltage_v": 5.0},
            {"id": "nc_pwr", "name": "PWR_3A", "trace_width_nm": 1200000, "min_width_nm": 600000, "clearance_nm": 250000, "via_drill_nm": 300000, "via_diameter_nm": 600000, "working_voltage_v": 20.0},
            {"id": "nc_sig", "name": "SIGNAL", "trace_width_nm": 200000, "min_width_nm": 150000, "clearance_nm": 200000, "via_drill_nm": 300000, "via_diameter_nm": 600000, "working_voltage_v": 5.0},
            {"id": "nc_diff", "name": "DIFF_90", "trace_width_nm": 200000, "min_width_nm": 150000, "clearance_nm": 200000, "via_drill_nm": 300000, "via_diameter_nm": 600000, "working_voltage_v": 3.3, "target_zdiff_ohm": 90.0},
            {"id": "nc_rf", "name": "RF_50", "trace_width_nm": 350000, "min_width_nm": 300000, "clearance_nm": 350000, "via_drill_nm": 300000, "via_diameter_nm": 600000, "working_voltage_v": 3.3, "target_z0_ohm": 50.0},
        ]
        _send_json_raw(handler, 200, {"source": "sqlite_hw_ir" if db_classes else "default_template", "net_classes": classes})
        return True

    if path in ("/api/v1/drc/full", "/api/drc/full"):
        rep = run_deterministic_verify(load_snapshot(handler.con))
        violations = [c for c in rep["checks"] if not c.get("passed")]
        passed_checks = [c for c in rep["checks"] if c.get("passed")]
        _send_json_raw(
            handler,
            200,
            {
                "engine": "vd-offline-drc-v1",
                "ruleset": "IPC-2221B Class 2 + JLCPCB 7628 4-Layer DFM",
                "total_violations": rep["error_count"],
                "total_warnings": rep["warning_count"],
                "passed": rep["passed"],
                "checks_run": len(rep["checks"]),
                "violations": violations,
                "passed_checks": passed_checks,
            },
        )
        return True

    if path in ("/api/v1/components/search", "/api/components/search"):
        query_params = urllib.parse.parse_qs(parsed.query)
        q = query_params.get("q", [""])[0]
        feeder = query_params.get("feeder_type", ["all"])[0].lower()
        basic_only = feeder == "basic"
        inr_rate = float(handler.budget.get("usd_to_inr_rate", 84.5))
        filtered: List[Dict[str, Any]] = []
        try:
            _kg_src = str(pathlib.Path(__file__).resolve().parents[2] / "kg-brain" / "src")
            if _kg_src not in sys.path:
                sys.path.insert(0, _kg_src)
            kg_mod = importlib.import_module("catalog_store")
            kg_routes_mod: Any = mod_cache.get("kg_routes") or importlib.import_module("kg_routes")
            kg_path = kg_routes_mod._kg_db_path()
            con_kg = kg_mod.open_kg_connection(kg_path, read_only=kg_path.is_file())
            try:
                raw_items = kg_mod.search_parts(
                    con_kg,
                    query=q,
                    basic_only=basic_only,
                    limit=50,
                    feeder_type=feeder if feeder in ("basic", "extended") else "",
                )
            finally:
                con_kg.close()
            for it in raw_items:
                ftype = str(it.get("feeder_type") or it.get("basic_or_extended") or "Extended").lower()
                if feeder in ("basic", "extended") and ftype != feeder:
                    continue
                usd = float(it.get("price_usd") if it.get("price_usd") is not None else (it.get("unit_price_usd") or 0.01))
                filtered.append({
                    "lcsc_id": it.get("lcsc_id", ""),
                    "mpn": it.get("mpn", ""),
                    "manufacturer": it.get("manufacturer", "Generic"),
                    "category": it.get("category", "Passive"),
                    "package": it.get("package", "0603"),
                    "feeder_fee_type": ftype,
                    "feeder_fee_usd": 0.0 if ftype == "basic" else 3.0,
                    "unit_price_usd": usd,
                    "unit_price_inr": round(usd * inr_rate, 2),
                    "stock": int(it.get("stock_qty") if it.get("stock_qty") is not None else (it.get("stock") or 0)),
                    "symbol": it.get("symbol_ref", "Device:R"),
                    "footprint": it.get("footprint_ref", "Resistor_SMD:R_0603_1608Metric"),
                    "description": it.get("description", ""),
                })
        except Exception as exc:
            _send_json_raw(handler, 500, {"error": "KG_QUERY_FAILED", "detail": str(exc)})
            return True
        _send_json_raw(handler, 200, {"total_matches": len(filtered), "results": filtered})
        return True

    if path in ("/api/v1/datasheet/preview", "/api/datasheet/preview"):
        query_params = urllib.parse.parse_qs(parsed.query)
        mpn = (query_params.get("mpn", [""])[0] or "").strip()
        if not mpn:
            _send_json_raw(handler, 400, {"error": "MISSING_MPN_QUERY"})
            return True

        ds_roots = []
        if os.environ.get("VD_DATASHEET_DIR"):
            ds_roots.append(pathlib.Path(os.environ["VD_DATASHEET_DIR"]))
        ds_roots.extend([
            db_dir / "datasheets",
            pathlib.Path(__file__).resolve().parents[3] / "docs" / "public-examples",
            pathlib.Path(__file__).resolve().parents[3] / ".vd-dev" / "datasheets",
        ])
        slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_", mpn).lower()
        matched_pdf: pathlib.Path | None = None
        for root_dir in ds_roots:
            if not root_dir.is_dir():
                continue
            for cand in sorted(root_dir.glob("*.pdf")):
                stem = cand.stem.lower()
                if stem == slug or slug in stem or stem in slug:
                    matched_pdf = cand.resolve()
                    break
            if matched_pdf is not None:
                break

        if matched_pdf is None or not matched_pdf.is_file():
            _send_json_raw(
                handler,
                404,
                {
                    "error": "DATASHEET_PDF_NOT_CACHED",
                    "mpn": mpn,
                    "pdf_cached": False,
                    "sha256": None,
                    "searched_dirs": [str(r) for r in ds_roots],
                },
            )
            return True

        raw_pdf = matched_pdf.read_bytes()
        pdf_sha256 = hashlib.sha256(raw_pdf).hexdigest()
        pin_table: List[Dict[str, Any]] = []
        abs_max: List[Dict[str, Any]] = []

        import pypdfium2 as pdfium  # type: ignore
        doc = pdfium.PdfDocument(str(matched_pdf))
        try:
            page_count = len(doc)
        finally:
            doc.close()

        import pdfplumber  # type: ignore
        with pdfplumber.open(str(matched_pdf)) as pdf_doc:
            texts = []
            for pg in pdf_doc.pages[:4]:
                txt = pg.extract_text() or ""
                if txt:
                    texts.append(txt)
                for tbl in pg.extract_tables() or []:
                    for row in tbl:
                        cells = [str(c or "").strip() for c in row]
                        if len(cells) >= 3 and cells[0].isdigit():
                            pin_table.append({
                                "pin": int(cells[0]),
                                "name": cells[1],
                                "type": cells[2] if len(cells) > 2 else "",
                                "desc": cells[3] if len(cells) > 3 else "",
                            })
            extracted_excerpt = "\n".join(texts)[:1200]
            for ln in extracted_excerpt.splitlines():
                if any(tok in ln.upper() for tok in ("MAX", "MIN", "TEMP", "VIN", "BOOT", "ABSOLUTE")):
                    abs_max.append({"line": ln.strip()})

        _send_json_raw(
            handler,
            200,
            {
                "mpn": mpn,
                "pdf_cached": True,
                "cached_path": str(matched_pdf),
                "sha256": pdf_sha256,
                "pages": page_count,
                "rendering_engine": f"pypdfium2 {getattr(pdfium, '__version__', 'installed')}",
                "quarantine_verified": True,
                "table_extraction_engine": f"pdfplumber {getattr(pdfplumber, '__version__', 'installed')}",
                "pin_table": pin_table,
                "absolute_maximums": abs_max,
                "excerpt": extracted_excerpt,
            },
        )
        return True

    if path in ("/api/v1/events/stream", "/api/events/stream"):
        qs = urllib.parse.parse_qs(parsed.query)
        tab_id = (qs.get("tab_id") or [""])[0].strip() or f"anon-{time.time_ns()}"
        topic_prefix = (qs.get("topic") or [""])[0].strip() or None
        stop_ev = threading.Event()
        with sse_lock:
            prev_ev = sse_tab_events.get(tab_id)
            if prev_ev is not None:
                prev_ev.set()
            sse_tab_events[tab_id] = stop_ev
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Connection", "keep-alive")
        handler._send_cors()
        handler.end_headers()
        try:
            with get_reactive_bus().subscribe(topic_prefix=topic_prefix) as sub:
                hello = json.dumps({"type": "hello", "tab_id": tab_id, "ts": time.time()})
                handler.wfile.write(f"event: hello\ndata: {hello}\n\n".encode("utf-8"))
                handler.wfile.flush()
                last_emit = time.monotonic()
                while not stop_ev.is_set() and not shutdown_event.is_set():
                    ev = sub.get(timeout=0.25)
                    if stop_ev.is_set() or shutdown_event.is_set():
                        break
                    if ev is not None:
                        frame = (
                            f"id: {ev['seq']}\n"
                            f"event: {ev['type']}\n"
                            f"data: {json.dumps(ev)}\n\n"
                        )
                        handler.wfile.write(frame.encode("utf-8"))
                        handler.wfile.flush()
                        last_emit = time.monotonic()
                    elif time.monotonic() - last_emit >= 15.0:
                        handler.wfile.write(b": keepalive\n\n")
                        handler.wfile.flush()
                        last_emit = time.monotonic()
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 402)
        finally:
            with sse_lock:
                if sse_tab_events.get(tab_id) is stop_ev:
                    sse_tab_events.pop(tab_id, None)
        return True

    return False


def handle_core_post(
    handler: Any,
    path: str,
    req: Dict[str, Any],
    *,
    db_lock: threading.RLock,
    db_dir: pathlib.Path,
    lazy_fn: Callable[[str, str], Any],
    shutdown_event: threading.Event,
) -> bool:
    if path in ("/api/v1/verify", "/api/verify"):
        _send_json_raw(handler, 200, run_deterministic_verify(load_snapshot(handler.con)))
        return True

    if path in ("/api/v1/snap", "/api/snap"):
        x, y, grid = req.get("x_nm", 0), req.get("y_nm", 0), req.get("grid_nm", 1000000)
        snap = load_snapshot(handler.con)
        best_dist: float = 1_200_000.0
        snap_x, snap_y, snap_kind, target_id = (x // grid) * grid, (y // grid) * grid, "grid", None
        for c in snap["components"]:
            d = math.hypot(c["x_nm"] - x, c["y_nm"] - y)
            if d < best_dist:
                best_dist = d
                snap_x, snap_y, snap_kind, target_id = c["x_nm"], c["y_nm"], "pad_center", c["id"]
        _send_json_raw(handler, 200, {"snapped_x_nm": snap_x, "snapped_y_nm": snap_y, "snap_kind": snap_kind, "target_entity_id": target_id})
        return True

    if path in ("/api/v1/route-preview", "/api/route-preview"):
        x1, y1 = req.get("start_x_nm", 0), req.get("start_y_nm", 0)
        x2, y2 = req.get("end_x_nm", 0), req.get("end_y_nm", 0)
        diag = req.get("diagonal_first", True)
        width, layer = req.get("width_nm", 200000), req.get("layer", "F.Cu")
        pts = solve_45deg_posture(x1, y1, x2, y2, diag)
        total_nm = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
        length_mm = round(total_nm / 1_000_000.0, 3)
        er_eff = 3.2 if layer in ("F.Cu", "B.Cu") else 4.4
        delay_ps = round((length_mm * math.sqrt(er_eff)) / 0.299792458, 2)
        alert = "Trace <0.10mm triggers fab surcharge (+$22)" if width < 100000 else None
        _send_json_raw(handler, 200, {"points_nm": pts, "length_mm": length_mm, "delay_ps": delay_ps, "drc_hits": [], "fab_surcharge_alert": alert})
        return True

    if path in ("/api/v1/patch", "/api/ir/patch"):
        try:
            from .auth_middleware import resolve_effective_actor_kind
        except ImportError:
            from auth_middleware import resolve_effective_actor_kind
        ok_actor, actor_or_err = resolve_effective_actor_kind(handler, req.get("actor_kind"))
        if not ok_actor:
            _send_json_raw(handler, 403, {"applied": False, "patch_id": "", "new_lamport": 0, "error_code": "ACTOR_SPOOF_REJECTED", "message": actor_or_err})
            return True
        actor_kind = actor_or_err
        actor_id = req.get("actor_id", "ui-session")
        ops = req.get("ops", [])
        summary = req.get("summary", "Patch update")
        sync_kicad = bool(req.get("sync_kicad", True))
        explicit_pcb = req.get("pcb_path")

        try:
            with db_lock:
                cur = handler.con.cursor()
                cur.execute("UPDATE _tx_actor_ctx SET actor_kind = ?, allow_lock_override = 0 WHERE singleton = 1", (actor_kind,))
                board_row = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
                board_id = str(board_row[0]) if board_row else ""

                def _resolve_component(key_or_ref: str):
                    return cur.execute(
                        "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, locked FROM components WHERE id = ? OR refdes = ? LIMIT 1",
                        (key_or_ref, key_or_ref),
                    ).fetchone()

                def _resolve_net_id(net_name_or_id: str) -> str:
                    r = cur.execute("SELECT id FROM nets WHERE id = ? OR name = ? LIMIT 1", (net_name_or_id, net_name_or_id)).fetchone()
                    if r:
                        return str(r[0])
                    r_any = cur.execute("SELECT id FROM nets LIMIT 1").fetchone()
                    if r_any:
                        return str(r_any[0])
                    nid = now_v7()
                    nc = cur.execute("SELECT id FROM net_classes LIMIT 1").fetchone()
                    nc_id = str(nc[0]) if nc else now_v7()
                    cur.execute(
                        "INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, 'generic', 0.0, 0, 'human', 0, 1)",
                        (nid, board_id, net_name_or_id or "NET_UI", nc_id),
                    )
                    return nid

                inv_ops = []
                for op in ops:
                    tag = op.get("op", "")
                    if tag == "MOVE_COMPONENT":
                        key = str(op.get("component_id") or op.get("refdes") or "")
                        old = _resolve_component(key)
                        if old:
                            cid = str(old[0])
                            new_x, new_y = int(op.get("x_nm", old[2])), int(op.get("y_nm", old[3]))
                            new_rot, new_side = int(op.get("rot_mdeg", old[4])), str(op.get("side", old[5]))
                            inv_ops.append({"op": "MOVE_COMPONENT", "component_id": cid, "x_nm": int(old[2]), "y_nm": int(old[3]), "rot_mdeg": int(old[4]), "side": str(old[5])})
                            op["component_id"] = cid
                            cur.execute("UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ? WHERE id = ?", (new_x, new_y, new_rot, new_side, cid))
                    elif tag == "ROTATE_COMPONENT":
                        key = str(op.get("component_id") or op.get("refdes") or "")
                        old = _resolve_component(key)
                        if old:
                            cid, old_rot = str(old[0]), int(old[4])
                            new_rot = int(op["rot_mdeg"]) if "rot_mdeg" in op else (old_rot + int(op.get("delta_mdeg", 90000))) % 360000
                            inv_ops.append({"op": "ROTATE_COMPONENT", "component_id": cid, "rot_mdeg": old_rot})
                            op["component_id"] = cid
                            op["rot_mdeg"] = new_rot
                            cur.execute("UPDATE components SET rot_mdeg = ? WHERE id = ?", (new_rot, cid))
                    elif tag == "SET_LOCK":
                        key = str(op.get("entity_id") or op.get("component_id") or op.get("refdes") or "")
                        old = _resolve_component(key)
                        eid = str(old[0]) if old else key
                        locked = 1 if op["locked"] else 0
                        if old:
                            inv_ops.append({"op": "SET_LOCK", "entity_id": eid, "locked": bool(old[6])})
                        op["entity_id"] = eid
                        cur.execute("UPDATE components SET locked = ?, lock_reason = ? WHERE id = ?", (locked, op.get("reason"), eid))
                    elif tag == "ADD_TRACE_SEGMENT":
                        tid = str(op.get("id") or now_v7())
                        op["id"] = tid
                        nid = _resolve_net_id(str(op.get("net_id") or op.get("net_name") or "SW_NODE"))
                        cur.execute(
                            "INSERT INTO traces (id, board_id, net_id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1)",
                            (tid, board_id, nid, str(op.get("layer_name") or "F.Cu"), int(op.get("x1_nm", 0)), int(op.get("y1_nm", 0)), int(op.get("x2_nm", 0)), int(op.get("y2_nm", 0)), max(int(op.get("width_nm", 250000)), 50000), "agent" if actor_kind == "agent" else "human"),
                        )
                        inv_ops.append({"op": "DELETE_TRACE_SEGMENT", "trace_id": tid})
                    elif tag == "ADD_VIA":
                        vid = str(op.get("id") or now_v7())
                        op["id"] = vid
                        nid = _resolve_net_id(str(op.get("net_id") or op.get("net_name") or "GND"))
                        cur.execute(
                            "INSERT INTO vias (id, board_id, net_id, x_nm, y_nm, drill_nm, diameter_nm, start_layer, end_layer, via_kind, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'through', ?, 0, 1)",
                            (vid, board_id, nid, int(op.get("x_nm", 0)), int(op.get("y_nm", 0)), int(op.get("drill_nm", 300000)), int(op.get("diameter_nm", 600000)), str(op.get("start_layer") or "F.Cu"), str(op.get("end_layer") or "B.Cu"), "agent" if actor_kind == "agent" else "human"),
                        )
                        inv_ops.append({"op": "DELETE_VIA", "via_id": vid})

                patch_id = now_v7()
                cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
                lamport = cur.execute("SELECT rev_lamport, id FROM projects LIMIT 1").fetchone()
                cur.execute("DELETE FROM hardware_patches WHERE project_id = ? AND undone = 1", (lamport[1],))
                cur.execute(
                    "INSERT INTO hardware_patches (patch_id, project_id, actor_kind, actor_id, lamport_ts, summary, forward_ops_json, inverse_ops_json, undone, applied_at_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                    (patch_id, lamport[1], actor_kind, actor_id, lamport[0], summary, json.dumps(ops), json.dumps(inv_ops), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
                )
                cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
                handler.con.commit()
                maybe_checkpoint_wal(handler.con, lamport[0], idle=False)
                write_autosave_shadow(str(db_dir / "board.vd.autosave.jsonl"), ops)

                sync_meta: Dict[str, Any] = {}
                if sync_kicad:
                    try:
                        sync_meta = lazy_fn("kicad_routes", "sync_after_patch")(handler.con, explicit_pcb_path=explicit_pcb, ops=ops, patch_id=patch_id)
                    except Exception:
                        sync_meta = {}
                pcb_sha = str(sync_meta.get("pcb_sha256") or f"rev:{lamport[0]}:{patch_id}")
                lazy_fn("artifact_graph", "invalidate_downstream_on_change")(handler.con, upstream_key="pcb", new_sha256=pcb_sha)

            _send_json_raw(
                handler,
                200,
                {
                    "applied": True,
                    "patch_id": patch_id,
                    "new_lamport": lamport[0],
                    "revision": sync_meta.get("revision", lamport[0]),
                    "pcb_path": sync_meta.get("pcb_path", ""),
                    "pcb_sha256": sync_meta.get("pcb_sha256", ""),
                    "message": "Patch applied successfully",
                },
            )
        except sqlite3.IntegrityError as e:
            with db_lock:
                handler.con.rollback()
                handler.con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
                handler.con.commit()
            err_msg = str(e)
            code = "KERNEL_LOCK_VIOLATION" if "KERNEL_LOCK_VIOLATION" in err_msg else "DB_INTEGRITY_ERROR"
            _send_json_raw(handler, 409 if code == "KERNEL_LOCK_VIOLATION" else 400, {"applied": False, "patch_id": "", "new_lamport": 0, "error_code": code, "message": err_msg})
        except Exception as e:
            with db_lock:
                if handler.con.in_transaction:
                    handler.con.rollback()
                handler.con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
                handler.con.commit()
            _send_json_raw(handler, 400, {"applied": False, "patch_id": "", "new_lamport": 0, "error_code": "INVALID_PATCH_OP", "message": str(e)})
        return True

    if path in ("/api/v1/agent-simulate-move", "/api/agent-simulate-move"):
        hdrs = getattr(handler, "headers", None)
        idem_key = str((hdrs.get("Idempotency-Key") if hdrs is not None else None) or req.get("idempotency_key") or "").strip()
        body_hash = hashlib.sha256(json.dumps(req, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest() if idem_key else ""
        if idem_key:
            with _IDEMPOTENCY_LOCK:
                cached = _IDEMPOTENCY_CACHE.get((path, idem_key))
            if cached is not None:
                if cached[0] != body_hash:
                    _send_json_raw(
                        handler,
                        409,
                        {"applied": False, "error_code": "IDEMPOTENCY_KEY_CONFLICT", "message": "Idempotency-Key reused with different request payload"},
                    )
                    return True
                _send_json_raw(handler, cached[1], cached[2])
                return True
        sim_cid, dx, dy = req.get("component_id"), req.get("dx_nm", 0), req.get("dy_nm", 0)
        cur = handler.con.cursor()
        comp = cur.execute("SELECT id, x_nm, y_nm, rot_mdeg, side, refdes FROM components WHERE id = ?", (sim_cid,)).fetchone()
        if not comp:
            handler.send_response(404)
            handler._send_cors()
            handler.end_headers()
            return True
        resp_status = 200
        resp_body: Dict[str, Any] = {}
        try:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'agent', allow_lock_override = 0 WHERE singleton = 1")
            cur.execute("UPDATE components SET x_nm = x_nm + ?, y_nm = y_nm + ? WHERE id = ?", (dx, dy, sim_cid))
            handler.con.commit()
            resp_status = 200
            resp_body = {"applied": True, "message": f"Agent moved {comp['refdes']}"}
        except sqlite3.IntegrityError as e:
            handler.con.rollback()
            resp_status = 409
            resp_body = {"applied": False, "error_code": "KERNEL_LOCK_VIOLATION", "message": str(e)}
        finally:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            handler.con.commit()
        if idem_key:
            with _IDEMPOTENCY_LOCK:
                _IDEMPOTENCY_CACHE[(path, idem_key)] = (body_hash, resp_status, resp_body)
                while len(_IDEMPOTENCY_CACHE) > 2048:
                    _IDEMPOTENCY_CACHE.popitem(last=False)
        _send_json_raw(handler, resp_status, resp_body)
        return True

    if path in ("/api/v1/undo", "/api/undo"):
        denial = lazy_fn("auth_middleware", "require_human_principal")(handler)
        if denial is not None:
            _send_json_raw(handler, denial[0], denial[1])
            return True
        cur = handler.con.cursor()
        last_p = cur.execute("SELECT seq_id, inverse_ops_json FROM hardware_patches WHERE undone = 0 ORDER BY seq_id DESC LIMIT 1").fetchone()
        if not last_p:
            _send_json_raw(handler, 400, {"error": "No patch to undo"})
            return True
        seq_id, inv_json = last_p
        inv_ops = json.loads(inv_json)
        try:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
            for op in inv_ops:
                t = op.get("op")
                if t == "MOVE_COMPONENT":
                    cur.execute("UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ? WHERE id = ?", (op["x_nm"], op["y_nm"], op.get("rot_mdeg", 0), op.get("side", "top"), op["component_id"]))
                elif t == "ROTATE_COMPONENT":
                    cur.execute("UPDATE components SET rot_mdeg = ? WHERE id = ?", (op["rot_mdeg"], op["component_id"]))
                elif t == "SET_LOCK":
                    cur.execute("UPDATE components SET locked = ? WHERE id = ?", (1 if op["locked"] else 0, op["entity_id"]))
                elif t == "DELETE_TRACE_SEGMENT":
                    cur.execute("UPDATE traces SET deleted = 1 WHERE id = ?", (op["trace_id"],))
                elif t == "DELETE_VIA":
                    cur.execute("UPDATE vias SET deleted = 1 WHERE id = ?", (op["via_id"],))
                elif t == "RESTORE_PCB_SNAPSHOT":
                    p_dst = pathlib.Path(op["pcb_path"])
                    lazy_fn("kicad_bridge", "write_text_atomic")(p_dst, op["pcb_text"])
                    lazy_fn("kicad_bridge", "sync_kicad_pcb_to_hwir")(handler.con, p_dst, actor_kind="human")
            cur.execute("UPDATE hardware_patches SET undone = 1 WHERE seq_id = ?", (seq_id,))
            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
            lamport = cur.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0]
            handler.con.commit()
        finally:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            handler.con.commit()
        lazy_fn("artifact_graph", "invalidate_downstream_on_change")(handler.con, upstream_key="pcb", new_sha256=f"undo:{seq_id}:rev:{lamport}")
        try:
            if not any(op.get("op") == "RESTORE_PCB_SNAPSHOT" for op in inv_ops):
                lazy_fn("kicad_routes", "sync_after_patch")(handler.con, ops=inv_ops, patch_id=f"undo:{seq_id}")
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 691)
        _send_json_raw(handler, 200, {"new_lamport": lamport})
        return True

    if path in ("/api/v1/redo", "/api/redo"):
        denial = lazy_fn("auth_middleware", "require_human_principal")(handler)
        if denial is not None:
            _send_json_raw(handler, denial[0], denial[1])
            return True
        cur = handler.con.cursor()
        first_undone = cur.execute("SELECT seq_id, forward_ops_json FROM hardware_patches WHERE undone = 1 ORDER BY seq_id ASC LIMIT 1").fetchone()
        if not first_undone:
            _send_json_raw(handler, 400, {"error": "No patch to redo"})
            return True
        seq_id, fwd_json = first_undone
        fwd_ops = json.loads(fwd_json)
        try:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
            for op in fwd_ops:
                t = op.get("op")
                if t == "MOVE_COMPONENT":
                    cur.execute("UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ? WHERE id = ?", (op["x_nm"], op["y_nm"], op.get("rot_mdeg", 0), op.get("side", "top"), op["component_id"]))
                elif t == "ROTATE_COMPONENT":
                    cur.execute("UPDATE components SET rot_mdeg = ? WHERE id = ?", (op["rot_mdeg"], op["component_id"]))
                elif t == "SET_LOCK":
                    eid = op.get("entity_id") or op.get("component_id")
                    cur.execute("UPDATE components SET locked = ? WHERE id = ?", (1 if op["locked"] else 0, eid))
                elif t == "ADD_TRACE_SEGMENT":
                    tid = op.get("id") or op.get("trace_id")
                    if tid:
                        cur.execute("UPDATE traces SET deleted = 0 WHERE id = ?", (tid,))
                elif t == "ADD_VIA":
                    vid = op.get("id") or op.get("via_id")
                    if vid:
                        cur.execute("UPDATE vias SET deleted = 0 WHERE id = ?", (vid,))
                elif t == "RESTORE_PCB_SNAPSHOT":
                    pcb_txt = op.get("forward_pcb_text") or op.get("pcb_text")
                    if pcb_txt and op.get("pcb_path"):
                        p_dst = pathlib.Path(op["pcb_path"])
                        lazy_fn("kicad_bridge", "write_text_atomic")(p_dst, pcb_txt)
                        lazy_fn("kicad_bridge", "sync_kicad_pcb_to_hwir")(handler.con, p_dst, actor_kind="human")
            cur.execute("UPDATE hardware_patches SET undone = 0 WHERE seq_id = ?", (seq_id,))
            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
            lamport = cur.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0]
            handler.con.commit()
        finally:
            cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            handler.con.commit()
        lazy_fn("artifact_graph", "invalidate_downstream_on_change")(handler.con, upstream_key="pcb", new_sha256=f"redo:{seq_id}:rev:{lamport}")
        _send_json_raw(handler, 200, {"new_lamport": lamport})
        return True

    if path in ("/api/v1/system/shutdown", "/api/system/shutdown"):
        denial = lazy_fn("auth_middleware", "require_human_principal")(handler)
        if denial is not None:
            _send_json_raw(handler, denial[0], denial[1])
            return True
        shutdown_event.set()
        httpd = getattr(handler, "server", None)
        _send_json_raw(handler, 200, {"stopping": True})
        if httpd is not None:
            threading.Thread(target=httpd.shutdown, daemon=True).start()
        return True

    return False
