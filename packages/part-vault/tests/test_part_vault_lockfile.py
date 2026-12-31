"""TDD tests for Task 3.5A: starter part_vault.duckdb build & per-project project.parts.lock.json."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_PV_SRC = _REPO_ROOT / "packages" / "part-vault" / "src"
if str(_PV_SRC) not in sys.path:
    sys.path.insert(0, str(_PV_SRC))

from vd_part_vault.lockfile import (  # noqa: E402
    LOCKFILE_NAME,
    build_starter_part_vault,
    verify_project_parts_lockfile,
    write_project_parts_lockfile,
)
from vd_part_vault.store import PartVault, PartVaultBuilder  # noqa: E402


def test_build_starter_part_vault_persists_real_rows(tmp_path: pathlib.Path) -> None:
    out_db = tmp_path / "part_vault.duckdb"
    stats = build_starter_part_vault(
        out_db,
        starter_kg_path=_REPO_ROOT / "fixtures" / "starter-kg" / "starter_kg.duckdb",
    )
    assert out_db.is_file()
    assert stats["parts_count"] >= 1
    with PartVault(out_db, read_only=True) as vault:
        cnt = vault.con.execute("SELECT COUNT(*) FROM vault_parts").fetchone()[0]
        assert cnt == stats["parts_count"]


def test_project_parts_lockfile_freezes_snapshot_against_vault_drift(tmp_path: pathlib.Path) -> None:
    vault_db = tmp_path / "part_vault.duckdb"
    with PartVaultBuilder(vault_db) as b:
        b.con.execute(
            "INSERT INTO vault_symbols (symbol_lib_id, source_repo, source_sha256, pin_count, default_fp, raw_sexpr) "
            "VALUES ('VD:R_0603', 'starter', 'aaa', 2, 'VD:R_0603', '(symbol R)')"
        )
        b.con.execute(
            "INSERT INTO vault_symbol_pins (symbol_lib_id, pin_number, pin_name, elec_type, x_nm, y_nm, rot_mdeg, abs_min_mv, abs_max_mv, max_current_ma, requires_cap_nf, internal_rd_ohm, pull_bias) "
            "VALUES ('VD:R_0603', '1', '1', 'passive', 0, 0, 0, 0, 50000, 100.0, 0.0, 0.0, 'none')"
        )
        b.con.execute(
            "INSERT INTO vault_footprints (footprint_id, source_repo, source_sha256, pad_count, unique_pin_cnt, has_courtyard, has_pin1_mark, crtyd_min_x_nm, crtyd_min_y_nm, crtyd_max_x_nm, crtyd_max_y_nm, step_rel_path, step_offset_json, raw_sexpr) "
            "VALUES ('VD:R_0603', 'starter', 'bbb', 2, 2, true, false, -1000000, -500000, 1000000, 500000, '', '{}', '(footprint R_0603)')"
        )
        b.con.execute(
            "INSERT INTO vault_parts (part_uid, mpn, manufacturer, lcsc_id, jlc_part_class, lifecycle_status, in_stock_qty, unit_price_usd, distributor_json, category, symbol_lib_id, footprint_id, datasheet_sha256, datasheet_json, spice_model_ref, verified_level) "
            "VALUES ('uid-r1', 'RC0603FR-0710KL', 'Yageo', 'C25804', 'Basic', 'ACTIVE', 10000, 0.002, '{}', 'resistor', 'VD:R_0603', 'VD:R_0603', 'ccc', '{}', '', 'verified')"
        )

    proj_dir = tmp_path / "proj"
    with PartVault(vault_db, read_only=True) as vault:
        lock_path = write_project_parts_lockfile(proj_dir, ["uid-r1"], vault)
    assert lock_path == proj_dir / LOCKFILE_NAME
    assert lock_path.is_file()

    # Check frozen contract contents
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    assert data["parts"]["uid-r1"]["mpn"] == "RC0603FR-0710KL"
    assert data["parts"]["uid-r1"]["symbol_sha256"] == "aaa"
    assert data["parts"]["uid-r1"]["footprint_sha256"] == "bbb"
    assert data["parts"]["uid-r1"]["abs_max_mv_by_pin"]["1"] == 50000

    # Verify passes when vault matches
    with PartVault(vault_db, read_only=True) as vault:
        assert verify_project_parts_lockfile(proj_dir, vault)["ok"] is True

    # Mutate global vault footprint hash -> lockfile verification detects drift
    with PartVaultBuilder(vault_db) as b:
        b.con.execute("UPDATE vault_footprints SET source_sha256 = 'DRIFTED' WHERE footprint_id = 'VD:R_0603'")

    with PartVault(vault_db, read_only=True) as vault:
        drift = verify_project_parts_lockfile(proj_dir, vault)
        assert drift["ok"] is False
        assert "uid-r1" in drift["drifted_part_uids"]

    # Missing part raises ValueError fail-closed
    with PartVault(vault_db, read_only=True) as vault:
        with pytest.raises(ValueError, match="not found"):
            write_project_parts_lockfile(proj_dir, ["missing-uid"], vault)
