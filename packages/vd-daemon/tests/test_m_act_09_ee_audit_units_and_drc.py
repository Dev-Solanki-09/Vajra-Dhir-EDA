"""M-ACT-09 (M-CRIT-07, M-CRIT-15, M-CRIT-21) regression tests: milliohm units, no synthetic SMPS_STAGE, DrcProvider."""

from __future__ import annotations

import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import ee_audit_routes  # noqa: E402
from board_store import init_db, seed_reference_board  # noqa: E402


def test_parse_resistance_ohm_milliohm_vs_megaohm() -> None:
    assert ee_audit_routes._parse_resistance_ohm("10m") == pytest.approx(0.01)
    assert ee_audit_routes._parse_resistance_ohm("25.5m") == pytest.approx(0.0255)
    assert ee_audit_routes._parse_resistance_ohm("10M") == pytest.approx(10_000_000.0)
    assert ee_audit_routes._parse_resistance_ohm("4.7k") == pytest.approx(4700.0)
    assert ee_audit_routes._parse_resistance_ohm("100R") == pytest.approx(100.0)


def test_collect_unified_diagnostics_no_synthetic_smps_and_explicit_drc_coverage(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VD_DB_DIR", str(tmp_path / "db"))
    con = init_db(tmp_path / "db" / "test.vd.db")
    seed_reference_board(con)
    try:
        res_default = ee_audit_routes.collect_unified_diagnostics(con)
        assert res_default["coverage"]["drc"] == "available"
        assert not any(r.get("entity") == "SMPS_STAGE" for r in res_default["diagnostics"])

        res_no_drc = ee_audit_routes.collect_unified_diagnostics(con, drc_provider=None)
        assert res_no_drc["coverage"]["drc"] == "unavailable"
    finally:
        con.close()
