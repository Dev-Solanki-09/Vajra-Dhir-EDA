"""Dynamic loopback instance registry, strict project_id scoping, Host pinning & owner-only token writer."""

from __future__ import annotations
import logging

import json
import os
import pathlib
import stat
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional

try:
    from .security.safe_io import atomic_write_text
except ImportError:
    from security.safe_io import atomic_write_text  # type: ignore[no-redef]

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_REGISTRY_PATH = _REPO_ROOT / ".vd-cache" / "instances.json"


def _load_registry(path: pathlib.Path) -> Dict[str, Dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return dict(data.get("instances") or {}) if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_registry(path: pathlib.Path, instances: Dict[str, Dict[str, Any]]) -> None:
    atomic_write_text(path, json.dumps({"instances": instances}, indent=2, sort_keys=True) + "\n")


def register_instance(
    registry_path: str | pathlib.Path = DEFAULT_REGISTRY_PATH,
    *,
    project_id: str,
    host: str = "127.0.0.1",
    port: int,
    pid: Optional[int] = None,
) -> Dict[str, Any]:
    path = pathlib.Path(registry_path)
    instances = _load_registry(path)
    entry = {
        "project_id": str(project_id),
        "host": str(host),
        "port": int(port),
        "url": f"http://{host}:{int(port)}",
        "pid": int(pid if pid is not None else os.getpid()),
    }
    instances[str(project_id)] = entry
    _save_registry(path, instances)
    return entry


def unregister_instance(
    registry_path: str | pathlib.Path = DEFAULT_REGISTRY_PATH,
    *,
    project_id: str,
) -> None:
    path = pathlib.Path(registry_path)
    instances = _load_registry(path)
    if instances.pop(str(project_id), None) is not None:
        _save_registry(path, instances)


def list_live_instances(registry_path: str | pathlib.Path = DEFAULT_REGISTRY_PATH) -> List[Dict[str, Any]]:
    return list(_load_registry(pathlib.Path(registry_path)).values())


def resolve_project_endpoint(
    registry_path: str | pathlib.Path,
    project_id: str,
) -> Optional[str]:
    entry = _load_registry(pathlib.Path(registry_path)).get(str(project_id))
    return str(entry["url"]) if entry and entry.get("url") else None


def require_project_scope(
    payload: Mapping[str, Any],
    *,
    active_project_id: str,
) -> Dict[str, Any]:
    """Fail-closed `project_id` scoping guard for multi-project HTTP & `/ws/session` frames."""
    pid = str(payload.get("project_id") or payload.get("projectId") or "").strip()
    if not pid:
        return {"ok": False, "status_code": 400, "error_code": "PROJECT_ID_REQUIRED"}
    if pid != str(active_project_id):
        return {
            "ok": False,
            "status_code": 403,
            "error_code": "PROJECT_SCOPE_MISMATCH",
            "expected": str(active_project_id),
            "received": pid,
        }
    return {"ok": True, "project_id": pid}


def is_strict_host_header(host_header: str, *, expected_port: int) -> bool:
    """Pin `Host:` strictly to loopback host + expected bound port (anti-DNS-rebinding)."""
    h = (host_header or "").strip().lower()
    if not h:
        return False
    allowed = {
        f"127.0.0.1:{int(expected_port)}",
        f"localhost:{int(expected_port)}",
        f"[::1]:{int(expected_port)}",
    }
    return h in allowed


def write_owner_only_token_file(path: str | pathlib.Path, token: str) -> pathlib.Path:
    """Write per-boot bearer token with `0600` POSIX permissions or Windows owner-only DACL."""
    out = atomic_write_text(path, token.strip() + "\n")
    if sys.platform == "win32":
        user = os.environ.get("USERNAME") or ""
        if user:
            try:
                subprocess.run(
                    ["icacls", str(out), "/inheritance:r", "/grant:r", f"{user}:(R,W)"],
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
            except OSError:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 128)
    else:
        os.chmod(out, stat.S_IRUSR | stat.S_IWUSR)
    return out
