"""
Loopback-Only Request Authentication, CORS & Fetch-Site Hardening Middleware.
Enforces 127.0.0.1/localhost Host validation (DNS-rebinding defense),
Origin + Sec-Fetch-Site CSWSH defense, and one-time exchange code / session token gating.
"""

from __future__ import annotations
import logging

import http.cookies
import json
import os
import secrets
import threading
import time
import urllib.parse
from typing import Any, Optional

_EXCHANGE_LOCK = threading.Lock()
_EXCHANGE_CODE_TTL_SEC = 60.0
_EXCHANGE_CODES: dict[str, float] = {}
_ENV_EXCHANGE_SEEDED = False


def get_session_token() -> str:
    return os.environ.get("VD_SESSION_TOKEN", "").strip()


def get_agent_token() -> str:
    return os.environ.get("VD_AGENT_TOKEN", "").strip()


def require_human_principal(handler: Any) -> Optional[tuple[int, dict[str, Any]]]:
    principal = str(getattr(handler, "_auth_principal", "") or "").strip().lower()
    if principal != "human":
        return 403, {
            "success": False,
            "error_code": "HUMAN_PRINCIPAL_REQUIRED",
            "error": "Human session principal required for this operation.",
        }
    return None


def resolve_effective_actor_kind(handler: Any, requested_actor_kind: Any) -> tuple[bool, str]:
    principal = str(getattr(handler, "_auth_principal", "human") or "human").strip().lower()
    req_kind = str(requested_actor_kind).strip().lower() if requested_actor_kind is not None else ""
    if principal == "agent":
        if req_kind == "human":
            return False, "Agent principal cannot claim actor_kind='human'"
        return True, "agent"
    if req_kind in ("agent", "readonly_untrusted"):
        return True, req_kind
    return True, "human"


def redeem_exchange_code(candidate: str) -> bool:
    global _ENV_EXCHANGE_SEEDED
    cand = (candidate or "").strip()
    if not cand:
        return False
    now = time.monotonic()
    with _EXCHANGE_LOCK:
        if not _ENV_EXCHANGE_SEEDED:
            _ENV_EXCHANGE_SEEDED = True
            env_code = os.environ.get("VD_EXCHANGE_CODE", "").strip()
            if env_code:
                _EXCHANGE_CODES[env_code] = now + _EXCHANGE_CODE_TTL_SEC
        expired = [k for k, exp in _EXCHANGE_CODES.items() if now > exp]
        for k in expired:
            _EXCHANGE_CODES.pop(k, None)
        matched_key = None
        for k in list(_EXCHANGE_CODES.keys()):
            if secrets.compare_digest(cand, k):
                matched_key = k
                break
        if matched_key is not None:
            _EXCHANGE_CODES.pop(matched_key, None)
            return True
    return False


def is_loopback_hostname(raw: str, *, expected_port: Optional[int] = None) -> bool:
    h = (raw or "").strip().lower()
    if not h or "@" in h or "/" in h or any(c.isspace() for c in h):
        return False
    port_str: Optional[str] = None
    if h.startswith("["):
        end = h.find("]")
        if end == -1:
            return False
        host_only = h[: end + 1]
        rest = h[end + 1 :]
        if rest:
            if not rest.startswith(":"):
                return False
            port_str = rest[1:]
        if host_only != "[::1]":
            return False
    elif h.count(":") == 1:
        host_only, port_str = h.rsplit(":", 1)
    else:
        host_only = h
    if host_only not in ("127.0.0.1", "localhost", "::1", "[::1]"):
        return False
    if port_str is not None:
        if not port_str.isdigit():
            return False
        p = int(port_str)
        if p < 1 or p > 65535:
            return False
        if expected_port is not None and p != expected_port:
            return False
    return True


def is_allowed_origin(origin: str, *, expected_port: Optional[int] = None) -> bool:
    if not origin:
        return True
    dev_origin = os.environ.get("VD_DEV_ORIGIN", "").strip()
    if dev_origin and origin.strip() == dev_origin:
        return True
    try:
        parsed = urllib.parse.urlparse(origin.strip())
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if (parsed.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
        return False
    if expected_port is not None and parsed.port != expected_port:
        return False
    return True


_AUTH_RL_LOCK = threading.Lock()
_AUTH_RL_BUCKETS: dict[tuple[str, str], list[float]] = {}


def check_auth_rate_limit(
    client_ip: str,
    bucket: str = "auth",
    *,
    limit: int = 10,
    window_sec: float = 60.0,
) -> bool:
    now = time.monotonic()
    key = (str(client_ip or "127.0.0.1"), bucket)
    with _AUTH_RL_LOCK:
        stamps = [t for t in _AUTH_RL_BUCKETS.get(key, []) if now - t < window_sec]
        if len(stamps) >= limit:
            _AUTH_RL_BUCKETS[key] = stamps
            return False
        stamps.append(now)
        _AUTH_RL_BUCKETS[key] = stamps
        return True


def is_forbidden_fetch_site(sec_fetch_site: str) -> bool:
    val = (sec_fetch_site or "").strip().lower()
    if not val:
        return False
    return val not in ("same-origin", "same-site", "none")


def send_cors(handler: Any, default_port: int) -> None:
    port = handler.server.server_address[1] if getattr(handler, "server", None) else default_port
    origin = (handler.headers.get("Origin") or "").strip()
    if origin and is_allowed_origin(origin, expected_port=port):
        handler.send_header("Access-Control-Allow-Origin", origin)
        handler.send_header("Vary", "Origin")
        handler.send_header("Access-Control-Allow-Credentials", "true")
    else:
        handler.send_header("Access-Control-Allow-Origin", f"http://127.0.0.1:{port}")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-VD-Token")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Cross-Origin-Opener-Policy", "same-origin")
    handler.send_header("Cross-Origin-Embedder-Policy", "credentialless")


def send_security_error(
    handler: Any,
    status: int,
    error: str,
    detail: str,
    *,
    include_cors: bool = False,
) -> None:
    payload = json.dumps({"error": error, "detail": detail}).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Connection", "close")
    if include_cors:
        handler._send_cors()
    handler.end_headers()
    handler.wfile.write(payload)
    handler.close_connection = True


def check_request_security(
    handler: Any,
    path: str,
    parsed_url: urllib.parse.ParseResult,
    *,
    allow_public_health: bool = True,
) -> tuple[bool, str]:
    bound_port = handler.server.server_address[1] if getattr(handler, "server", None) else None
    host_hdr = (handler.headers.get("Host") or "").strip()
    if not host_hdr or not is_loopback_hostname(host_hdr, expected_port=bound_port):
        send_security_error(handler, 403, "FORBIDDEN_HOST", "Missing or non-loopback Host rejected")
        return False, ""

    origin_hdr = (handler.headers.get("Origin") or "").strip()
    if origin_hdr and not is_allowed_origin(origin_hdr, expected_port=bound_port):
        send_security_error(handler, 403, "FORBIDDEN_ORIGIN", "Cross-origin request rejected")
        return False, ""

    sec_fetch_site = (handler.headers.get("Sec-Fetch-Site") or "").strip()
    if is_forbidden_fetch_site(sec_fetch_site):
        send_security_error(handler, 403, "FORBIDDEN_CROSS_SITE", "Cross-site browser fetch rejected")
        return False, ""

    expected = get_session_token()
    agent_expected = get_agent_token()
    if allow_public_health and (
        (path == "/api/v1/auth/exchange" and getattr(handler, "command", "") == "POST")
        or path in (
            "/api/v1/health",
            "/api/health",
            "/api/v1/ready",
            "/api/ready",
            "/manifest.webmanifest",
            "/favicon.ico",
            "/favicon.svg",
            "/icon-192.png",
            "/icon-512.png",
        )
        or path.startswith("/icons/")
    ):
        return True, ""

    if not expected and not agent_expected:
        send_security_error(handler, 401, "UNAUTHORIZED", "Missing or invalid session token", include_cors=True)
        return False, ""

    auth_hdr = (handler.headers.get("Authorization") or "").strip()
    bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
    x_tok = (handler.headers.get("X-VD-Token") or "").strip()
    qs = urllib.parse.parse_qs(parsed_url.query)
    q_code = (qs.get("code") or [""])[0].strip() if path in ("/", "/index.html") else ""
    cookie_tok = ""
    raw_cookie = handler.headers.get("Cookie") or ""
    if raw_cookie:
        try:
            ck = http.cookies.SimpleCookie()
            ck.load(raw_cookie)
            if "vd_session" in ck:
                cookie_tok = ck["vd_session"].value.strip()
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 261)

    for candidate in (bearer, x_tok, cookie_tok):
        if expected and candidate and secrets.compare_digest(candidate, expected):
            handler._auth_principal = "human"
            return True, ""
        if agent_expected and candidate and secrets.compare_digest(candidate, agent_expected):
            handler._auth_principal = "agent"
            return True, ""

    if expected and q_code and redeem_exchange_code(q_code):
        handler._auth_principal = "human"
        return True, f"vd_session={expected}; HttpOnly; SameSite=Strict; Path=/"

    send_security_error(handler, 401, "UNAUTHORIZED", "Missing or invalid session token", include_cors=True)
    return False, ""


def handle_options_preflight(handler: Any) -> None:
    bound_port = handler.server.server_address[1] if getattr(handler, "server", None) else None
    host_hdr = (handler.headers.get("Host") or "").strip()
    origin_hdr = (handler.headers.get("Origin") or "").strip()
    sec_fetch_site = (handler.headers.get("Sec-Fetch-Site") or "").strip()
    if (
        not host_hdr
        or not is_loopback_hostname(host_hdr, expected_port=bound_port)
        or (origin_hdr and not is_allowed_origin(origin_hdr, expected_port=bound_port))
        or is_forbidden_fetch_site(sec_fetch_site)
    ):
        handler.send_response(403)
        handler.end_headers()
        return
    handler.send_response(204)
    handler._send_cors()
    handler.end_headers()
