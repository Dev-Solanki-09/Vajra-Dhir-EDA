"""M-ACT-10 (M-CRIT-08) regression tests: unified SQLite schema, 002_manual_perfection, and schema_migrations."""

from __future__ import annotations

import pathlib
import sqlite3
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

from board_store import init_db  # noqa: E402


def test_python_init_db_matches_rust_migrations_and_user_version(tmp_path: pathlib.Path) -> None:
    con_py = init_db(tmp_path / "py.vd.db")
    try:
        uv_py = con_py.execute("PRAGMA user_version").fetchone()[0]
        assert uv_py == 4

        tables_py = {
            r[0]
            for r in con_py.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        for required in ("variants", "variant_overrides", "layout_rooms", "drc_waivers", "padstacks", "selection_queries", "fab_drawings", "schema_migrations"):
            assert required in tables_py, f"Missing table in Python init_db: {required}"

        mig_versions = sorted(
            int(r[0]) for r in con_py.execute("SELECT version FROM schema_migrations").fetchall()
        )
        assert mig_versions == [1, 2, 3, 4, 5, 6]
    finally:
        con_py.close()

    con_rs = sqlite3.connect(":memory:")
    try:
        for name in ("001_init.sql", "002_manual_perfection.sql", "003_pec_ir.sql", "0004_unify.sql", "005_durable_control_plane.sql", "006_pads_and_gate_receipts.sql"):
            sql = (_ROOT / "packages" / "hw-ir" / "schema" / name).read_text(encoding="utf-8")
            con_rs.executescript(sql)
        uv_rs = con_rs.execute("PRAGMA user_version").fetchone()[0]
        assert uv_rs == 4
    finally:
        con_rs.close()
