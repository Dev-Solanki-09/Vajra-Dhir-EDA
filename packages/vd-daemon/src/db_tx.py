"""Temporary strangler-fig seam delegating SQLite tx & _tx_actor_ctx to broker.py (deleted in Task 3.4C)."""

from __future__ import annotations

import contextlib
import sqlite3

try:
    from .broker import DB_LOCK, broker_tx, reset_actor_ctx
except ImportError:
    from broker import DB_LOCK, broker_tx, reset_actor_ctx  # type: ignore[no-redef]


def sqlite_tx(
    con: sqlite3.Connection,
    *,
    actor_kind: str = "readonly_untrusted",
    allow_lock_override: int = 0,
) -> contextlib.AbstractContextManager[sqlite3.Connection]:
    return broker_tx(con, actor_kind=actor_kind, allow_lock_override=allow_lock_override)


__all__ = ["DB_LOCK", "reset_actor_ctx", "sqlite_tx"]
