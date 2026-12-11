"""Human-native workstation, VS Code, and KiCad loopback bridge for CLI-Anything harnesses."""

from __future__ import annotations

import json
import pathlib
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_DAEMON_URL = "http://127.0.0.1:41900"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_strict_loopback_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in _LOOPBACK_HOSTS


def sync_to_human_workstation(
    *,
    project: str,
    action: str,
    payload: Optional[Dict[str, Any]] = None,
    endpoint: str = "/api/v1/tx/preview",
    base_url: str = DEFAULT_DAEMON_URL,
    timeout_sec: float = 0.8,
) -> Dict[str, Any]:
    """Notify the live Vajra-Dhīr Workstation/VS Code loopback daemon cleanly, degrading when offline."""
    if not is_strict_loopback_url(base_url):
        raise ValueError(f"NDA_AIRGAP_VIOLATION: Refused non-loopback sync target '{base_url}'")

    target_url = f"{base_url.rstrip('/')}{endpoint}"
    body = json.dumps(
        {
            "origin_pane_id": f"cli-anything-{project}",
            "project": project,
            "action": action,
            "payload": payload or {},
        },
        sort_keys=True,
    ).encode("utf-8")

    req = urllib.request.Request(
        target_url,
        data=body,
        headers={"Content-Type": "application/json", "X-VD-Actor": "agent"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            decoded = json.loads(raw) if raw.strip() else {}
            return {
                "synced": True,
                "status_code": int(resp.status),
                "loopback_url": target_url,
                "response": decoded,
            }
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {
            "synced": False,
            "offline_standalone": True,
            "loopback_url": target_url,
            "reason": str(exc),
        }


def emit_preview_sidecar(preview_png: Optional[str], *, project: str, summary: Dict[str, Any]) -> Optional[str]:
    """Write a small deterministic metadata/preview receipt alongside `--preview-png` when requested offline."""
    if not preview_png:
        return None
    target = pathlib.Path(preview_png)
    target.parent.mkdir(parents=True, exist_ok=True)
    # 1x1 PNG valid header + CRC minimal bytes if empty, plus JSON sidecar for human/UI inspection
    if not target.exists():
        target.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
            b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
    sidecar = target.with_suffix(target.suffix + ".json")
    sidecar.write_text(json.dumps({"project": project, "summary": summary}, sort_keys=True, indent=2), encoding="utf-8")
    return str(target)
