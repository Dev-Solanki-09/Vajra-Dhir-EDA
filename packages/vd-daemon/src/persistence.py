"""Persistence hardening: schema version guards, SQLite backups, tx_intent crash recovery, disk guard & LRU cache GC."""

from __future__ import annotations

import datetime
import json
import pathlib
import shutil
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

try:
    from .security.safe_io import atomic_write_text, jail_path
except ImportError:
    from security.safe_io import atomic_write_text, jail_path  # type: ignore[no-redef]

DEFAULT_MIN_FREE_DISK_BYTES = 500 * 1024 * 1024
_PROTECTED_CACHE_NAMES = frozenset({
    "hwir.lock",
    "instances.json",
    "v5_execution_ledger.json",
    "truth-stamp.json",
    "part_vault.duckdb",
})


class SchemaVersionError(RuntimeError):
    """Raised when opening a DB whose `PRAGMA user_version` is newer than this app supports."""


class DiskSpaceError(RuntimeError):
    """Raised when available disk space falls below the safe write floor."""


def _iso_utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_schema_version(con: sqlite3.Connection, *, supported_version: int) -> int:
    """Refuse to open a SQLite DB created by a newer schema version than `supported_version`."""
    row = con.execute("PRAGMA user_version").fetchone()
    db_ver = int(row[0]) if row else 0
    if db_ver > int(supported_version):
        raise SchemaVersionError(
            f"Database PRAGMA user_version={db_ver} is newer than supported={supported_version}; "
            "upgrade Vajra-Dhir EDA before opening this project."
        )
    return db_ver


def backup_sqlite_before_migration(
    db_path: str | pathlib.Path,
    *,
    backup_path: Optional[str | pathlib.Path] = None,
) -> pathlib.Path:
    """Create a crash-consistent SQLite online backup (`<name>.bak`) before running schema migrations."""
    src_path = pathlib.Path(db_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"SQLite DB not found for backup: {src_path}")
    dst_path = pathlib.Path(backup_path) if backup_path is not None else src_path.with_name(src_path.name + ".bak")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src_con = sqlite3.connect(str(src_path))
    dst_con = sqlite3.connect(str(dst_path))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    return dst_path


def ensure_free_disk_bytes(
    target_path: str | pathlib.Path,
    *,
    min_bytes: int = DEFAULT_MIN_FREE_DISK_BYTES,
) -> int:
    """Fail closed when free disk space on `target_path`'s volume is below `min_bytes`."""
    probe = pathlib.Path(target_path)
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    usage = shutil.disk_usage(str(probe))
    if usage.free < int(min_bytes):
        raise DiskSpaceError(
            f"Insufficient free disk space at {probe}: {usage.free} bytes free < {min_bytes} required."
        )
    return int(usage.free)


def gc_cache_dir(
    cache_dir: str | pathlib.Path,
    *,
    max_cache_bytes: int,
) -> Dict[str, Any]:
    """LRU-evict oldest unprotected files in `cache_dir` until total size <= `max_cache_bytes`."""
    root = pathlib.Path(cache_dir)
    if not root.is_dir():
        return {"evicted_files": 0, "freed_bytes": 0, "remaining_bytes": 0}

    entries: List[tuple[float, int, pathlib.Path, bool]] = []
    total = 0
    for f in root.rglob("*"):
        if not f.is_file():
            continue
        st = f.stat()
        protected = f.name in _PROTECTED_CACHE_NAMES or f.suffix == ".lock"
        total += st.st_size
        entries.append((st.st_mtime, st.st_size, f, protected))

    if total <= int(max_cache_bytes):
        return {"evicted_files": 0, "freed_bytes": 0, "remaining_bytes": total}

    evicted = 0
    freed = 0
    for _mtime, size, path, protected in sorted(entries, key=lambda item: item[0]):
        if total <= int(max_cache_bytes):
            break
        if protected:
            continue
        try:
            path.unlink()
            total -= size
            freed += size
            evicted += 1
        except OSError:
            continue

    return {"evicted_files": evicted, "freed_bytes": freed, "remaining_bytes": total}


_TX_INTENT_DDL = """
CREATE TABLE IF NOT EXISTS tx_intent (
    tx_id          TEXT PRIMARY KEY,
    rev_id         INTEGER NOT NULL,
    state          TEXT NOT NULL CHECK(state IN ('PENDING','STAGED','COMMITTED','ROLLED_BACK')),
    files_json     TEXT NOT NULL DEFAULT '[]',
    updated_at_utc TEXT NOT NULL
);
"""


def ensure_tx_intent_table(con: sqlite3.Connection) -> None:
    con.executescript(_TX_INTENT_DDL)
    con.commit()


def begin_tx_intent(
    con: sqlite3.Connection,
    *,
    tx_id: str,
    rev_id: int,
    files: Sequence[Dict[str, Any]],
) -> None:
    ensure_tx_intent_table(con)
    con.execute(
        "INSERT OR REPLACE INTO tx_intent (tx_id, rev_id, state, files_json, updated_at_utc) VALUES (?, ?, 'PENDING', ?, ?)",
        (str(tx_id), int(rev_id), json.dumps(list(files), sort_keys=True), _iso_utc_now()),
    )
    con.commit()


def mark_tx_intent_staged(con: sqlite3.Connection, tx_id: str) -> None:
    con.execute(
        "UPDATE tx_intent SET state = 'STAGED', updated_at_utc = ? WHERE tx_id = ?",
        (_iso_utc_now(), str(tx_id)),
    )
    con.commit()


def commit_tx_intent(con: sqlite3.Connection, tx_id: str) -> None:
    con.execute(
        "UPDATE tx_intent SET state = 'COMMITTED', updated_at_utc = ? WHERE tx_id = ?",
        (_iso_utc_now(), str(tx_id)),
    )
    con.commit()


def reconcile_dirty_tx(
    con: sqlite3.Connection,
    project_dir: str | pathlib.Path,
) -> Dict[str, Any]:
    """Roll back any `PENDING`/`STAGED` `tx_intent` rows left behind by a crash."""
    ensure_tx_intent_table(con)
    proj = pathlib.Path(project_dir).resolve()
    rows = con.execute(
        "SELECT tx_id, rev_id, state, files_json FROM tx_intent WHERE state IN ('PENDING','STAGED') ORDER BY rev_id DESC"
    ).fetchall()
    rolled_back: List[str] = []
    restored_files = 0
    for r in rows:
        tx_id = str(r[0])
        files = json.loads(str(r[3] or "[]"))
        for fentry in files:
            rel = str(fentry.get("rel_path") or "")
            if not rel:
                continue
            target = jail_path(proj, rel)
            if "prior_content" in fentry and fentry["prior_content"] is not None:
                atomic_write_text(target, str(fentry["prior_content"]))
                restored_files += 1
        con.execute(
            "UPDATE tx_intent SET state = 'ROLLED_BACK', updated_at_utc = ? WHERE tx_id = ?",
            (_iso_utc_now(), tx_id),
        )
        rolled_back.append(tx_id)
    if rolled_back:
        con.commit()
    return {
        "reconciled_count": len(rolled_back),
        "rolled_back_tx_ids": rolled_back,
        "restored_files": restored_files,
    }
