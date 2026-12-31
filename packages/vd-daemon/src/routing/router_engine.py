"""Autorouter execution engine orchestration wrapping MIT KiCadRoutingTools safely."""

from __future__ import annotations

import json
import logging
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Optional

try:
    from ..kicad_bridge import (
        _atom_or_str_val,
        _find_child,
        _find_children,
        format_sexpr,
        mm_to_nm,
        parse_sexpr,
        write_text_atomic,
    )
    from ..kicad_routes import _BRIDGE, broadcast_ws_event
    from ..supervision import SupervisedProcessGroup
except ImportError:
    from kicad_bridge import (  # type: ignore[no-redef]
        _atom_or_str_val,
        _find_child,
        _find_children,
        format_sexpr,
        mm_to_nm,
        parse_sexpr,
        write_text_atomic,
    )
    from kicad_routes import _BRIDGE, broadcast_ws_event  # type: ignore[no-redef]
    from supervision import SupervisedProcessGroup  # type: ignore[no-redef]

from .copper_integrity import (
    CopperLockError,
    snapshot_locked_copper,
    verify_locked_copper_integrity,
)
from .geometry_snapshot import _extract_segments_and_vias, _hash_segment
from .route_recovery import reconcile_incomplete_transactions
from .route_report import IPC2152SizingError, compute_ipc2152_power_width_result
from .route_transaction import RouteTransactionError, RouteTransactionManager

_LOG = logging.getLogger(__name__)
_ROOT = pathlib.Path(__file__).resolve().parents[4]
_KRT_DIR = _ROOT / "vendor" / "ring1-refs" / "KiCadRoutingTools"
_KRT_SITE = _ROOT / "vendor" / "ring1-refs" / ".krt-site"

_ROUTER_SUPERVISOR = SupervisedProcessGroup()
_ROUTE_LOCK = threading.Lock()
_ROUTE_STATE: dict[str, Any] = {
    "running": False,
    "cancelled": False,
    "proc": None,
    "last_status": "idle",
    "last_wirelength_mm": 0.0,
    "last_routed_segments": 0,
    "last_drc_errors": None,
}


def find_krt_engine() -> dict[str, Any]:
    route_py = _KRT_DIR / "py_router" / "route.py"
    pyd = _KRT_DIR / "rust_router" / "grid_router.pyd"
    so_list = (
        list((_KRT_DIR / "rust_router").glob("grid_router*.so"))
        if (_KRT_DIR / "rust_router").is_dir()
        else []
    )
    native_mod = pyd if pyd.is_file() else (so_list[0] if so_list else None)
    return {
        "installed": route_py.is_file() and (native_mod is not None),
        "route_py": str(route_py) if route_py.is_file() else None,
        "rust_binary": str(native_mod) if native_mod else None,
        "site_dir": str(_KRT_SITE) if _KRT_SITE.is_dir() else None,
        "setup_hint": "Run python vendor/ring1-refs/KiCadRoutingTools/build_router.py if binary is missing.",
    }


def strip_unlocked_segments_for_nets(
    pcb_path: pathlib.Path,
    target_nets: list[str] | None,
    locked_trace_hashes: set[str],
) -> int:
    """
    Removes unlocked track segments for target nets before routing while preserving
    every locked trace (`locked = 1` SHA-256 match) untouched as an obstacle.
    """
    trees = parse_sexpr(pcb_path.read_text(encoding="utf-8", errors="replace"))
    root = (
        trees[0]
        if (
            isinstance(trees, list)
            and trees
            and isinstance(trees[0], list)
            and _atom_or_str_val(trees[0][0]) == "kicad_pcb"
        )
        else trees
    )
    net_map: dict[int, str] = {}
    for net_n in _find_children(root, "net"):
        if len(net_n) >= 3:
            try:
                net_map[int(_atom_or_str_val(net_n[1]))] = str(_atom_or_str_val(net_n[2]))
            except (TypeError, ValueError, IndexError) as exc:
                _LOG.debug("Skipping malformed net node in PCB extract: %s", exc)

    target_set = set(target_nets) if target_nets else None
    removed = 0
    new_root: list[Any] = []
    for item in root:
        if isinstance(item, list) and item and _atom_or_str_val(item[0]) == "segment":
            st = _find_child(item, "start")
            en = _find_child(item, "end")
            wd = _find_child(item, "width")
            ly = _find_child(item, "layer")
            nt = _find_child(item, "net")
            if st and en and wd and ly:
                n_idx = int(_atom_or_str_val(nt[1])) if (nt and len(nt) >= 2) else 0
                n_name = net_map.get(n_idx, "")
                seg_obj = {
                    "layer": str(_atom_or_str_val(ly[1])),
                    "x1_nm": mm_to_nm(_atom_or_str_val(st[1])),
                    "y1_nm": mm_to_nm(_atom_or_str_val(st[2])),
                    "x2_nm": mm_to_nm(_atom_or_str_val(en[1])),
                    "y2_nm": mm_to_nm(_atom_or_str_val(en[2])),
                    "width_nm": mm_to_nm(_atom_or_str_val(wd[1])),
                    "net_name": n_name,
                }
                h = _hash_segment(seg_obj)
                if h not in locked_trace_hashes and (target_set is None or n_name in target_set):
                    removed += 1
                    continue
        new_root.append(item)

    if removed > 0:
        write_text_atomic(pcb_path, format_sexpr(new_root) + "\n")
    return removed


def cancel_active_route() -> dict[str, Any]:
    with _ROUTE_LOCK:
        _ROUTE_STATE["cancelled"] = True
        proc = _ROUTE_STATE.get("proc")
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError as exc:
                _LOG.warning("Failed to terminate autorouter process: %s", exc)
        _ROUTER_SUPERVISOR.close()
        _ROUTE_STATE["running"] = False
        _ROUTE_STATE["proc"] = None
        _ROUTE_STATE["last_status"] = "cancelled"
    return {"ok": True, "status": "cancelled"}


def _detect_power_nets(con: sqlite3.Connection, pcb_nets: set[str]) -> list[str]:
    power_nets: set[str] = set()
    try:
        rows = con.execute(
            "SELECT name FROM nets WHERE signal_role = 'power' AND COALESCE(deleted, 0) = 0"
        ).fetchall()
        for (name,) in rows:
            if name and str(name) in pcb_nets:
                power_nets.add(str(name))
    except sqlite3.Error as exc:
        _LOG.debug("Could not query power nets from HW-IR: %s", exc)
    for n in pcb_nets:
        nu = n.upper()
        if any(k in nu for k in ("+", "VBUS", "VIN", "VDD", "VCC", "VBAT", "SW")):
            power_nets.add(n)
    return sorted(power_nets) or ["+3.3V", "+12V"]


def _resolve_power_net_sizing(
    con: sqlite3.Connection,
    power_nets: list[str],
    default_current_a: float,
    default_max_delta_t_c: float,
    thickness_nm: int,
    is_external: bool,
) -> tuple[dict[str, float], dict[str, Any]]:
    widths_by_net: dict[str, float] = {}
    reports_by_net: dict[str, Any] = {}
    nc_width_override: dict[str, float] = {}
    try:
        for name, tw_nm in con.execute(
            "SELECT n.name, nc.trace_width_nm FROM nets n JOIN net_classes nc ON nc.id = n.net_class_id WHERE COALESCE(n.deleted, 0) = 0"
        ).fetchall():
            if name and tw_nm and int(tw_nm) > 0:
                nc_width_override[str(name)] = round(int(tw_nm) / 1_000_000.0, 4)
    except sqlite3.Error:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 202)

    for pnet in power_nets:
        res = compute_ipc2152_power_width_result(
            current_a=default_current_a,
            max_delta_t_c=default_max_delta_t_c,
            thickness_nm=thickness_nm,
            is_external=is_external,
        )
        reports_by_net[pnet] = res
        if res["status"] == "PASS" and res["width_mm"] is not None:
            widths_by_net[pnet] = float(res["width_mm"])
        elif pnet in nc_width_override and nc_width_override[pnet] > 0:
            widths_by_net[pnet] = nc_width_override[pnet]
            reports_by_net[pnet]["override_source"] = "hwir_netclass"
        else:
            raise IPC2152SizingError(
                f"IPC2152_{res['status']}",
                f"Fail-closed IPC-2152 power trace sizing failed for {pnet}: {res['reason']}",
                res,
            )
    return widths_by_net, reports_by_net


def run_autoroute(
    con: sqlite3.Connection,
    pcb_path: pathlib.Path,
    nets: list[str] | None = None,
    diff_pairs: list[str] | None = None,
    track_width_mm: float = 0.25,
    clearance_mm: float = 0.2,
    diff_pair_gap_mm: float = 0.15,
    reroute_unlocked: bool = False,
    preview_only: bool = False,
    run_drc: bool = True,
    timeout_sec: float = 60.0,
    power_current_a: float = 2.0,
    power_max_delta_t_c: float = 20.0,
    power_thickness_nm: int = 35_000,
    power_is_external: bool = True,
    fault_hook: Optional[Callable[[str, dict[str, Any]], None]] = None,
) -> dict[str, Any]:
    eng = find_krt_engine()
    if not eng["installed"] or not eng["route_py"]:
        return {
            "ok": False,
            "error_code": "ROUTER_UNAVAILABLE",
            "error": "KiCadRoutingTools binary/script missing. " + eng["setup_hint"],
            "engine": eng,
        }

    pcb_path = pathlib.Path(pcb_path).resolve()
    reconcile_incomplete_transactions(con, pcb_path)

    if run_drc and not preview_only:
        cli_info = _BRIDGE.find_kicad_cli() if hasattr(_BRIDGE, "find_kicad_cli") else None
        if cli_info is not None and not cli_info.get("installed"):
            return {
                "ok": False,
                "error_code": "DRC_UNAVAILABLE",
                "error": "run_drc=True requested, but kicad-cli is not installed on host PATH or standard locations.",
                "requires_tool": "kicad-cli",
            }

    try:
        snap = snapshot_locked_copper(con, pcb_path)
    except CopperLockError as exc:
        _ROUTE_STATE["last_status"] = "lock_violation"
        return {
            "ok": False,
            "error_code": exc.error_code,
            "error": str(exc),
        }

    locked_hash_set = set(snap["trace_hashes"].values())
    orig_pcb_text = pcb_path.read_text(encoding="utf-8", errors="replace")
    orig_segs, _orig_vias, orig_net_map = _extract_segments_and_vias(pcb_path)
    orig_seg_hashes = {_hash_segment(s) for s in orig_segs}
    locked_net_set = set(snap.get("locked_nets", []))
    target_nets = nets
    if target_nets is None and locked_net_set:
        target_nets = sorted({n for n in orig_net_map.values() if n and n not in locked_net_set})

    power_nets = _detect_power_nets(con, set(orig_net_map.values()))
    try:
        power_widths_map, power_reports = _resolve_power_net_sizing(
            con,
            power_nets,
            power_current_a,
            power_max_delta_t_c,
            power_thickness_nm,
            power_is_external,
        )
    except IPC2152SizingError as exc:
        _ROUTE_STATE["last_status"] = "ipc2152_rejected"
        return {
            "ok": False,
            "error_code": exc.error_code,
            "error": str(exc),
            "ipc2152_detail": exc.detail,
        }

    power_w_mm = max(power_widths_map.values()) if power_widths_map else 0.0

    tx_mgr = RouteTransactionManager(con, pcb_path, fault_hook=fault_hook)
    tx_rec = tx_mgr.prepare() if not preview_only else None

    with tempfile.TemporaryDirectory(prefix="vd_krt_run_") as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        in_pcb = tmp / pcb_path.name
        out_pcb = tmp / f"routed_{pcb_path.name}"
        report_json = tmp / "route_report.json"

        shutil.copy2(pcb_path, in_pcb)
        pro_src = pcb_path.with_suffix(".kicad_pro")
        if pro_src.is_file():
            shutil.copy2(pro_src, tmp / pro_src.name)

        ripped_count = 0
        if reroute_unlocked:
            ripped_count = strip_unlocked_segments_for_nets(in_pcb, target_nets, locked_hash_set)

        cmd: list[str] = [
            sys.executable,
            eng["route_py"],
            str(in_pcb),
            "--output",
            str(out_pcb),
            "--overwrite",
            "--track-width",
            f"{track_width_mm:.3f}",
            "--clearance",
            f"{clearance_mm:.3f}",
            "--power-nets",
            *power_nets,
            "--power-nets-widths",
            *[f"{power_widths_map[pn]:.2f}" for pn in power_nets],
            "--json-out",
            str(report_json),
        ]
        if target_nets:
            cmd.extend(["--nets", *target_nets])
        if diff_pairs:
            cmd.extend(["--diff-pairs", *diff_pairs, "--diff-pair-gap", f"{diff_pair_gap_mm:.3f}"])

        env = dict(os.environ)
        py_paths = [p for p in (eng.get("site_dir"), str(_KRT_DIR), env.get("PYTHONPATH")) if p]
        env["PYTHONPATH"] = os.pathsep.join(py_paths)

        with _ROUTE_LOCK:
            _ROUTE_STATE["running"] = True
            _ROUTE_STATE["cancelled"] = False
            _ROUTE_STATE["last_status"] = "routing"

        t0 = time.time()
        try:
            proc = _ROUTER_SUPERVISOR.spawn(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            with _ROUTE_LOCK:
                _ROUTE_STATE["proc"] = proc
            stdout_txt, stderr_txt = proc.communicate(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            cancel_active_route()
            if tx_rec is not None:
                reconcile_incomplete_transactions(con, pcb_path)
            return {"ok": False, "error_code": "ROUTER_TIMEOUT", "error": f"KiCadRoutingTools timed out after {timeout_sec}s"}
        finally:
            with _ROUTE_LOCK:
                _ROUTE_STATE["proc"] = None
                _ROUTE_STATE["running"] = False

        if _ROUTE_STATE.get("cancelled"):
            if tx_rec is not None:
                reconcile_incomplete_transactions(con, pcb_path)
            return {"ok": False, "cancelled": True, "error": "Autorouting cancelled by user"}

        if proc.returncode != 0 or not out_pcb.is_file():
            if tx_rec is not None:
                reconcile_incomplete_transactions(con, pcb_path)
            _ROUTE_STATE["last_status"] = "router_unavailable"
            err_msg = (
                stderr_txt
                or stdout_txt
                or f"KiCadRoutingTools exited with code {proc.returncode} without emitting routed PCB"
            ).strip()
            return {
                "ok": False,
                "error_code": "ROUTER_UNAVAILABLE",
                "error": err_msg[:400],
                "requires_tool": "kicad-routing-tools",
                "elapsed_sec": round(time.time() - t0, 2),
            }

        ok_lock, lock_err = verify_locked_copper_integrity(snap, out_pcb)
        if not ok_lock:
            if tx_rec is not None:
                reconcile_incomplete_transactions(con, pcb_path)
            _ROUTE_STATE["last_status"] = "lock_violation"
            return {"ok": False, "error_code": "COPPER_LOCK_VIOLATION", "error": lock_err}

        if run_drc and not preview_only:
            try:
                cand_drc = _BRIDGE.run_drc(out_pcb, con=None)
            except FileNotFoundError as exc:
                if tx_rec is not None:
                    reconcile_incomplete_transactions(con, pcb_path)
                _ROUTE_STATE["last_status"] = "drc_unavailable"
                return {
                    "ok": False,
                    "error_code": "DRC_UNAVAILABLE",
                    "error": str(exc),
                    "requires_tool": "kicad-cli",
                    "elapsed_sec": round(time.time() - t0, 2),
                }
            if cand_drc and cand_drc.get("error_code") == "TOOL_MISSING_UNVERIFIED":
                if tx_rec is not None:
                    reconcile_incomplete_transactions(con, pcb_path)
                _ROUTE_STATE["last_status"] = "drc_unavailable"
                return {
                    "ok": False,
                    "error_code": "DRC_UNAVAILABLE",
                    "error": cand_drc.get("error", "kicad-cli missing"),
                    "requires_tool": "kicad-cli",
                    "elapsed_sec": round(time.time() - t0, 2),
                }
            if cand_drc and int(cand_drc.get("error_count", 0)) > 0:
                if tx_rec is not None:
                    reconcile_incomplete_transactions(con, pcb_path)
                _ROUTE_STATE["last_status"] = "candidate_drc_failed"
                return {
                    "ok": False,
                    "error_code": "CANDIDATE_DRC_FAILED",
                    "error": f"Candidate routed PCB failed DRC with {cand_drc['error_count']} error(s); live PCB preserved.",
                    "drc": cand_drc,
                    "elapsed_sec": round(time.time() - t0, 2),
                }

        new_segs, new_vias, _ = _extract_segments_and_vias(out_pcb)
        routed_new_segs = [s for s in new_segs if _hash_segment(s) not in orig_seg_hashes]
        routed_summary = json.loads(report_json.read_text(encoding="utf-8")) if report_json.is_file() else {}

        total_len_mm = 0.0
        for s in routed_new_segs:
            dx = (s["x2_nm"] - s["x1_nm"]) / 1_000_000.0
            dy = (s["y2_nm"] - s["y1_nm"]) / 1_000_000.0
            total_len_mm += (dx * dx + dy * dy) ** 0.5
        est_mohm = round(total_len_mm * (0.491 / max(0.15, track_width_mm)), 2)

        if preview_only:
            return {
                "ok": True,
                "preview_only": True,
                "ripped_unlocked": ripped_count,
                "new_segments_count": len(routed_new_segs),
                "ghost_segments": routed_new_segs[:80],
                "vias_count": len(new_vias),
                "locked_traces_verified": len(snap["trace_hashes"]),
                "ipc2152_power_width_mm": power_w_mm,
                "ipc2152_reports": power_reports,
                "wirelength_mm": round(total_len_mm, 2),
                "parasitic_mohm": est_mohm,
                "krt_summary": routed_summary,
                "elapsed_sec": round(time.time() - t0, 2),
            }

        assert tx_rec is not None
        routed_pcb_text = out_pcb.read_text(encoding="utf-8", errors="replace")
        try:
            tx_rec = tx_mgr.validate(tx_rec, routed_pcb_text)
        except RouteTransactionError as exc:
            reconcile_incomplete_transactions(con, pcb_path)
            return {"ok": False, "error_code": exc.error_code, "error": str(exc)}

        tx_rec, pcb_sha = tx_mgr.stage(tx_rec, routed_pcb_text)
        tx_rec, sync_res = tx_mgr.commit_hwir(
            tx_rec,
            orig_pcb_text=orig_pcb_text,
            routed_new_segs_count=len(routed_new_segs),
            total_len_mm=total_len_mm,
        )
        tx_rec, rev = tx_mgr.reconcile(tx_rec)

        drc_res: dict[str, Any] | None = None
        if run_drc:
            drc_res = _BRIDGE.run_drc(pcb_path, con=con)
            broadcast_ws_event(
                {
                    "type": "drc_updated",
                    "error_count": drc_res["error_count"],
                    "warning_count": drc_res["warning_count"],
                }
            )

        _ROUTE_STATE["last_status"] = "completed"
        _ROUTE_STATE["last_wirelength_mm"] = round(total_len_mm, 2)
        _ROUTE_STATE["last_routed_segments"] = len(routed_new_segs)
        _ROUTE_STATE["last_drc_errors"] = drc_res["error_count"] if drc_res else None

        broadcast_ws_event(
            {
                "type": "patch_applied",
                "revision": rev,
                "pcb_path": str(pcb_path),
                "pcb_sha256": pcb_sha,
                "autorouted_segments": len(routed_new_segs),
            }
        )

        return {
            "ok": True,
            "preview_only": False,
            "tx_uuid": tx_rec["tx_uuid"],
            "revision": rev,
            "pcb_sha256": pcb_sha,
            "ripped_unlocked": ripped_count,
            "new_segments_count": len(routed_new_segs),
            "total_segments": len(new_segs),
            "vias_count": len(new_vias),
            "locked_traces_verified": len(snap["trace_hashes"]),
            "locked_snapshot_hashes": snap["trace_hashes"],
            "ipc2152_power_width_mm": power_w_mm,
            "ipc2152_reports": power_reports,
            "wirelength_mm": round(total_len_mm, 2),
            "parasitic_mohm": est_mohm,
            "hwir_sync": sync_res,
            "drc": drc_res,
            "krt_summary": routed_summary,
            "elapsed_sec": round(time.time() - t0, 2),
        }
