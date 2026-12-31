"""Read-only DuckDB Part Vault (256 MB cap) and atomic-swap builder."""

from __future__ import annotations

import os
import pathlib
import shutil
import time
from typing import Any

import duckdb

_SCHEMA_PATH = pathlib.Path(__file__).resolve().parent / "schema.sql"


def _atomic_replace(src: pathlib.Path, dst: pathlib.Path, *, retries: int = 8) -> None:
    delay = 0.02
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2.0, 0.5)


class PartVault:
    """Concurrent multi-reader DuckDB Part Vault capped at 256 MB / 2 threads."""

    def __init__(self, db_path: str | pathlib.Path, *, read_only: bool = True) -> None:
        self.db_path = pathlib.Path(db_path)
        self.read_only = read_only
        self.con = duckdb.connect(str(self.db_path), read_only=read_only)
        self.con.execute("PRAGMA memory_limit='256MB'")
        self.con.execute("PRAGMA threads=2")

    def close(self) -> None:
        if getattr(self, "con", None) is not None:
            self.con.close()

    def __enter__(self) -> "PartVault":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


class PartVaultBuilder:
    """Builds or updates a Part Vault in a `.tmp` DuckDB file and atomically swaps on success."""

    def __init__(self, db_path: str | pathlib.Path) -> None:
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.tmp_path = self.db_path.with_name(f".{self.db_path.name}.{os.getpid()}.tmp")
        if self.tmp_path.exists():
            self.tmp_path.unlink()
        if self.db_path.is_file():
            shutil.copy2(self.db_path, self.tmp_path)
        self.con = duckdb.connect(str(self.tmp_path), read_only=False)
        self.con.execute("PRAGMA memory_limit='256MB'")
        self.con.execute("PRAGMA threads=2")
        self.con.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))

    def __enter__(self) -> "PartVaultBuilder":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            self.con.close()
        finally:
            if exc_type is None:
                _atomic_replace(self.tmp_path, self.db_path)
            elif self.tmp_path.exists():
                self.tmp_path.unlink()
