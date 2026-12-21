"""TDD tests for Task 3.5A: schema version guards, backup, tx_intent crash recovery, cache GC, disk guard, scaffold purge & no python-mirror."""

from __future__ import annotations

import os
import pathlib
import sqlite3
import sys
import time

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _REPO_ROOT / "packages" / "vd-daemon" / "src"
_CLI_ROOT = _REPO_ROOT / "packages" / "vd-cli-anything"
for _p in (_DAEMON_SRC, _CLI_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def test_schema_version_guard_and_pre_migration_backup(tmp_path: pathlib.Path) -> None:
    from persistence import SchemaVersionError, backup_sqlite_before_migration, check_schema_version

    db_path = tmp_path / "board.vd.db"
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("CREATE TABLE items (id TEXT PRIMARY KEY)")
        con.execute("INSERT INTO items VALUES ('x1')")
        con.execute("PRAGMA user_version = 99")
        con.commit()

        # Older app (supported=8) MUST refuse newer DB (99)
        with pytest.raises(SchemaVersionError, match="99"):
            check_schema_version(con, supported_version=8)

        # Older DB (<= supported) passes and online backup preserves rows
        con.execute("PRAGMA user_version = 6")
        con.commit()
        check_schema_version(con, supported_version=8)
    finally:
        con.close()

    bak_path = backup_sqlite_before_migration(db_path)
    assert bak_path.is_file()
    bak_con = sqlite3.connect(str(bak_path))
    try:
        assert bak_con.execute("SELECT id FROM items").fetchone()[0] == "x1"
    finally:
        bak_con.close()


def test_tx_intent_two_phase_crash_reconciliation(tmp_path: pathlib.Path) -> None:
    from persistence import (
        begin_tx_intent,
        commit_tx_intent,
        ensure_tx_intent_table,
        mark_tx_intent_staged,
        reconcile_dirty_tx,
    )

    proj = tmp_path / "proj"
    proj.mkdir()
    target = proj / "board.kicad_pcb"
    target.write_text("OLD_REV_41", encoding="utf-8")

    con = sqlite3.connect(str(tmp_path / "tx.vd.db"))
    con.row_factory = sqlite3.Row
    try:
        ensure_tx_intent_table(con)

        # Simulate crash in STAGED state with backup content recorded
        begin_tx_intent(
            con,
            tx_id="tx-crash-1",
            rev_id=42,
            files=[{"rel_path": "board.kicad_pcb", "prior_content": "OLD_REV_41"}],
        )
        target.write_text("PARTIAL_REV_42", encoding="utf-8")
        mark_tx_intent_staged(con, "tx-crash-1")

        # Committed tx stays untouched
        begin_tx_intent(con, tx_id="tx-ok-1", rev_id=41, files=[])
        mark_tx_intent_staged(con, "tx-ok-1")
        commit_tx_intent(con, "tx-ok-1")

        report = reconcile_dirty_tx(con, proj)
        assert report["reconciled_count"] == 1
        assert "tx-crash-1" in report["rolled_back_tx_ids"]
        assert target.read_text(encoding="utf-8") == "OLD_REV_41"
        st = con.execute("SELECT state FROM tx_intent WHERE tx_id = 'tx-crash-1'").fetchone()[0]
        assert st == "ROLLED_BACK"
    finally:
        con.close()


def test_free_disk_guard_and_lru_cache_gc_and_long_path(tmp_path: pathlib.Path) -> None:
    from persistence import DiskSpaceError, ensure_free_disk_bytes, gc_cache_dir
    from security.safe_io import normalize_fs_path

    # Unrealistically huge floor MUST fail closed
    with pytest.raises(DiskSpaceError):
        ensure_free_disk_bytes(tmp_path, min_bytes=10**18)

    # Realistic 1-byte floor succeeds
    assert ensure_free_disk_bytes(tmp_path, min_bytes=1) >= 1

    # LRU cache GC removes oldest files while preserving protected ledger/lock files
    cache = tmp_path / "cache"
    cache.mkdir()
    old_f = cache / "old.bin"
    new_f = cache / "new.bin"
    lock_f = cache / "hwir.lock"
    ledger_f = cache / "v5_execution_ledger.json"
    old_f.write_bytes(b"a" * 1000)
    new_f.write_bytes(b"b" * 1000)
    lock_f.write_bytes(b"c" * 100)
    ledger_f.write_bytes(b"d" * 100)
    now = time.time()
    os.utime(old_f, (now - 100, now - 100))
    os.utime(new_f, (now - 10, now - 10))
    os.utime(lock_f, (now - 500, now - 500))
    os.utime(ledger_f, (now - 500, now - 500))

    res = gc_cache_dir(cache, max_cache_bytes=1300)
    assert res["evicted_files"] >= 1
    assert not old_f.exists()
    assert new_f.exists()
    assert lock_f.exists()
    assert ledger_f.exists()

    # Cross-OS path normalization helper
    norm = normalize_fs_path(tmp_path / ("a" * 20))
    assert norm


def test_scaffold_wrappers_purged_from_default_discovery() -> None:
    from cli_anything.vd_common.harness_factory import list_harnesses

    default_res = list_harnesses()
    assert default_res["convertible_count"] == 0
    assert default_res["convertible_targets"] == []
    assert all(h["backend_integrated"] is True for h in default_res["installed"])

    dev_res = list_harnesses(include_dev_scaffolds=True)
    assert dev_res["convertible_count"] > 0


def test_native_bridge_drops_python_mirror_fallback(monkeypatch) -> None:
    import _native_bridge

    monkeypatch.setattr(_native_bridge, "_find_vd_kernel_binary", lambda: None)
    res = _native_bridge.run_kernel_op("drc", {"components": [], "traces": [], "vias": [], "nets": []})
    assert res["ok"] is False
    assert res["error_code"] == "TOOL_MISSING_UNVERIFIED"
    assert res.get("engine") != "python-mirror"
