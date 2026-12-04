"""
Hardened Static Asset Server & CSP Builder for Vajra-Dhir Studio UI.
Enforces path-traversal confinement and isolated WASM Worker CSP policies.
"""

from __future__ import annotations

import gzip
import mimetypes
import pathlib
import urllib.parse
from typing import Any

STUDIO_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval'; "
    "worker-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "connect-src 'self' http://127.0.0.1:* ws://127.0.0.1:*; "
    "frame-ancestors 'none'"
)

STEP_WORKER_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval'; "
    "connect-src 'self' data: blob:"
)

_STATIC_MIME_MAP = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".wasm": "application/wasm",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def resolve_studio_static_asset(req_path: str) -> dict[str, Any]:
    """Serves compiled apps/workstation or apps/prototype-gui assets with strict CSP & MIME headers."""
    decoded = urllib.parse.unquote(req_path or "/").split("?", 1)[0]
    if "\\" in decoded or "\x00" in decoded or ":" in decoded:
        return {"status": 404, "content_type": "text/plain", "csp": STUDIO_CSP, "cache_control": "no-store", "body": b"Not Found"}
    parts = [p for p in decoded.split("/") if p]
    if ".." in parts or "." in parts:
        return {"status": 404, "content_type": "text/plain", "csp": STUDIO_CSP, "cache_control": "no-store", "body": b"Not Found"}
    rel = "/".join(parts)
    if not rel or rel == "index.html":
        rel = "index.html"

    for root in (pathlib.Path("apps/workstation/dist"), pathlib.Path("apps/prototype-gui/dist")):
        if root.is_dir():
            root_resolved = root.resolve()
            target = (root_resolved / rel).resolve()
            if target.is_relative_to(root_resolved) and target.is_file():
                ext = target.suffix.lower()
                ctype = _STATIC_MIME_MAP.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                is_wasm_worker = (
                    rel.startswith("assets/stepWorker.worker") or rel.startswith("assets/spiceWorker.worker")
                ) and ext in (".js", ".mjs")
                cache_ctl = "no-cache" if rel == "index.html" else ("public, max-age=31536000, immutable" if rel.startswith("assets/") else "no-cache")
                return {
                    "status": 200,
                    "content_type": ctype,
                    "csp": STEP_WORKER_CSP if is_wasm_worker else STUDIO_CSP,
                    "cache_control": cache_ctl,
                    "compressible": ext in (".html", ".js", ".mjs", ".css", ".svg", ".json"),
                    "body": target.read_bytes(),
                }

    if rel == "index.html":
        html = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'/>"
            "<title>Vajra-Dhir Studio</title></head>"
            "<body style='background:#141416;color:#D8D8DE;font-family:sans-serif;padding:24px'>"
            "<h1>Vajra-Dhir Studio (Loopback 127.0.0.1:41900)</h1>"
            "<p>Daemon health: <code>/api/v1/health</code>. Run <code>pnpm build</code> or <code>pnpm studio</code> to serve the compiled frontend UI bundle.</p>"
            "</body></html>"
        ).encode("utf-8")
        return {
            "status": 200,
            "content_type": "text/html; charset=utf-8",
            "csp": STUDIO_CSP,
            "cache_control": "no-cache",
            "compressible": True,
            "body": html,
        }
    return {"status": 404, "content_type": "text/plain", "csp": STUDIO_CSP, "cache_control": "no-store", "body": b"Not Found"}


def serve_static_asset_if_found(handler: Any, path: str, pending_session_cookie: str = "") -> bool:
    if path.startswith(("/api/", "/stitch/", "/ws/", "/mcp", "/acp")):
        return False
    asset = resolve_studio_static_asset(path)
    if asset["status"] != 200:
        return False
    payload = asset["body"]
    use_gzip = (
        bool(asset.get("compressible"))
        and len(payload) > 1024
        and "gzip" in (handler.headers.get("Accept-Encoding") or "").lower()
    )
    if use_gzip:
        payload = gzip.compress(payload, compresslevel=5)
    handler.send_response(200)
    handler.send_header("Content-Type", asset["content_type"])
    handler.send_header("Content-Security-Policy", asset["csp"])
    handler.send_header("Cache-Control", asset.get("cache_control", "no-cache"))
    handler.send_header("Cross-Origin-Opener-Policy", "same-origin")
    handler.send_header("Cross-Origin-Embedder-Policy", "credentialless")
    if pending_session_cookie:
        handler.send_header("Set-Cookie", pending_session_cookie)
    if use_gzip:
        handler.send_header("Content-Encoding", "gzip")
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)
    return True
