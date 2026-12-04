"""OS Process Sandboxing helper for external ACP agents & isolated verification workers (<150 LOC)."""

from __future__ import annotations

import os
import pathlib
import platform
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional


class Ring2IsolationError(RuntimeError):
    """Raised fail-closed when required Ring-2 zero-egress isolation is unavailable."""


def verify_ring2_isolation(
    *,
    host_os: Optional[str] = None,
    network_mode: str = "none",
    has_container_runtime: Optional[bool] = None,
    has_gvisor_runsc: Optional[bool] = None,
    require_gvisor: bool = False,
) -> Dict[str, Any]:
    """Fail-closed check for Ring-2 zero-egress isolation capabilities."""
    if network_mode != "none":
        raise Ring2IsolationError(
            f"403 RING2_EGRESS_BLOCKED: network_mode must be 'none', got {network_mode!r}"
        )

    os_name = (host_os or platform.system()).strip().lower()
    if has_container_runtime is None:
        has_container_runtime = bool(shutil.which("docker") or shutil.which("podman"))
    if has_gvisor_runsc is None:
        has_gvisor_runsc = os_name == "linux" and bool(shutil.which("runsc"))

    if require_gvisor and (os_name != "linux" or not has_container_runtime or not has_gvisor_runsc):
        raise Ring2IsolationError(
            f"ERR_UNSUPPORTED_RING2_ISOLATION: gVisor (runsc) requires Linux with runsc configured "
            f"(host_os={os_name}, container_runtime={has_container_runtime}, runsc={has_gvisor_runsc})"
        )

    if not has_container_runtime:
        raise Ring2IsolationError(
            f"ERR_UNSUPPORTED_RING2_ISOLATION: zero-egress container runtime unavailable on {os_name}; "
            "refusing silent unsandboxed fallback"
        )

    if os_name == "linux":
        backend = "linux_gvisor_runsc" if has_gvisor_runsc else "linux_oci_none"
    elif os_name in ("windows", "win32", "darwin", "macos"):
        backend = "vm_backed_oci_none"
    else:
        raise Ring2IsolationError(f"ERR_UNSUPPORTED_RING2_ISOLATION: unsupported host_os={os_name}")

    return {
        "ok": True,
        "host_os": os_name,
        "backend": backend,
        "network_mode": "none",
        "gvisor_runsc": bool(has_gvisor_runsc and os_name == "linux"),
    }


_SAFE_ENV_KEYS = frozenset({
    "PATH",
    "SYSTEMROOT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
    "PYTHONUTF8",
    "PYTHONPATH",
})


def build_sandboxed_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Strips cloud tokens, credentials & secrets from child environment before execution."""
    env = {k: v for k, v in os.environ.items() if k.upper() in _SAFE_ENV_KEYS}
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["VD_SANDBOXED_ACTOR"] = "1"
    if extra:
        for k, v in extra.items():
            if not any(s in k.upper() for s in ("TOKEN", "SECRET", "API_KEY", "PASSPHRASE")):
                env[k] = v
    return env


def run_sandboxed_subprocess(
    cmd: List[str],
    *,
    work_dir: pathlib.Path,
    timeout_sec: float = 20.0,
    extra_env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    """Runs external tool/agent inside confined cwd with stripped env and isolated process group."""
    cwd = pathlib.Path(work_dir).resolve()
    cwd.mkdir(parents=True, exist_ok=True)
    kwargs: Dict[str, Any] = {
        "cwd": str(cwd),
        "env": build_sandboxed_env(extra_env),
        "capture_output": True,
        "text": True,
        "timeout": timeout_sec,
    }
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    return subprocess.run(cmd, **kwargs)
