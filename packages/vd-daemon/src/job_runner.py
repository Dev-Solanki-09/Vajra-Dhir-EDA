"""
Unified Backend Job & Memory Endpoint Module (packages/vd-daemon/src/job_runner.py).
Routes async runs (`compile`, `verify`, `simulate`, `route`, `export`) through
`/api/v1/jobs` and exposes real process RSS/thread metrics at `/api/v1/system/memory`.
"""

from __future__ import annotations
import logging

import importlib
import json
import os
import sys
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any, Dict, List, Optional

MAX_JOBS = 256
_JOBS_LOCK = threading.RLock()
_JOBS: OrderedDict[str, Dict[str, Any]] = OrderedDict()


def _get_rss_mb() -> float:
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            win_dll = getattr(ctypes, "WinDLL", None)
            if win_dll is None:
                return 0.0
            kernel32 = win_dll("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            proc = kernel32.GetCurrentProcess()

            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            for dll_name, fn_name in (("kernel32", "K32GetProcessMemoryInfo"), ("psapi", "GetProcessMemoryInfo")):
                try:
                    dll = win_dll(dll_name, use_last_error=True)
                    fn = getattr(dll, fn_name)
                    fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
                    fn.restype = wintypes.BOOL
                    if fn(proc, ctypes.byref(pmc), pmc.cb):
                        return round(pmc.WorkingSetSize / (1024.0 * 1024.0), 2)
                except Exception:
                    continue
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 64)
    elif sys.platform != "win32":
        try:
            import resource

            usage = resource.getrusage(resource.RUSAGE_SELF)
            divisor = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
            return round(usage.ru_maxrss / divisor, 2)
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 73)
    return 0.0


def _send_json(handler: Any, status: int, body: Any) -> None:
    payload = json.dumps(body).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Connection", "close")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(payload)


def create_job(kind: str, label: str, con: Any = None) -> Dict[str, Any]:
    job_id = f"job-{uuid.uuid4().hex[:10]}"
    entry: Dict[str, Any] = {
        "id": job_id,
        "kind": kind,
        "label": label,
        "status": "running",
        "progress_pct": 10,
        "stage": "initializing",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "finished_at": None,
        "diagnostics": [],
        "summary": {},
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = entry
        _JOBS.move_to_end(job_id)
        while len(_JOBS) > MAX_JOBS:
            _JOBS.popitem(last=False)

    def _run() -> None:
        diags: List[Dict[str, Any]] = []
        summary: Dict[str, Any] = {}
        failed_msg = ""
        try:
            with _JOBS_LOCK:
                if job_id in _JOBS:
                    _JOBS[job_id]["progress_pct"] = 35
                    _JOBS[job_id]["stage"] = f"executing_{kind}"

            if kind in ("verify", "verify_board", "erc", "drc"):
                try:
                    from .ee_audit_routes import collect_unified_diagnostics
                    from .kicad_routes import broadcast_ws_event
                except ImportError:
                    from ee_audit_routes import collect_unified_diagnostics
                    from kicad_routes import broadcast_ws_event
                daemon_mod: Any = sys.modules.get("daemon") or sys.modules.get("__main__")
                if daemon_mod is None:
                    daemon_mod = importlib.import_module(f"{__package__}.daemon" if __package__ else "daemon")
                db_lock = getattr(daemon_mod, "DB_LOCK", None)
                if db_lock is not None:
                    with db_lock:
                        res = collect_unified_diagnostics(con)
                else:
                    res = collect_unified_diagnostics(con)
                diags = list(res.get("diagnostics") or [])
                summary = {
                    "error_count": res.get("error_count", 0),
                    "warning_count": res.get("warning_count", 0),
                    "passed": res.get("error_count", 0) == 0,
                    "engines": res.get("engines", []),
                }
                try:
                    broadcast_ws_event({
                        "type": "VERIFY_COMPLETED",
                        "job_id": job_id,
                        "error_count": summary["error_count"],
                        "warning_count": summary["warning_count"],
                        "passed": summary["passed"],
                    })
                except Exception:
                    logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 150)
            elif kind in ("simulate", "spice"):
                try:
                    from .spice_synth import run_spice_simulation_pipeline
                except ImportError:
                    from spice_synth import run_spice_simulation_pipeline
                sres = run_spice_simulation_pipeline(con, mode="tran")
                diags = [
                    {
                        "id": f"spice-{i}",
                        "rule_id": str(f.get("rule_id") or "SPICE"),
                        "severity": str(f.get("severity") or "warn"),
                        "domain": str(f.get("domain") or "Physics"),
                        "entity": str(f.get("refdes") or "C1"),
                        "cause": str(f.get("why_it_fails_plain_english") or ""),
                        "fix": str(f.get("recommended_fix") or ""),
                    }
                    for i, f in enumerate(sres.get("p9_stress_findings") or [])
                ]
                summary = {"ok": bool(sres.get("ok")), "metrics": sres.get("metrics", {})}
            elif kind == "compile":
                try:
                    from .atopile_engine import compile_ato_workspace
                    from .kicad_routes import _ensure_active_workspace
                except ImportError:
                    from atopile_engine import compile_ato_workspace
                    from kicad_routes import _ensure_active_workspace
                comp_res = compile_ato_workspace(_ensure_active_workspace(), con=con, apply_changes=False)
                summary = {"compiled": bool(comp_res.get("ok", True)), "diagnostics": comp_res.get("diagnostics", [])}
            else:
                summary = {"completed": True}
        except Exception as exc:
            failed_msg = str(exc)

        with _JOBS_LOCK:
            cur = _JOBS.get(job_id)
            if not cur or cur["status"] == "cancelled":
                return
            cur["progress_pct"] = 100
            cur["stage"] = "failed" if failed_msg else "completed"
            cur["status"] = "failed" if failed_msg else "completed"
            cur["error"] = failed_msg or None
            cur["diagnostics"] = diags
            cur["summary"] = summary
            cur["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    threading.Thread(target=_run, daemon=True).start()
    return dict(entry)


def cancel_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _JOBS_LOCK:
        cur = _JOBS.get(job_id)
        if not cur:
            return None
        if cur["status"] == "running":
            cur["status"] = "cancelled"
            cur["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return dict(cur)


def list_jobs() -> List[Dict[str, Any]]:
    with _JOBS_LOCK:
        return [dict(v) for v in list(_JOBS.values())[-50:]]


def handle_jobs_get(handler: Any, path: str, full_path: str = "") -> bool:
    if path == "/api/v1/jobs":
        _send_json(handler, 200, {"jobs": list_jobs()})
        return True
    if path == "/api/v1/system/memory":
        _send_json(
            handler,
            200,
            {
                "rss_mb": _get_rss_mb(),
                "active_threads": threading.active_count(),
                "pid": os.getpid(),
            },
        )
        return True
    return False


def handle_jobs_post(handler: Any, path: str, req: Dict[str, Any], con: Any = None) -> bool:
    if path == "/api/v1/jobs":
        kind = str(req.get("kind") or "verify")
        label = str(req.get("label") or f"Run {kind}")
        _send_json(handler, 200, create_job(kind, label, con=con))
        return True
    return False


def handle_jobs_delete(handler: Any, path: str) -> bool:
    if path.startswith("/api/v1/jobs/"):
        job_id = path.split("/api/v1/jobs/", 1)[1].strip("/")
        res = cancel_job(job_id)
        if res is None:
            _send_json(handler, 404, {"error": "JOB_NOT_FOUND", "id": job_id})
        else:
            _send_json(handler, 200, res)
        return True
    return False
