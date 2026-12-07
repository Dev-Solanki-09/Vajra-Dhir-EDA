"""Serialized SQLite transaction & _tx_actor_ctx privilege-reset helpers."""

from __future__ import annotations

import contextlib
import sqlite3
import threading
from typing import Iterator, Optional

DB_LOCK = threading.RLock()


def reset_actor_ctx(con: Optional[sqlite3.Connection]) -> None:
    if con is None:
        return
    try:
        if con.in_transaction:
            con.rollback()
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
        con.commit()
    except sqlite3.Error:
        pass


@contextlib.contextmanager
def sqlite_tx(
    con: sqlite3.Connection,
    *,
    actor_kind: str = "readonly_untrusted",
    allow_lock_override: int = 0,
) -> Iterator[sqlite3.Connection]:
    with DB_LOCK:
        if not con.in_transaction:
            con.execute("BEGIN IMMEDIATE")
        try:
            con.execute(
                "UPDATE _tx_actor_ctx SET actor_kind = ?, allow_lock_override = ? WHERE singleton = 1",
                (actor_kind, 1 if allow_lock_override else 0),
            )
            yield con
            con.commit()
        except Exception:
            try:
                if con.in_transaction:
                    con.rollback()
            except sqlite3.Error:
                pass
            raise
        finally:
            reset_actor_ctx(con)
