"""Human-native workstation, VS Code, and KiCad loopback bridge for CLI-Anything harnesses."""

from __future__ import annotations

import json
import os
import pathlib
import secrets
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_DAEMON_URL = "http://127.0.0.1:41900"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_strict_loopback_url(url: str) -> bool:
    """Validate strictly http:// scheme, no userinfo tricks, and loopback hostname."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "http":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    return (parsed.hostname or "").lower() in _LOOPBACK_HOSTS


def verify_human_session_token(candidate: Optional[str]) -> bool:
    """Verify a daemon-issued human session token (never trusting flags or actor env vars)."""
    tok = (candidate or "").strip()
    expected = os.environ.get("VD_SESSION_TOKEN", "").strip()
    agent_tok = os.environ.get("VD_AGENT_TOKEN", "").strip()
    if not tok or not expected:
        return False
    if agent_tok and secrets.compare_digest(tok, agent_tok):
        return False
    return secrets.compare_digest(tok, expected)


def _post_loopback_json(
    target_url: str,
    body_dict: Dict[str, Any],
    *,
    token: Optional[str] = None,
    timeout_sec: float = 0.8,
) -> Dict[str, Any]:
    body = json.dumps(body_dict, sort_keys=True).encode("utf-8")
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    effective_tok = (token or os.environ.get("VD_AGENT_TOKEN", "")).strip()
    if effective_tok:
        headers["X-VD-Token"] = effective_tok

    req = urllib.request.Request(target_url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            decoded = json.loads(raw) if raw.strip() else {}
            return {
                "reachable": True,
                "status_code": int(resp.status),
                "loopback_url": target_url,
                "body": decoded,
            }
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            decoded = json.loads(raw) if raw.strip() else {"error": str(exc)}
        except json.JSONDecodeError:
            decoded = {"error": raw or str(exc)}
        return {
            "reachable": True,
            "status_code": int(exc.code),
            "loopback_url": target_url,
            "body": decoded,
        }
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {
            "reachable": False,
            "loopback_url": target_url,
            "reason": str(exc),
        }


def commit_tx_via_daemon(
    req_payload: Dict[str, Any],
    *,
    human_token: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout_sec: float = 1.5,
) -> Dict[str, Any]:
    """Route TX commits through the live daemon so daemon remains single writer & WS broadcaster."""
    resolved_base = (base_url or os.environ.get("VD_DAEMON_URL") or DEFAULT_DAEMON_URL).strip()
    if not is_strict_loopback_url(resolved_base):
        raise ValueError(f"NDA_AIRGAP_VIOLATION: Refused non-loopback sync target '{resolved_base}'")

    target_url = f"{resolved_base.rstrip('/')}/api/v1/tx/commit"
    res = _post_loopback_json(target_url, req_payload, token=human_token, timeout_sec=timeout_sec)
    if not res["reachable"]:
        return {
            "via_daemon": False,
            "offline_standalone": True,
            "loopback_url": target_url,
            "reason": res.get("reason", "daemon unreachable"),
        }
    return {
        "via_daemon": True,
        "offline_standalone": False,
        "http_status": int(res["status_code"]),
        "loopback_url": target_url,
        "body": res["body"],
    }


def sync_to_human_workstation(
    *,
    project: str,
    action: str,
    payload: Optional[Dict[str, Any]] = None,
    endpoint: str = "/api/v1/tx/preview",
    base_url: Optional[str] = None,
    timeout_sec: float = 0.8,
) -> Dict[str, Any]:
    """Notify the live Vajra-Dhīr Workstation/VS Code loopback daemon cleanly, degrading when offline."""
    resolved_base = (base_url or os.environ.get("VD_DAEMON_URL") or DEFAULT_DAEMON_URL).strip()
    if not is_strict_loopback_url(resolved_base):
        raise ValueError(f"NDA_AIRGAP_VIOLATION: Refused non-loopback sync target '{resolved_base}'")

    target_url = f"{resolved_base.rstrip('/')}{endpoint}"
    res = _post_loopback_json(
        target_url,
        {
            "origin_pane_id": f"cli-anything-{project}",
            "project": project,
            "action": action,
            "payload": payload or {},
        },
        timeout_sec=timeout_sec,
    )
    if not res["reachable"]:
        return {
            "synced": False,
            "offline_standalone": True,
            "loopback_url": target_url,
            "reason": res.get("reason", "daemon unreachable"),
        }
    return {
        "synced": 200 <= int(res["status_code"]) < 300,
        "status_code": int(res["status_code"]),
        "loopback_url": target_url,
        "response": res["body"],
    }


def emit_preview_sidecar(preview_png: Optional[str], *, project: str, summary: Dict[str, Any]) -> Optional[str]:
    """Write a small deterministic metadata/preview receipt alongside `--preview-png` when requested offline."""
    if not preview_png:
        return None
    target = pathlib.Path(preview_png)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
            b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
    sidecar = target.with_suffix(target.suffix + ".json")
    sidecar.write_text(json.dumps({"project": project, "summary": summary}, sort_keys=True, indent=2), encoding="utf-8")
    return str(target)
