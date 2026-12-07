"""
REST & WebSocket Event Routes for Narad v0.0.1 (`/api/v1/narad/*`).
Exposes parallel `.vd-worktrees/`, `hw-merge` (Violet Ghost), structured Artifacts,
and inline comments, emitting `NARAD_EVENT` and `APPROVAL_REQUIRED` on `WS /ws/sync`.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
from typing import Any, Dict

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_NARAD_PARENT = _REPO_ROOT / "packages" / "narad-core"
if str(_NARAD_PARENT) not in sys.path:
    sys.path.insert(0, str(_NARAD_PARENT))

from narad_core.artifacts import ArtifactStore  # noqa: E402
from narad_core.worktrees import create_worktree_snapshot, hw_merge  # noqa: E402

try:
    from .kicad_routes import broadcast_ws_event
except ImportError:
    from kicad_routes import broadcast_ws_event

_ARTIFACT_STORE = ArtifactStore()
_WORKTREE_ROOT = _REPO_ROOT / ".vd-worktrees"
_WORKTREE_REGISTRY: Dict[str, str] = {}


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def handle_narad_get(handler: Any, path: str, full_path: str = "", con: sqlite3.Connection | None = None) -> bool:
    if path == "/api/v1/narad/artifacts":
        _send_json(handler, 200, {"artifacts": _ARTIFACT_STORE.list_all()})
        return True
    if path == "/api/v1/narad/worktrees":
        _send_json(handler, 200, {"worktrees": dict(_WORKTREE_REGISTRY)})
        return True
    return False


def handle_narad_post(handler: Any, path: str, req: Dict[str, Any], con: sqlite3.Connection | None = None) -> bool:
    if path == "/api/v1/narad/artifact":
        art = _ARTIFACT_STORE.create(
            title=str(req.get("title") or "Narad Artifact"),
            kind=str(req.get("kind") or "plan"),
            content=str(req.get("content") or ""),
        )
        broadcast_ws_event({"type": "NARAD_EVENT", "event": "artifact_created", "artifact_id": art["artifact_id"]})
        _send_json(handler, 200, {"ok": True, "artifact": art})
        return True

    if path == "/api/v1/narad/artifact/comment":
        aid = str(req.get("artifact_id") or "").strip()
        art = _ARTIFACT_STORE.add_comment(
            aid,
            anchor=str(req.get("anchor") or "doc"),
            author=str(req.get("author") or "engineer"),
            comment=str(req.get("comment") or ""),
        )
        if art is None:
            _send_json(handler, 404, {"ok": False, "error": f"Unknown artifact '{aid}'"})
            return True
        broadcast_ws_event({"type": "NARAD_EVENT", "event": "inline_comment", "artifact_id": aid})
        _send_json(handler, 200, {"ok": True, "artifact": art})
        return True

    if path == "/api/v1/narad/worktree/create":
        tid = str(req.get("thread_id") or "thread-1").strip()
        db_con = con or getattr(handler, "con", None)
        db_file = ""
        if db_con is not None:
            for r in db_con.execute("PRAGMA database_list").fetchall():
                if len(r) >= 3 and r[1] == "main" and r[2]:
                    db_file = str(r[2])
                    break
        if not db_file:
            _send_json(handler, 400, {"ok": False, "error": "On-disk SQLite DB required for worktree snapshot"})
            return True
        wt = create_worktree_snapshot(main_db=pathlib.Path(db_file), worktrees_root=_WORKTREE_ROOT, thread_id=tid, src_con=db_con)
        _WORKTREE_REGISTRY[wt["thread_id"]] = str(wt["db_path"])
        broadcast_ws_event({"type": "NARAD_EVENT", "event": "worktree_created", "thread_id": wt["thread_id"]})
        _send_json(handler, 200, {"ok": True, "thread_id": wt["thread_id"], "db_path": str(wt["db_path"])})
        return True

    if path == "/api/v1/narad/worktree/merge":
        tid = str(req.get("thread_id") or "thread-1").strip()
        wt_db_str = str(req.get("db_path") or _WORKTREE_REGISTRY.get(tid) or "")
        db_con = con or getattr(handler, "con", None)
        if db_con is None or not wt_db_str or not pathlib.Path(wt_db_str).is_file():
            _send_json(handler, 404, {"ok": False, "error": f"Unknown worktree '{tid}'"})
            return True
        res = hw_merge(db_con, pathlib.Path(wt_db_str), thread_id=tid)
        if res["violet_ghosts"]:
            broadcast_ws_event({"type": "APPROVAL_REQUIRED", "reason": "VIOLET_GHOST_CONFLICT", "violet_ghosts": res["violet_ghosts"]})
        else:
            broadcast_ws_event({"type": "NARAD_EVENT", "event": "worktree_merged", "thread_id": tid, "merged_count": res["merged_count"]})
        _send_json(handler, 200 if res["ok"] else 409, res)
        return True

    return False
