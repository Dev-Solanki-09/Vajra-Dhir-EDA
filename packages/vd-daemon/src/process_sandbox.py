"""OS Process Sandboxing helper for external ACP agents & isolated verification workers (<150 LOC)."""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
from typing import Any, Dict, List, Optional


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
