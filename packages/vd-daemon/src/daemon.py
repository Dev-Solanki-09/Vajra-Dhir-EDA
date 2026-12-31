"""
Vajra-Dhīr EDA — Local Loopback Daemon Service (Pure Python Orchestrator / SQLite WAL).
Composition entrypoint delegating auth, WebSocket framing, static serving, HW-IR persistence,
core routes, calculator routes, and domain routers (<350 LOC).
"""

from __future__ import annotations
import logging

import atexit
import http.server
import importlib
import json
import os
import pathlib
import signal
import socket
import socketserver
import sys
import threading
import time
import urllib.parse

try:
    from .broker import DB_LOCK, reset_actor_ctx
    from .auth_middleware import (
        check_request_security,
        get_session_token as _get_session_token,
        handle_options_preflight,
        is_allowed_origin as _is_allowed_origin,
        is_forbidden_fetch_site as _is_forbidden_fetch_site,
        is_loopback_hostname as _is_loopback_hostname,
        redeem_exchange_code as _redeem_exchange_code,
        send_cors,
        send_security_error,
    )
    from .board_store import (
        BUDGET_PATH,
        SCHEMA_PEC,
        SCHEMA_V001,
        compute_copper_refill_metrics,
        export_firmware_pins,
        export_kicad,
        get_app_version,
        init_db as _store_init_db,
        invoke_kikit_ring2_subprocess,
        load_autosave_shadow,
        load_budget,
        load_snapshot,
        maybe_checkpoint_wal,
        now_v7,
        run_deterministic_verify,
        seed_reference_board,
        solve_45deg_posture,
        write_autosave_shadow,
    )
    from .calc_routes import handle_calc_post
    from .core_routes import handle_core_get, handle_core_post
    from .static_server import (
        STEP_WORKER_CSP,
        STUDIO_CSP,
        resolve_studio_static_asset,
        serve_static_asset_if_found,
    )
    from .ws_framing import handle_ws_sync_upgrade
except ImportError:
    from broker import DB_LOCK, reset_actor_ctx
    from auth_middleware import (
        check_request_security,
        get_session_token as _get_session_token,
        handle_options_preflight,
        is_allowed_origin as _is_allowed_origin,
        is_forbidden_fetch_site as _is_forbidden_fetch_site,
        is_loopback_hostname as _is_loopback_hostname,
        redeem_exchange_code as _redeem_exchange_code,
        send_cors,
        send_security_error,
    )
    from board_store import (
        BUDGET_PATH,
        SCHEMA_PEC,
        SCHEMA_V001,
        compute_copper_refill_metrics,
        export_firmware_pins,
        export_kicad,
        get_app_version,
        init_db as _store_init_db,
        invoke_kikit_ring2_subprocess,
        load_autosave_shadow,
        load_budget,
        load_snapshot,
        maybe_checkpoint_wal,
        now_v7,
        run_deterministic_verify,
        seed_reference_board,
        solve_45deg_posture,
        write_autosave_shadow,
    )
    from calc_routes import handle_calc_post
    from core_routes import handle_core_get, handle_core_post
    from static_server import (
        STEP_WORKER_CSP,
        STUDIO_CSP,
        resolve_studio_static_asset,
        serve_static_asset_if_found,
    )
    from ws_framing import handle_ws_sync_upgrade

_MOD_CACHE: dict[str, object] = {}

__all__ = [
    "BUDGET_PATH",
    "DB_LOCK",
    "DaemonHandler",
    "SCHEMA_PEC",
    "SCHEMA_V001",
    "STEP_WORKER_CSP",
    "STUDIO_CSP",
    "_get_session_token",
    "_is_allowed_origin",
    "_is_forbidden_fetch_site",
    "_is_loopback_hostname",
    "_redeem_exchange_code",
    "check_request_security",
    "compute_copper_refill_metrics",
    "export_firmware_pins",
    "export_kicad",
    "get_app_version",
    "handle_calc_post",
    "handle_core_get",
    "handle_core_post",
    "handle_options_preflight",
    "handle_ws_sync_upgrade",
    "init_db",
    "invoke_kikit_ring2_subprocess",
    "load_autosave_shadow",
    "load_budget",
    "load_snapshot",
    "maybe_checkpoint_wal",
    "now_v7",
    "resolve_studio_static_asset",
    "run_deterministic_verify",
    "run_server",
    "seed_reference_board",
    "send_cors",
    "send_security_error",
    "serve_static_asset_if_found",
    "solve_45deg_posture",
    "write_autosave_shadow",
]


def _lazy_fn(mod_name: str, fn_name: str):
    """Guarded lazy importer keeping cold daemon startup <500ms without importing z3/sympy/duckdb eagerly."""
    mod = _MOD_CACHE.get(mod_name)
    if mod is None:
        try:
            mod = importlib.import_module(f".{mod_name}", package=__package__) if __package__ else importlib.import_module(mod_name)
        except ImportError:
            mod = importlib.import_module(mod_name)
        _MOD_CACHE[mod_name] = mod
    return getattr(mod, fn_name)


def _env_int(name: str, default: int, min_val: int, max_val: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        sys.stderr.write(f"[ERROR] Invalid integer for {name}={raw!r}\n")
        raise SystemExit(2) from None
    if val < min_val or val > max_val:
        sys.stderr.write(f"[ERROR] Out-of-range {name}={val} (expected {min_val}..{max_val})\n")
        raise SystemExit(2)
    return val


PORT = _env_int("VD_PORT", 41900, 1, 65535)
HOST = "127.0.0.1"
DB_DIR = pathlib.Path(os.environ.get("VD_DB_DIR") or ".vd-dev").resolve()
CACHE_DIR = pathlib.Path(os.environ.get("VD_CACHE_DIR") or ".vd-cache").resolve()
PID_PATH = CACHE_DIR / "vd-daemon.pid"
DB_PATH = DB_DIR / "prototype-v0.0.1.vd.db"

_SSE_LOCK = threading.Lock()
_SSE_TAB_EVENTS: dict[str, threading.Event] = {}
_SHUTDOWN_REQUESTED = threading.Event()
MAX_JSON_BODY_BYTES = _env_int("VD_MAX_JSON_BODY_BYTES", 10 * 1024 * 1024, 1024, 128 * 1024 * 1024)
MAX_UPLOAD_BODY_BYTES = _env_int("VD_MAX_UPLOAD_BODY_BYTES", 32 * 1024 * 1024, 1024, 512 * 1024 * 1024)
_UPLOAD_PATHS = frozenset({"/api/v1/fs/write", "/api/v1/kicad/import", "/api/v1/project/import"})


def init_db(db_path: pathlib.Path):
    DB_DIR.mkdir(parents=True, exist_ok=True)
    return _store_init_db(
        db_path,
        schema_v001=SCHEMA_V001,
        schema_pec=SCHEMA_PEC,
        ensure_external_id_map_fn=_lazy_fn("kicad_bridge", "ensure_external_id_map"),
    )


class DaemonHandler(http.server.BaseHTTPRequestHandler):
    con = None
    budget = None

    def setup(self) -> None:
        super().setup()
        try:
            self.connection.settimeout(30.0)
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 213)

    def _read_bounded_json_body(self, *, max_bytes: int) -> dict[str, object] | None:
        raw_cl = (self.headers.get("Content-Length") or "0").strip()
        try:
            length = int(raw_cl)
        except ValueError:
            self._send_security_error(400, "BAD_REQUEST", "Invalid Content-Length header", include_cors=True)
            return None
        if length < 0:
            self._send_security_error(400, "BAD_REQUEST", "Negative Content-Length header", include_cors=True)
            return None
        if length > max_bytes:
            self._send_security_error(
                413,
                "PAYLOAD_TOO_LARGE",
                f"Content-Length {length} exceeds limit of {max_bytes} bytes",
                include_cors=True,
            )
            return None
        body = self.rfile.read(length) if length > 0 else b""
        if not body:
            return {}
        try:
            parsed = json.loads(body.decode("utf-8"))
        except Exception:
            self._send_security_error(400, "INVALID_JSON", "Malformed JSON request body", include_cors=True)
            return None
        if not isinstance(parsed, dict):
            self._send_security_error(400, "INVALID_JSON", "JSON request body must be an object", include_cors=True)
            return None
        return parsed

    def _send_cors(self) -> None:
        send_cors(self, PORT)

    def end_headers(self) -> None:
        if not getattr(self, "_vd_req_id", None):
            import uuid as _uuid
            self._vd_req_id = _uuid.uuid4().hex[:12]
        self.send_header("X-Request-Id", self._vd_req_id)
        super().end_headers()

    def _send_security_error(self, status: int, error: str, detail: str, *, include_cors: bool = False) -> None:
        send_security_error(self, status, error, detail, include_cors=include_cors)

    def _check_request_security(self, path: str, parsed_url: urllib.parse.ParseResult, *, allow_public_health: bool = True) -> tuple[bool, str]:
        return check_request_security(self, path, parsed_url, allow_public_health=allow_public_health)

    def do_OPTIONS(self) -> None:
        handle_options_preflight(self)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        ok, _ = self._check_request_security(parsed.path, parsed)
        if not ok:
            return
        with DB_LOCK:
            if _lazy_fn("job_runner", "handle_jobs_delete")(self, parsed.path):
                return
        self.send_response(404)
        self._send_cors()
        self.end_headers()

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        ok, _ = self._check_request_security(parsed.path, parsed)
        if not ok:
            return
        req = self._read_bounded_json_body(max_bytes=MAX_JSON_BODY_BYTES)
        if req is None:
            return
        with DB_LOCK:
            if _lazy_fn("settings_store", "handle_settings_put")(self, parsed.path, req, self.con):
                return
        self.send_response(404)
        self._send_cors()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        ok, set_cookie_hdr = self._check_request_security(path, parsed)
        if not ok:
            return
        self._pending_session_cookie = set_cookie_hdr
        if set_cookie_hdr and path in ("/", "/index.html"):
            qs_keep = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query) if k not in ("token", "code")]
            loc = path + (("?" + urllib.parse.urlencode(qs_keep)) if qs_keep else "")
            self.send_response(302)
            self.send_header("Location", loc or "/")
            self.send_header("Set-Cookie", set_cookie_hdr)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        if path in ("/api/v1/events/stream", "/api/events/stream", "/api/v1/ws", "/api/ws", "/ws/sync"):
            try:
                self.connection.settimeout(None)
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 313)

        ro_con = None
        # /api/v1/kicad/events polls external edits and writes sync updates to HW-IR on file change
        if path not in ("/api/v1/kicad/events", "/api/kicad/events"):
            try:
                if DB_PATH.is_file():
                    from board_store import get_ro_connection as _get_ro_con
                    ro_con = _get_ro_con(DB_PATH)
            except Exception:
                ro_con = None
            if ro_con is not None:
                self.con = ro_con

        if path in ("/api/v1/events/stream", "/api/events/stream"):
            if handle_core_get(
                self, path, parsed, host=HOST, default_port=PORT, db_dir=DB_DIR,
                mod_cache=_MOD_CACHE, sse_lock=_SSE_LOCK, sse_tab_events=_SSE_TAB_EVENTS,
                shutdown_event=_SHUTDOWN_REQUESTED,
            ):
                return
        else:
            if handle_core_get(
                self, path, parsed, host=HOST, default_port=PORT, db_dir=DB_DIR,
                mod_cache=_MOD_CACHE, sse_lock=_SSE_LOCK, sse_tab_events=_SSE_TAB_EVENTS,
                shutdown_event=_SHUTDOWN_REQUESTED,
            ):
                return

        if path in ("/ws/session", "/api/v1/ws/session"):
            _lazy_fn("propagator", "handle_ws_session")(
                self, parsed, shutdown_event=_SHUTDOWN_REQUESTED, host=HOST, default_port=PORT,
            )
            return
        if path in ("/api/v1/ws", "/api/ws", "/ws/sync"):
            handle_ws_sync_upgrade(
                self, parsed,
                register_ws_client=_lazy_fn("kicad_routes", "register_ws_client"),
                unregister_ws_client=_lazy_fn("kicad_routes", "unregister_ws_client"),
                shutdown_event=_SHUTDOWN_REQUESTED, host=HOST, default_port=PORT,
            )
            return
        if path in ("/ws/pty", "/api/v1/ws/pty"):
            _lazy_fn("fs_pty_routes", "handle_ws_pty")(self, self.path)
            return
        if path in ("/ws/ui-control", "/api/v1/ws/ui-control"):
            _lazy_fn("mcp_live_server", "handle_ws_ui_control")(self)
            return

        if serve_static_asset_if_found(self, path, getattr(self, "_pending_session_cookie", "")):
            return

        if path in ("/api/v1/jobs", "/api/v1/system/memory") or path.startswith("/api/v1/jobs/"):
            if _lazy_fn("job_runner", "handle_jobs_get")(self, path, full_path=self.path):
                return

        for prefixes, mod_name, fn_name, pass_con in (
            (("/api/doctor", "/api/v1/doctor", "/api/bootstrap/", "/api/v1/bootstrap/"), "bootstrap_routes", "handle_bootstrap_get", False),
            (("/api/v1/kicad/", "/api/kicad/", "/api/v1/3d/", "/api/3d/"), "kicad_routes", "handle_kicad_get", True),
            (("/api/v1/fs/", "/api/fs/", "/api/v1/pty/", "/api/pty/"), "fs_pty_routes", "handle_fs_pty_get", True),
            (("/api/v1/ato/", "/api/ato/"), "atopile_engine", "handle_ato_get", True),
            (("/api/v1/parts/", "/api/parts/", "/api/v1/blocks/", "/api/blocks/", "/api/v1/libraries/", "/api/v1/sbc-modules"), "kg_routes", "handle_kg_get", False),
            (("/api/v1/ee/", "/api/ee/", "/api/v1/diagnostics"), "ee_audit_routes", "handle_ee_get", True),
            (("/api/v1/sim/", "/api/sim/"), "spice_routes", "handle_spice_get", True),
            (("/api/v1/cosim/", "/api/cosim/"), "cosim_routes", "handle_cosim_get", True),
            (("/api/v1/route/", "/api/route/"), "router_routes", "handle_router_get", True),
            (("/api/v1/pi/", "/api/pi/"), "pi_routes", "handle_pi_get", True),
            (("/api/v1/mcad/", "/api/mcad/", "/api/v1/thermal/"), "mcad_thermal_routes", "handle_mcad_get", True),
            (("/api/v1/fab/", "/api/fab/"), "fab_routes", "handle_fab_get", True),
            (("/api/v1/report/", "/api/report/"), "report_routes", "handle_report_get", True),
            (("/api/v1/agent/", "/api/agent/"), "agent_routes", "handle_agent_get", True),
            (("/api/v1/tx/", "/api/tx/"), "propagator", "handle_tx_get", True),
            (("/api/v1/polish/", "/api/polish/"), "polish_routes", "handle_polish_get", True),
            (("/api/v1/narad/",), "narad_routes", "handle_narad_get", True),
            (("/api/v1/board-packs/",), "board_pack_routes", "handle_board_pack_get", True),
            (("/api/v1/settings", "/api/settings", "/api/v1/project/", "/api/v1/projects/", "/api/v1/system/diagnostics-bundle"), "settings_store", "handle_settings_get", True),
        ):
            if path in prefixes or path.startswith(prefixes):
                fn = _lazy_fn(mod_name, fn_name)
                if (fn(self, path, full_path=self.path, con=self.con) if pass_con else fn(self, path, full_path=self.path)):
                    return
        if path.startswith(("/api/v1/plugins", "/api/plugins")):
            if _lazy_fn("plugin_host", "handle_plugin_get")(self, path):
                return

        self.send_response(404)
        self._send_cors()
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/v1/auth/exchange":
            ok_net, _ = self._check_request_security(path, parsed, allow_public_health=True)
            if not ok_net:
                return
            client_ip = str(self.client_address[0]) if getattr(self, "client_address", None) else "127.0.0.1"
            if not _lazy_fn("auth_middleware", "check_auth_rate_limit")(client_ip, "auth_exchange"):
                self._send_security_error(429, "RATE_LIMITED", "Too many authentication exchange attempts", include_cors=True)
                return
            req = self._read_bounded_json_body(max_bytes=MAX_JSON_BODY_BYTES)
            if req is None:
                return
            expected = _get_session_token()
            if not expected or not _redeem_exchange_code(str(req.get("code") or "")):
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self._send_cors()
                self.end_headers()
                self.wfile.write(json.dumps({"error": "INVALID_OR_USED_CODE"}).encode("utf-8"))
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            if expected:
                self.send_header("Set-Cookie", f"vd_session={expected}; HttpOnly; SameSite=Strict; Path=/")
            self._send_cors()
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True}).encode("utf-8"))
            return

        ok, _ = self._check_request_security(path, parsed, allow_public_health=False)
        if not ok:
            return
        max_bytes = MAX_UPLOAD_BODY_BYTES if path in _UPLOAD_PATHS else MAX_JSON_BODY_BYTES
        req = self._read_bounded_json_body(max_bytes=max_bytes)
        if req is None:
            return
        with DB_LOCK:
            try:
                if handle_core_post(self, path, req, db_lock=DB_LOCK, db_dir=DB_DIR, lazy_fn=_lazy_fn, shutdown_event=_SHUTDOWN_REQUESTED):
                    return
                if handle_calc_post(self, path, req, mod_cache=_MOD_CACHE):
                    return

                for prefixes, mod_name, fn_name, args in (
                    (("/api/v1/agent/", "/api/agent/"), "agent_routes", "handle_agent_post", (self, path, req, DB_DIR, write_autosave_shadow, maybe_checkpoint_wal)),
                    (("/api/v1/tx/", "/api/tx/"), "propagator", "handle_tx_post", (self, path, req, self.con)),
                    (("/api/bootstrap/", "/api/v1/bootstrap/"), "bootstrap_routes", "handle_bootstrap_post", (self, path, req)),
                    (("/api/v1/jobs",), "job_runner", "handle_jobs_post", (self, path, req, self.con)),
                    (("/api/v1/kicad/", "/api/kicad/", "/api/v1/import/", "/api/import/"), "kicad_routes", "handle_kicad_post", (self, path, req, self.con)),
                    (("/api/v1/fs/", "/api/fs/", "/api/v1/pty/", "/api/pty/"), "fs_pty_routes", "handle_fs_pty_post", (self, path, req, self.con)),
                    (("/api/v1/ato/", "/api/ato/"), "atopile_engine", "handle_ato_post", (self, path, req, self.con)),
                    (("/api/v1/blocks/", "/api/blocks/", "/api/v1/parts/", "/api/parts/"), "kg_routes", "handle_kg_post", (self, path, req, self.con)),
                    (("/api/v1/ee/", "/api/ee/", "/api/diagnostics/"), "ee_audit_routes", "handle_ee_post", (self, path, req, self.con)),
                    (("/api/v1/sim/cosim-step", "/api/sim/cosim-step", "/api/v1/sim/field-solve", "/api/sim/field-solve"), "x3_routes", "handle_x3_post", (self, path, req)),
                    (("/api/v1/sim/", "/api/sim/"), "spice_routes", "handle_spice_post", (self, path, req, self.con)),
                    (("/api/v1/cosim/", "/api/cosim/"), "cosim_routes", "handle_cosim_post", (self, path, req, self.con)),
                    (("/api/v1/route/", "/api/route/"), "router_routes", "handle_router_post", (self, path, req, self.con)),
                    (("/api/v1/pi/", "/api/pi/"), "pi_routes", "handle_pi_post", (self, path, req, self.con)),
                    (("/api/v1/mcad/clearance-drc", "/api/mcad/clearance-drc", "/api/v1/silicon/", "/api/silicon/"), "x4_routes", "handle_x4_post", (self, path, req)),
                    (("/api/v1/mcad/", "/api/mcad/", "/api/v1/thermal/", "/api/thermal/"), "mcad_thermal_routes", "handle_mcad_post", (self, path, req, self.con)),
                    (("/api/v1/fab/", "/api/fab/"), "fab_routes", "handle_fab_post", (self, path, req, self.con)),
                    (("/api/v1/report/", "/api/report/"), "report_routes", "handle_report_post", (self, path, req, self.con)),
                    (("/api/v1/polish/", "/api/polish/"), "polish_routes", "handle_polish_post", (self, path, req, self.con)),
                    (("/api/v1/narad/",), "narad_routes", "handle_narad_post", (self, path, req, self.con)),
                    (("/api/v1/board-packs/",), "board_pack_routes", "handle_board_pack_post", (self, path, req, self.con)),
                    (("/api/v1/settings/", "/api/settings/", "/api/v1/project/", "/api/v1/projects/"), "settings_store", "handle_settings_post", (self, path, req, self.con)),
                    (("/mcp", "/api/v1/mcp"), "mcp_protocol_2026", "handle_mcp_http_post", (self, path, req, self.con)),
                    (("/approve/", "/api/v1/approve/"), "mcp_protocol_2026", "handle_approve_http_post", (self, path, req, self.con)),
                    (("/api/v1/acp", "/api/acp"), "acp_broker", "handle_acp_http_post", (self, path, req, self.con)),
                    (("/api/v1/plugins/", "/api/plugins/"), "plugin_host", "handle_plugin_post", (self, path, req)),
                    (("/api/v1/constraints/", "/api/constraints/", "/api/v1/bom/", "/api/bom/", "/api/v1/dfm/", "/api/dfm/"), "x1_routes", "handle_x1_post", (self, path, req)),
                ):
                    if path in prefixes or path.startswith(prefixes):
                        if _lazy_fn(mod_name, fn_name)(*args):
                            return
            finally:
                reset_actor_ctx(self.con)

        self.send_response(404)
        self._send_cors()
        self.end_headers()

    def log_message(self, format, *args) -> None:
        try:
            raw_path = str(getattr(self, "path", "") or "")
            clean_path = raw_path.split("?", 1)[0]
            status_code = str(args[1]) if len(args) > 1 else ""
            req_id = getattr(self, "_vd_req_id", "") or ""
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "method": str(getattr(self, "command", "") or ""),
                "path": clean_path,
                "status": status_code,
                "request_id": req_id,
            }
            if status_code in ("401", "403"):
                entry["security_event"] = "AUTH_OR_POLICY_DENIED"
                sys.stderr.write(json.dumps(entry) + "\n")
                sys.stderr.flush()
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 505)


def _ensure_utf8_console() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 515)


def _write_pid_lockfile(port: int) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        PID_PATH.write_text(json.dumps({"pid": os.getpid(), "port": port, "host": HOST, "started_at": time.time()}), encoding="utf-8")
        pf_env = os.environ.get("VD_PORT_FILE", "").strip()
        if pf_env:
            pf = pathlib.Path(pf_env)
            pf.parent.mkdir(parents=True, exist_ok=True)
            pf.write_text(str(port), encoding="utf-8")
    except Exception:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 528)


def _cleanup_runtime_files() -> None:
    try:
        if PID_PATH.exists():
            try:
                owner_pid = int(json.loads(PID_PATH.read_text(encoding="utf-8")).get("pid", -1))
                if owner_pid in (-1, os.getpid()):
                    PID_PATH.unlink(missing_ok=True)
            except Exception:
                PID_PATH.unlink(missing_ok=True)
    except Exception:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 541)


def _shutdown_loaded_supervisors() -> None:
    for mod in list(_MOD_CACHE.values()):
        for attr in ("_SUPERVISOR", "_MCAD_SUPERVISOR", "_PI_SUPERVISOR", "_ROUTER_SUPERVISOR"):
            sup = getattr(mod, attr, None)
            if sup is not None and hasattr(sup, "close"):
                try:
                    sup.close()
                except Exception:
                    logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 552)
    try:
        if "bootstrap_routes" in _MOD_CACHE:
            cancel_fn = getattr(_MOD_CACHE["bootstrap_routes"], "cancel_active_sync", None)
            if callable(cancel_fn):
                cancel_fn()
    except Exception:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 559)


def _pick_free_port(preferred_port: int, strict_port: bool) -> int:
    candidates = [preferred_port] if strict_port else [preferred_port] + [p for p in range(41900, 41951) if p != preferred_port]
    last_err: Exception | None = None
    for cand in candidates:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((HOST, cand))
            return cand
        except OSError as exc:
            last_err = exc
        finally:
            try:
                s.close()
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 576)
    if strict_port and last_err is not None:
        raise last_err
    return preferred_port


def _start_parent_watchdog(stop_watch: threading.Event, httpd_ref: list[socketserver.ThreadingTCPServer]) -> None:
    raw_ppid = os.environ.get("VD_PARENT_PID", "").strip()
    if not raw_ppid.isdigit():
        return
    ppid = int(raw_ppid)

    def _trigger_shutdown() -> None:
        _SHUTDOWN_REQUESTED.set()
        stop_watch.set()
        _shutdown_loaded_supervisors()
        _cleanup_runtime_files()
        if httpd_ref:
            try:
                httpd_ref[0].shutdown()
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 597)

    def _watch() -> None:
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
                k32.WaitForSingleObject.argtypes, k32.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD
                k32.CloseHandle.argtypes, k32.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
                h = k32.OpenProcess(0x00100000, False, ppid)
                if h:
                    try:
                        k32.WaitForSingleObject(h, 0xFFFFFFFF)
                    finally:
                        k32.CloseHandle(h)
                _trigger_shutdown()
                return
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 617)
        while not stop_watch.wait(0.5) and not _SHUTDOWN_REQUESTED.is_set():
            try:
                os.kill(ppid, 0)
            except OSError:
                _trigger_shutdown()
                return

    threading.Thread(target=_watch, daemon=True).start()


def run_server(port: int = PORT, strict_port: bool = False) -> None:
    con = init_db(DB_PATH)
    seed_reference_board(con)
    DaemonHandler.con = con
    DaemonHandler.budget = load_budget()
    stop_watch = threading.Event()

    def _watch_external_files() -> None:
        last_stats: dict[str, tuple[int, int]] = {}
        while not stop_watch.wait(1.5) and not _SHUTDOWN_REQUESTED.is_set():
            try:
                kr = _lazy_fn("kicad_routes", "poll_external_changes")
                import kicad_routes as _kr_mod
                active_state = getattr(_kr_mod, "_ACTIVE_STATE", {})
                changed = False
                for key in ("pcb_path", "sch_path"):
                    p_str = active_state.get(key)
                    if not p_str:
                        changed = True
                        break
                    p_obj = pathlib.Path(p_str)
                    if p_obj.is_file():
                        st = p_obj.stat()
                        sig = (st.st_mtime_ns, st.st_size)
                        if last_stats.get(p_str) != sig:
                            last_stats[p_str] = sig
                            changed = True
                if not changed:
                    continue
                with DB_LOCK:
                    kr(con)
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 660)

    threading.Thread(target=_watch_external_files, daemon=True).start()

    class _ThreadingDaemonServer(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True
        request_queue_size = 64

    bind_port = _pick_free_port(port, strict_port=strict_port)
    httpd_ref: list[socketserver.ThreadingTCPServer] = []

    def _on_signal(_signum, _frame) -> None:
        _SHUTDOWN_REQUESTED.set()
        stop_watch.set()
        if httpd_ref:
            threading.Thread(target=httpd_ref[0].shutdown, daemon=True).start()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _on_signal)
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 684)

    atexit.register(_cleanup_runtime_files)
    atexit.register(_shutdown_loaded_supervisors)

    with _ThreadingDaemonServer((HOST, bind_port), DaemonHandler) as httpd:
        httpd_ref.append(httpd)
        _start_parent_watchdog(stop_watch, httpd_ref)
        actual_port = httpd.server_address[1]
        _write_pid_lockfile(actual_port)
        print(f"Vajra-Dhīr EDA v{get_app_version()} daemon listening strictly on http://{HOST}:{actual_port}")
        print(f"SQLite WAL HW-IR database: {DB_PATH.resolve()}")
        sys.stdout.flush()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down daemon cleanly...")
        finally:
            _SHUTDOWN_REQUESTED.set()
            stop_watch.set()
            _shutdown_loaded_supervisors()
            _cleanup_runtime_files()
            try:
                maybe_checkpoint_wal(con, 0, idle=True)
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 709)


if __name__ == "__main__":
    _ensure_utf8_console()
    strict_env = os.environ.get("VD_STRICT_PORT", "").strip() in ("1", "true", "yes")
    strict_flag = strict_env or ("--strict-port" in sys.argv[1:])
    cli_port = PORT
    args_iter = iter(sys.argv[1:])
    for tok in args_iter:
        if tok == "--port":
            cli_port = int(next(args_iter, PORT))
        elif tok.startswith("--port="):
            cli_port = int(tok.split("=", 1)[1])
        elif tok == "--strict-port":
            strict_flag = True
        elif tok.isdigit():
            cli_port = int(tok)
    run_server(cli_port, strict_port=strict_flag)
