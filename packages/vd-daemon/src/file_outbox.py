"""Transactional SQLite outbox for atomic hardware->firmware file synchronization (board_pins.h)."""

from __future__ import annotations

import hashlib
import os
import pathlib
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from typing import List

OUTBOX_DDL = """
CREATE TABLE IF NOT EXISTS file_outbox (
    id              TEXT PRIMARY KEY,
    target_path     TEXT NOT NULL,
    content         TEXT NOT NULL,
    sha256          TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at_utc  TEXT NOT NULL,
    flushed_at_utc  TEXT
);
"""


def _new_id() -> str:
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    return str(uuid.uuid4())


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_outbox_table(con: sqlite3.Connection) -> None:
    con.execute(OUTBOX_DDL)


def enqueue_file_write(con: sqlite3.Connection, target_path: pathlib.Path | str, content: str) -> str:
    """Enqueues a file write inside the caller's active SQLite transaction."""
    ensure_outbox_table(con)
    oid = _new_id()
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    con.execute(
        "INSERT INTO file_outbox (id, target_path, content, sha256, status, created_at_utc) VALUES (?, ?, ?, ?, 'pending', ?)",
        (oid, str(target_path), content, digest, _utc_now()),
    )
    return oid


def _write_atomic(target: pathlib.Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".vd_outbox_", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def flush_file_outbox(con: sqlite3.Connection) -> List[str]:
    """Flushes all pending outbox writes to disk atomically and marks them flushed."""
    ensure_outbox_table(con)
    rows = con.execute(
        "SELECT id, target_path, content FROM file_outbox WHERE status = 'pending' ORDER BY rowid ASC"
    ).fetchall()
    flushed: List[str] = []
    for oid, target_str, content in rows:
        target = pathlib.Path(str(target_str))
        _write_atomic(target, str(content))
        con.execute(
            "UPDATE file_outbox SET status = 'flushed', flushed_at_utc = ? WHERE id = ?",
            (_utc_now(), str(oid)),
        )
        flushed.append(target.name)
    if flushed:
        con.commit()
    return flushed
