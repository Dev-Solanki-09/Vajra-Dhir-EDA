"""
Parallel Worktree Isolation & `hw-merge` (Violet Ghost Lock Preservation) for Narad v0.0.1.
Creates isolated HW-IR SQLite snapshots under `.vd-worktrees/<thread_id>/` and performs
3-way / delta merge back into main HW-IR while preserving locked=1 entities.
"""

from __future__ import annotations

import pathlib
import re
import shutil
import sqlite3
from typing import Any, Dict, List

_SAFE_TID_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def create_worktree_snapshot(
    *,
    main_db: pathlib.Path,
    worktrees_root: pathlib.Path,
    thread_id: str,
    src_con: sqlite3.Connection | None = None,
) -> Dict[str, Any]:
    safe_tid = _SAFE_TID_RE.sub("-", thread_id.strip()) or "thread-0"
    wt_dir = pathlib.Path(worktrees_root) / safe_tid
    wt_dir.mkdir(parents=True, exist_ok=True)
    wt_db = wt_dir / "board.vd.db"
    # Use SQLite online backup API on the active connection when provided to avoid same-process lock contention
    owned_src = src_con is None
    active_src = src_con if src_con is not None else sqlite3.connect(str(main_db))
    dst_con = sqlite3.connect(str(wt_db))
    try:
        active_src.backup(dst_con)
    finally:
        dst_con.close()
        if owned_src:
            active_src.close()
    return {"thread_id": safe_tid, "dir": wt_dir, "db_path": wt_db}


def hw_merge(
    main_con: sqlite3.Connection,
    worktree_db: pathlib.Path,
    *,
    thread_id: str = "thread-0",
) -> Dict[str, Any]:
    """
    Merges unlocked component geometry/value deltas from `worktree_db` into `main_con`.
    Any attempt by a worktree to move/mutate a `locked=1` entity on `main_con` is
    refused and recorded in `violet_ghosts`.
    """
    wt_con = sqlite3.connect(str(worktree_db))
    merged_count = 0
    violet_ghosts: List[Dict[str, Any]] = []
    try:
        main_rows = {
            str(r[0]): (str(r[1]), int(r[2]), int(r[3]), int(r[4]), str(r[5]), str(r[6]), int(r[7]))
            for r in main_con.execute(
                "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str, locked FROM components WHERE COALESCE(deleted, 0) = 0"
            ).fetchall()
        }
        wt_rows = wt_con.execute(
            "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str FROM components WHERE COALESCE(deleted, 0) = 0"
        ).fetchall()

        cur = main_con.cursor()
        cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'agent', allow_lock_override = 0 WHERE singleton = 1")
        for cid, ref, x_nm, y_nm, rot_mdeg, side, val in wt_rows:
            cid_s = str(cid)
            m_row = main_rows.get(cid_s)
            if m_row is None:
                continue
            _, mx, my, mrot, mside, mval, mlocked = m_row
            if (int(x_nm), int(y_nm), int(rot_mdeg), str(side), str(val)) == (mx, my, mrot, mside, mval):
                continue
            if mlocked == 1:
                violet_ghosts.append({
                    "component_id": cid_s,
                    "refdes": str(ref),
                    "thread_id": thread_id,
                    "proposed": {"x_nm": int(x_nm), "y_nm": int(y_nm), "rot_mdeg": int(rot_mdeg)},
                    "locked_main": {"x_nm": mx, "y_nm": my, "rot_mdeg": mrot},
                    "status": "VIOLET_GHOST_CONFLICT",
                })
                continue
            cur.execute(
                "UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ?, value_str = ? WHERE id = ?",
                (int(x_nm), int(y_nm), int(rot_mdeg), str(side), str(val), cid_s),
            )
            merged_count += 1
        if merged_count:
            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
        cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
        main_con.commit()
    finally:
        wt_con.close()

    return {
        "thread_id": thread_id,
        "merged_count": merged_count,
        "violet_ghosts": violet_ghosts,
        "ok": len(violet_ghosts) == 0,
    }


def cleanup_worktree(worktrees_root: pathlib.Path, thread_id: str) -> bool:
    safe_tid = _SAFE_TID_RE.sub("-", thread_id.strip())
    if not safe_tid:
        return False
    wt_dir = pathlib.Path(worktrees_root) / safe_tid
    if wt_dir.is_dir():
        shutil.rmtree(wt_dir, ignore_errors=True)
        return True
    return False
