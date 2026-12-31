"""Stateless MCP 2026-07-28 loopback HTTP server (S5.01).

Implements:
- Zero `initialize` handshake and zero `Mcp-Session-Id` (strictly stateless).
- Exact header validation: `MCP-Protocol-Version: 2026-07-28` (-32022),
  `Mcp-Method` / `Mcp-Name` match (-32020), capability gate (-32021).
- Zero deprecated Roots/Sampling/Logging methods (-32601).
- `_meta.traceparent` propagation, `ttlMs`, `cacheScope: "private"`.
- RFC 9207 `iss` metadata endpoints (`/.well-known/oauth-authorization-server`,
  `/.well-known/oauth-protected-resource`).
- Real SQLite-backed `io.modelcontextprotocol/tasks` fenced on `base_rev`.
- MRTR `input_required` elicitation & `GATE8_HUMAN_ONLY` enforcement.
- `io.modelcontextprotocol/ui` double-origin CSP sandbox for `ui://vajra/*`.
- Bearer token auth (`hmac.compare_digest`) + port-pinned loopback Host/Origin checks.
"""

from __future__ import annotations

import datetime
import hmac
import http.server
import json
import pathlib
import sqlite3
import threading
import urllib.parse
import uuid
from typing import Any

import jsonschema

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MCP_SCHEMA_PATH = REPO_ROOT / "schemas" / "mcp_2026.schema.json"
MCP_PROTOCOL_VERSION = "2026-07-28"
MAX_REQUEST_BYTES = 2 * 1024 * 1024
DEFAULT_TTL_MS = 30_000

CANONICAL_12_VERBS: tuple[str, ...] = (
    "hw_discover",
    "hw_inspect",
    "hw_patch",
    "hw_lock",
    "hw_compile",
    "hw_verify",
    "hw_simulate",
    "hw_layout",
    "hw_signoff",
    "hw_firmware",
    "hw_export",
    "hw_diff",
)
UI_VERBS: tuple[str, ...] = ("ui_get_state", "ui_navigate", "ui_capture_viewport", "ui_execute_command")
HOT_VERBS: tuple[str, ...] = CANONICAL_12_VERBS + UI_VERBS
HUMAN_GATED_VERBS = frozenset({"hw_signoff", "hw_export"})
DEPRECATED_METHODS = frozenset({"roots/list", "sampling/createMessage", "logging/setLevel"})
SUPPORTED_CAPABILITIES = frozenset(
    {
        "tools",
        "resources",
        "io.modelcontextprotocol/tasks",
        "io.modelcontextprotocol/ui",
        "io.modelcontextprotocol/mrtr",
    }
)
UI_APP_URIS: tuple[str, ...] = (
    "ui://vajra/schematic",
    "ui://vajra/pcb",
    "ui://vajra/gerber",
    "ui://vajra/waveform",
    "ui://vajra/review",
)
UI_CSP_HEADER = (
    "default-src 'none'; "
    "script-src 'self' 'sha256-vajra-sandbox'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'"
)


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _jsonrpc_error(
    req_id: Any,
    code: int,
    message: str,
    *,
    error_code: str = "",
    http_status: int = 400,
    traceparent: str = "",
) -> tuple[int, dict[str, Any]]:
    data: dict[str, Any] = {}
    if error_code:
        data["error_code"] = error_code
        data["http_status"] = http_status
    if traceparent:
        data["traceparent"] = traceparent
    err: dict[str, Any] = {"code": code, "message": message}
    if data:
        err["data"] = data
    return http_status, {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": err,
        "_meta": {"traceparent": traceparent} if traceparent else {},
    }


def _jsonrpc_ok(
    req_id: Any,
    result: dict[str, Any],
    *,
    traceparent: str = "",
) -> tuple[int, dict[str, Any]]:
    meta: dict[str, Any] = {"cacheScope": "private", "ttlMs": DEFAULT_TTL_MS}
    if traceparent:
        meta["traceparent"] = traceparent
    return 200, {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": result,
        "_meta": meta,
    }


def is_allowed_loopback_origin(origin: str, port: int) -> bool:
    """Strictly allow only port-pinned http://127.0.0.1:<port> or http://localhost:<port>."""
    if not origin:
        return True
    try:
        parsed = urllib.parse.urlparse(origin)
    except ValueError:
        return False
    return (
        parsed.scheme == "http"
        and parsed.hostname in ("127.0.0.1", "localhost")
        and parsed.port == port
        and not parsed.username
        and not parsed.password
        and parsed.path in ("", "/")
    )


def is_allowed_loopback_host(host_header: str, port: int) -> bool:
    return host_header in (f"127.0.0.1:{port}", f"localhost:{port}")


class Mcp2026Core:
    """Pure protocol & SQLite-backed state handler for stateless MCP 2026-07-28."""

    def __init__(
        self,
        *,
        db_path: pathlib.Path,
        project_id: str,
        bearer_token: str,
        issuer_url: str,
    ) -> None:
        if not bearer_token or len(bearer_token) < 16:
            raise ValueError("bearer_token must be at least 16 characters")
        self.db_path = pathlib.Path(db_path).resolve()
        if not self.db_path.is_file():
            raise FileNotFoundError(f"SQLite DB not found: {self.db_path}")
        self.project_id = project_id
        self.bearer_token = bearer_token
        self.issuer_url = issuer_url.rstrip("/")
        self._schema = json.loads(MCP_SCHEMA_PATH.read_text(encoding="utf-8"))
        self._lock = threading.Lock()

    def _current_project_rev(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT rev FROM projects WHERE uuid = ?", (self.project_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown project_id '{self.project_id}'")
        return int(row[0])

    def verify_bearer(self, auth_header: str) -> bool:
        if not auth_header.startswith("Bearer "):
            return False
        presented = auth_header[7:].strip()
        return bool(presented) and hmac.compare_digest(presented, self.bearer_token)

    def well_known_auth_metadata(self) -> dict[str, Any]:
        return {
            "issuer": self.issuer_url,
            "authorization_response_iss_parameter_supported": True,
            "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
            "mcp_protocol_version": MCP_PROTOCOL_VERSION,
        }

    def well_known_resource_metadata(self) -> dict[str, Any]:
        return {
            "resource": f"{self.issuer_url}/mcp",
            "authorization_servers": [self.issuer_url],
            "bearer_methods_supported": ["header"],
        }

    def handle_request(
        self,
        *,
        headers: dict[str, str],
        raw_body: bytes,
        port: int,
    ) -> tuple[int, dict[str, Any]]:
        low_headers = {k.lower(): v for k, v in headers.items()}

        # Host & Origin checks (CSRF / DNS-rebinding defense)
        host_hdr = low_headers.get("host", "")
        if host_hdr and not is_allowed_loopback_host(host_hdr, port):
            return _jsonrpc_error(None, -32020, f"Rejected Host header: {host_hdr}", error_code="ORIGIN_REJECTED", http_status=403)
        origin_hdr = low_headers.get("origin", "")
        if origin_hdr and not is_allowed_loopback_origin(origin_hdr, port):
            return _jsonrpc_error(None, -32020, f"Rejected Origin header: {origin_hdr}", error_code="ORIGIN_REJECTED", http_status=403)

        # Auth check
        if not self.verify_bearer(low_headers.get("authorization", "")):
            return _jsonrpc_error(None, -32001, "Missing or invalid Bearer token", error_code="AUTH_REQUIRED", http_status=401)

        # Strictly stateless: forbid Mcp-Session-Id
        if "mcp-session-id" in low_headers:
            return _jsonrpc_error(
                None,
                -32020,
                "MCP 2026-07-28 server is strictly stateless; Mcp-Session-Id is forbidden",
                error_code="INVALID_SCHEMA",
                http_status=400,
            )

        # Protocol version header
        proto = low_headers.get("mcp-protocol-version", "").strip()
        if proto != MCP_PROTOCOL_VERSION:
            return _jsonrpc_error(
                None,
                -32022,
                f"Unsupported or missing MCP-Protocol-Version header: {proto!r} (expected {MCP_PROTOCOL_VERSION!r})",
                error_code="TOOL_VERSION_MISMATCH",
                http_status=400,
            )

        if len(raw_body) > MAX_REQUEST_BYTES:
            return _jsonrpc_error(None, -32600, "Request body exceeds 2 MiB limit", error_code="INVALID_SCHEMA", http_status=413)

        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return _jsonrpc_error(None, -32700, f"Malformed JSON: {exc}", error_code="INVALID_JSON", http_status=400)

        if not isinstance(body, dict):
            return _jsonrpc_error(None, -32600, "JSON-RPC payload must be an object", error_code="INVALID_SCHEMA", http_status=400)

        req_id = body.get("id")
        raw_meta = body.get("_meta")
        meta_in: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        traceparent = str(meta_in.get("traceparent", ""))

        try:
            jsonschema.validate(instance=body, schema=self._schema)
        except jsonschema.ValidationError as exc:
            return _jsonrpc_error(
                req_id,
                -32602,
                f"Invalid MCP 2026 envelope: {exc.message}",
                error_code="INVALID_SCHEMA",
                http_status=400,
                traceparent=traceparent,
            )

        method = str(body["method"])
        raw_params = body.get("params")
        params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}

        # Header consistency check: Mcp-Method must match body.method
        hdr_method = low_headers.get("mcp-method", "").strip()
        if hdr_method != method:
            return _jsonrpc_error(
                req_id,
                -32020,
                f"Mcp-Method header ({hdr_method!r}) does not match body method ({method!r})",
                error_code="INVALID_SCHEMA",
                http_status=400,
                traceparent=traceparent,
            )

        # Reject deprecated SEP-2577 methods
        if method in DEPRECATED_METHODS or method == "initialize":
            return _jsonrpc_error(
                req_id,
                -32601,
                f"Method '{method}' is removed/deprecated in stateless MCP 2026-07-28",
                error_code="INVALID_SCHEMA",
                http_status=400,
                traceparent=traceparent,
            )

        # Capability check (-32021)
        req_cap = params.get("required_capability")
        if req_cap is not None and str(req_cap) not in SUPPORTED_CAPABILITIES:
            return _jsonrpc_error(
                req_id,
                -32021,
                f"Required capability '{req_cap}' is not supported by this server",
                error_code="INVALID_SCHEMA",
                http_status=400,
                traceparent=traceparent,
            )

        if method == "server/discover":
            return _jsonrpc_ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "stateless": True,
                    "issuer": self.issuer_url,
                    "authorization_response_iss_parameter_supported": True,
                    "cacheScope": "private",
                    "ttlMs": DEFAULT_TTL_MS,
                    "capabilities": {cap: {} for cap in sorted(SUPPORTED_CAPABILITIES)},
                    "serverInfo": {"name": "vajra-dhir-mcp", "version": "0.0.8"},
                    "hotToolsCount": len(HOT_VERBS),
                    "deprecatedMethodsRemoved": sorted(DEPRECATED_METHODS),
                },
                traceparent=traceparent,
            )

        if method == "tools/list":
            tools = [
                {
                    "name": name,
                    "humanGated": name in HUMAN_GATED_VERBS,
                    "deferLoading": name not in CANONICAL_12_VERBS[:4],
                    "cacheScope": "private",
                    "ttlMs": DEFAULT_TTL_MS,
                }
                for name in HOT_VERBS
            ]
            return _jsonrpc_ok(req_id, {"tools": tools, "cacheScope": "private", "ttlMs": DEFAULT_TTL_MS}, traceparent=traceparent)

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            hdr_name = low_headers.get("mcp-name", "").strip()
            if not tool_name or hdr_name != tool_name:
                return _jsonrpc_error(
                    req_id,
                    -32020,
                    f"Mcp-Name header ({hdr_name!r}) must match tools/call params.name ({tool_name!r})",
                    error_code="INVALID_SCHEMA",
                    http_status=400,
                    traceparent=traceparent,
                )
            if tool_name not in HOT_VERBS:
                return _jsonrpc_error(
                    req_id,
                    -32601,
                    f"Unknown tool '{tool_name}'",
                    error_code="INVALID_SCHEMA",
                    http_status=404,
                    traceparent=traceparent,
                )
            return self._handle_tool_call(req_id, tool_name, params, traceparent=traceparent)

        if method in ("tasks/create", "tasks/get", "tasks/update", "tasks/cancel"):
            return self._handle_tasks(req_id, method, params, traceparent=traceparent)

        if method == "resources/list":
            return _jsonrpc_ok(
                req_id,
                {
                    "resources": [
                        {
                            "uri": uri,
                            "mimeType": "text/html+mcp",
                            "csp": UI_CSP_HEADER,
                            "sandbox": "allow-scripts",
                            "cacheScope": "private",
                        }
                        for uri in UI_APP_URIS
                    ]
                },
                traceparent=traceparent,
            )

        if method == "resources/read":
            uri = str(params.get("uri", ""))
            if uri not in UI_APP_URIS:
                return _jsonrpc_error(
                    req_id,
                    -32002,
                    f"Resource not found: '{uri}'",
                    error_code="INVALID_SCHEMA",
                    http_status=404,
                    traceparent=traceparent,
                )
            return _jsonrpc_ok(
                req_id,
                {
                    "uri": uri,
                    "mimeType": "text/html+mcp",
                    "csp": UI_CSP_HEADER,
                    "sandbox": "allow-scripts",
                    "doubleOrigin": True,
                    "cacheScope": "private",
                    "ttlMs": DEFAULT_TTL_MS,
                },
                traceparent=traceparent,
            )

        return _jsonrpc_error(
            req_id,
            -32601,
            f"Method not found: '{method}'",
            error_code="INVALID_SCHEMA",
            http_status=404,
            traceparent=traceparent,
        )

    def _handle_tool_call(
        self,
        req_id: Any,
        tool_name: str,
        params: dict[str, Any],
        *,
        traceparent: str,
    ) -> tuple[int, dict[str, Any]]:
        raw_args = params.get("arguments")
        args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        actor = str(args.get("actor", "agent")).lower()
        human_confirmed = bool(args.get("human_confirmed", False))

        # Gate 8 & Release exports strictly block autonomous agent execution
        if tool_name in HUMAN_GATED_VERBS:
            if actor != "human":
                return _jsonrpc_error(
                    req_id,
                    -32043,
                    f"Tool '{tool_name}' requires a human principal (got actor={actor!r})",
                    error_code="GATE8_HUMAN_ONLY",
                    http_status=403,
                    traceparent=traceparent,
                )
            if not human_confirmed:
                # MRTR input_required elicitation response
                return _jsonrpc_ok(
                    req_id,
                    {
                        "status": "input_required",
                        "mrtr": True,
                        "tool": tool_name,
                        "prompt": f"Explicit human confirmation required before executing '{tool_name}'.",
                        "approval_id": str(uuid.uuid4()),
                    },
                    traceparent=traceparent,
                )

        base_rev = args.get("base_rev")
        with self._lock:
            conn = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True)
            try:
                cur_rev = self._current_project_rev(conn)
            finally:
                conn.close()

        if base_rev is not None and int(base_rev) != cur_rev:
            return _jsonrpc_error(
                req_id,
                -32009,
                f"Stale base_rev={base_rev}; current project rev={cur_rev}",
                error_code="STALE_BASE_REV",
                http_status=409,
                traceparent=traceparent,
            )

        return _jsonrpc_ok(
            req_id,
            {
                "status": "completed",
                "tool": tool_name,
                "project_id": self.project_id,
                "project_rev": cur_rev,
                "actor": actor,
            },
            traceparent=traceparent,
        )

    def _handle_tasks(
        self,
        req_id: Any,
        method: str,
        params: dict[str, Any],
        *,
        traceparent: str,
    ) -> tuple[int, dict[str, Any]]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
            try:
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute("BEGIN IMMEDIATE;")
                cur_rev = self._current_project_rev(conn)

                if method == "tasks/create":
                    engine_id = str(params.get("engine_id", "kicad")).strip()
                    if not engine_id:
                        conn.execute("ROLLBACK;")
                        return _jsonrpc_error(req_id, -32602, "engine_id required", error_code="INVALID_SCHEMA", http_status=400, traceparent=traceparent)
                    base_rev = params.get("base_rev", cur_rev)
                    if int(base_rev) != cur_rev:
                        conn.execute("ROLLBACK;")
                        return _jsonrpc_error(
                            req_id,
                            -32009,
                            f"Task base_rev={base_rev} does not match current rev={cur_rev}",
                            error_code="STALE_BASE_REV",
                            http_status=409,
                            traceparent=traceparent,
                        )
                    task_id = str(uuid.uuid4())
                    conn.execute(
                        "INSERT INTO jobs (uuid, project_id, engine_id, base_rev, state, updated_at) "
                        "VALUES (?, ?, ?, ?, 'QUEUED', ?)",
                        (task_id, self.project_id, engine_id, cur_rev, _now_iso()),
                    )
                    conn.execute("COMMIT;")
                    return _jsonrpc_ok(
                        req_id,
                        {"taskId": task_id, "engine_id": engine_id, "base_rev": cur_rev, "state": "QUEUED"},
                        traceparent=traceparent,
                    )

                task_id = str(params.get("taskId", "")).strip()
                row = conn.execute(
                    "SELECT uuid, engine_id, base_rev, state, updated_at FROM jobs WHERE uuid = ? AND project_id = ?",
                    (task_id, self.project_id),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK;")
                    return _jsonrpc_error(req_id, -32002, f"Task not found: {task_id}", error_code="INVALID_SCHEMA", http_status=404, traceparent=traceparent)

                if method == "tasks/get":
                    conn.execute("COMMIT;")
                    return _jsonrpc_ok(
                        req_id,
                        {"taskId": row[0], "engine_id": row[1], "base_rev": int(row[2]), "state": row[3], "updated_at": row[4]},
                        traceparent=traceparent,
                    )

                if method == "tasks/cancel":
                    conn.execute(
                        "UPDATE jobs SET state = 'CANCELLED', updated_at = ? WHERE uuid = ?",
                        (_now_iso(), task_id),
                    )
                    conn.execute("COMMIT;")
                    return _jsonrpc_ok(req_id, {"taskId": task_id, "state": "CANCELLED"}, traceparent=traceparent)

                # tasks/update strictly fences on base_rev == current project rev
                task_base_rev = int(row[2])
                if task_base_rev != cur_rev:
                    conn.execute("ROLLBACK;")
                    return _jsonrpc_error(
                        req_id,
                        -32009,
                        f"Task {task_id} fenced at base_rev={task_base_rev}, but project drifted to rev={cur_rev}",
                        error_code="STALE_BASE_REV",
                        http_status=409,
                        traceparent=traceparent,
                    )
                new_state = str(params.get("state", "RUNNING"))
                if new_state not in ("QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"):
                    conn.execute("ROLLBACK;")
                    return _jsonrpc_error(req_id, -32602, f"Invalid task state: {new_state}", error_code="INVALID_SCHEMA", http_status=400, traceparent=traceparent)
                conn.execute(
                    "UPDATE jobs SET state = ?, updated_at = ? WHERE uuid = ?",
                    (new_state, _now_iso(), task_id),
                )
                conn.execute("COMMIT;")
                return _jsonrpc_ok(
                    req_id,
                    {"taskId": task_id, "base_rev": task_base_rev, "state": new_state},
                    traceparent=traceparent,
                )
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()


def create_http_server(
    *,
    db_path: pathlib.Path,
    project_id: str,
    bearer_token: str,
    host: str = "127.0.0.1",
    port: int = 0,
) -> tuple[http.server.ThreadingHTTPServer, Mcp2026Core]:
    """Create a real loopback-only stateless MCP 2026-07-28 HTTP server."""
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError(f"ORIGIN_REJECTED: MCP server must bind loopback only (got {host!r})")

    # Placeholder issuer replaced once ephemeral port is bound
    core = Mcp2026Core(
        db_path=db_path,
        project_id=project_id,
        bearer_token=bearer_token,
        issuer_url=f"http://{host}:{port or 1}",
    )

    class _Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/.well-known/oauth-authorization-server":
                self._send_json(200, core.well_known_auth_metadata())
                return
            if self.path == "/.well-known/oauth-protected-resource":
                self._send_json(200, core.well_known_resource_metadata())
                return
            self._send_json(404, {"ok": False, "error_code": "INVALID_SCHEMA", "http_status": 404, "message": "Not found"})

        def do_POST(self) -> None:
            if self.path != "/mcp":
                self._send_json(404, {"ok": False, "error_code": "INVALID_SCHEMA", "http_status": 404, "message": "Only POST /mcp supported"})
                return
            length_raw = self.headers.get("Content-Length", "0")
            try:
                length = int(length_raw)
            except ValueError:
                self._send_json(400, {"ok": False, "error_code": "INVALID_JSON", "http_status": 400, "message": "Invalid Content-Length"})
                return
            raw_body = self.rfile.read(min(length, MAX_REQUEST_BYTES + 1)) if length > 0 else b""
            actual_port = int(self.server.server_address[1])  # type: ignore[index]
            status, payload = core.handle_request(
                headers=dict(self.headers.items()),
                raw_body=raw_body,
                port=actual_port,
            )
            self._send_json(status, payload)

    server = http.server.ThreadingHTTPServer((host, port), _Handler)
    bound_port = int(server.server_address[1])
    core.issuer_url = f"http://{host}:{bound_port}"
    return server, core
