"""Crash-safe JSONL agent trajectory logging under .vd-history/trajectories/<session_id>.jsonl."""

from __future__ import annotations

import datetime
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional

_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_TRAJECTORY_DIR = _REPO_ROOT / ".vd-history" / "trajectories"


def _atomic_write_text(path: pathlib.Path, content: str) -> None:
    daemon_src = _REPO_ROOT / "packages" / "vd-daemon" / "src"
    if daemon_src.is_dir() and str(daemon_src) not in sys.path:
        sys.path.insert(0, str(daemon_src))
    from security.safe_io import atomic_write_text

    atomic_write_text(path, content)


def _trajectory_path(session_id: str, history_dir: Optional[pathlib.Path]) -> pathlib.Path:
    if not _SAFE_SESSION_RE.match(session_id) or ".." in session_id:
        raise ValueError(f"Invalid session_id '{session_id}'")
    base = pathlib.Path(history_dir) if history_dir is not None else DEFAULT_TRAJECTORY_DIR
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{session_id}.jsonl"


def append_trajectory(
    session_id: str,
    entry: Dict[str, Any],
    *,
    history_dir: Optional[pathlib.Path] = None,
) -> pathlib.Path:
    target = _trajectory_path(session_id, history_dir)
    record = dict(entry)
    record.setdefault("ts_utc", datetime.datetime.now(datetime.timezone.utc).isoformat())
    line = json.dumps(record, sort_keys=True, ensure_ascii=True)
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    new_body = f"{existing}{line}\n" if (not existing or existing.endswith("\n")) else f"{existing}\n{line}\n"
    _atomic_write_text(target, new_body)
    return target


def read_trajectory(
    session_id: str,
    *,
    history_dir: Optional[pathlib.Path] = None,
) -> List[Dict[str, Any]]:
    target = _trajectory_path(session_id, history_dir)
    if not target.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for raw in target.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            out.append(json.loads(raw))
    return out
