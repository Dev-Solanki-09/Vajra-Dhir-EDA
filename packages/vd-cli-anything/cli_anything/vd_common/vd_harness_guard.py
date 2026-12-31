"""Harness guardrails: airgap enforcement, --base-rev checks, --dry-run SAVEPOINTs, and artifact magic verification."""

from __future__ import annotations

import dataclasses
import json
import pathlib
import sqlite3
import sys
import tempfile
from typing import Any, Callable, Optional, Tuple

import click


def ensure_backend_paths(*rel_dirs: str) -> pathlib.Path:
    """Resolve repo root and ensure specified backend source trees are importable."""
    repo_root = pathlib.Path(__file__).resolve().parents[4]
    ns_dir = str((repo_root / "packages" / "vd-cli-anything" / "cli_anything").resolve())
    sys.path[:] = [p for p in sys.path if str(pathlib.Path(p or ".").resolve()) != ns_dir]
    pkg_root = str((repo_root / "packages" / "vd-cli-anything").resolve())
    if pkg_root not in sys.path:
        sys.path.insert(0, pkg_root)
    targets = rel_dirs or ("packages/vd-daemon/src", "packages/part-vault/src")
    for rel in targets:
        candidate = str((repo_root / rel).resolve())
        if pathlib.Path(candidate).is_dir():
            if candidate in sys.path:
                sys.path.remove(candidate)
            sys.path.insert(0, candidate)
    return repo_root


def _ensure_daemon_src_on_path() -> None:
    ensure_backend_paths("packages/vd-daemon/src")


def _get_daemon_primitives() -> Tuple[Callable[..., Tuple[bool, str]], Callable[..., None]]:
    try:
        from broker import verify_artifact_magic
        from egress_guard import enforce_airgap
    except ImportError:
        _ensure_daemon_src_on_path()
        from broker import verify_artifact_magic
        from egress_guard import enforce_airgap
    return verify_artifact_magic, enforce_airgap


@dataclasses.dataclass(frozen=True)
class StructuredRecoveryHint:
    """Actionable revision conflict hint emitted before exiting with status 2."""

    error_code: str
    expected_rev: int
    actual_rev: int
    hint: str
    recovery_cmd: str

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)


def _read_current_rev(con: sqlite3.Connection) -> int:
    tables = {
        str(row[0])
        for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    if "projects" in tables:
        cols = [str(r[1]) for r in con.execute("PRAGMA table_info(projects)").fetchall()]
        if "rev_lamport" in cols:
            row = con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()
            if row is not None and row[0] is not None:
                return int(row[0])
    if "hw_meta" in tables:
        row = con.execute("SELECT val FROM hw_meta WHERE key = 'rev_id'").fetchone()
        if row is not None:
            return int(row[0])
    if "meta" in tables:
        cols = [str(r[1]) for r in con.execute("PRAGMA table_info(meta)").fetchall()]
        if "rev_id" in cols:
            row = con.execute("SELECT rev_id FROM meta LIMIT 1").fetchone()
            if row is not None:
                return int(row[0])
        if "key" in cols and "val" in cols:
            row = con.execute("SELECT val FROM meta WHERE key = 'rev_id'").fetchone()
            if row is not None:
                return int(row[0])
    if "hw_revisions" in tables:
        row = con.execute("SELECT COALESCE(MAX(rev_id), 0) FROM hw_revisions").fetchone()
        if row is not None:
            return int(row[0])
    return 0


class VdGuardContext:
    """Context manager enforcing airgap, --base-rev concurrency safety, --dry-run SAVEPOINT isolation, and magic validation."""

    def __init__(
        self,
        *,
        db_path: pathlib.Path | str | None = None,
        base_rev: Optional[int] = None,
        dry_run: bool = False,
        dlp_tier: Optional[str] = None,
        command_hint: str = "cli-anything-vajra",
    ) -> None:
        self.db_path = pathlib.Path(db_path) if db_path is not None else None
        self.base_rev = base_rev
        self.dry_run = bool(dry_run)
        self.dlp_tier = dlp_tier
        self.command_hint = command_hint
        self._tmp_dir: Optional[tempfile.TemporaryDirectory[str]] = None
        self.work_dir: pathlib.Path = pathlib.Path.cwd()
        self.connection: Optional[sqlite3.Connection] = None
        self.current_rev: int = 0
        self._verify_magic_fn, self._enforce_airgap_fn = _get_daemon_primitives()

    def __enter__(self) -> "VdGuardContext":
        self._enforce_airgap_fn(dlp_tier=self.dlp_tier)
        if self.dry_run:
            self._tmp_dir = tempfile.TemporaryDirectory(prefix="vd_dry_run_")
            self.work_dir = pathlib.Path(self._tmp_dir.name)
        elif self.db_path is not None:
            self.work_dir = self.db_path.parent

        if self.db_path is not None and self.db_path.exists():
            con = sqlite3.connect(str(self.db_path), isolation_level=None)
            self.connection = con
            try:
                self.current_rev = _read_current_rev(con)
                if self.base_rev is not None and int(self.base_rev) != int(self.current_rev):
                    hint = StructuredRecoveryHint(
                        error_code="REVISION_CONFLICT",
                        expected_rev=int(self.current_rev),
                        actual_rev=int(self.base_rev),
                        hint=f"Workspace rev is {self.current_rev}; refresh board summary before retrying.",
                        recovery_cmd=f"{self.command_hint} --base-rev {self.current_rev}",
                    )
                    click.echo(hint.to_json())
                    con.close()
                    self.connection = None
                    if self._tmp_dir is not None:
                        self._tmp_dir.cleanup()
                        self._tmp_dir = None
                    raise SystemExit(2)
                if self.dry_run:
                    con.execute("BEGIN IMMEDIATE")
                    con.execute("SAVEPOINT vd_dry_run")
            except BaseException:
                if self.connection is not None:
                    self.connection.close()
                    self.connection = None
                if self._tmp_dir is not None:
                    self._tmp_dir.cleanup()
                    self._tmp_dir = None
                raise
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if self.connection is not None:
                if self.dry_run:
                    try:
                        self.connection.execute("ROLLBACK TO SAVEPOINT vd_dry_run")
                    except sqlite3.Error:
                        pass
                    try:
                        self.connection.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                self.connection.close()
                self.connection = None
        finally:
            if self._tmp_dir is not None:
                self._tmp_dir.cleanup()
                self._tmp_dir = None

    def verify_output(self, path: pathlib.Path | str, kind: str) -> Tuple[bool, str]:
        return self._verify_magic_fn(pathlib.Path(path), kind)
