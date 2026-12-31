#!/usr/bin/env python3
"""
S3.03 strict integration test for scripts/build_vault.py and services/vd-host/vault.py.
Builds a REAL DuckDB vault from official KiCad 10.0.8 .kicad_sym/.kicad_mod libraries,
asserts >=2,000 parts & >=25,000 pins, concurrent read_only=True safety, exact i64 nm
coordinates, write-blocking, and planted MCU PIN_PARITY_MISMATCH rejection.
"""

from __future__ import annotations

import concurrent.futures
import importlib.util
import pathlib
import sys
import tempfile

import duckdb
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


build_vault_mod = _load("vd_build_vault", "scripts/build_vault.py")
vault_mod = _load("vd_vault_reader", "services/vd-host/vault.py")


def test_real_kicad_vault_thresholds_ro_concurrency_and_pin_parity() -> None:
    with tempfile.TemporaryDirectory(prefix="vd_vault_") as td:
        db_path = pathlib.Path(td) / "parts.duckdb"
        stats = build_vault_mod.build_vault(
            db_path,
            min_parts=2000,
            min_pins=25000,
            lib_names=[
                "Device",
                "Connector_Generic",
                "Regulator_Linear",
                "Regulator_Switching",
                "MCU_ST_STM32F4",
                "MCU_ST_STM32G4",
                "MCU_ST_STM32F1",
                "MCU_ST_STM32F0",
                "Interface_UART",
                "Interface_USB",
                "Interface_CAN_LIN",
                "Memory_Flash",
                "Sensor_Temperature",
                "Sensor_Motion",
                "Amplifier_Operational",
                "Logic_74xx",
                "Transistor_FET",
                "Diode",
            ],
        )

        assert stats["parts"] >= 2000, f"expected >=2000 real parts, got {stats}"
        assert stats["pins"] >= 25000, f"expected >=25000 real pins, got {stats}"
        assert stats["footprints"] > 0
        assert stats["pads"] > 0
        assert stats["derating_curves"] > 0

        # 1. Verify read_only=True blocks writes
        with vault_mod.VaultReader(db_path) as vr:
            ro_stats = vr.stats()
            assert ro_stats["parts"] == stats["parts"]
            assert ro_stats["pins"] == stats["pins"]
            with pytest.raises(duckdb.InvalidInputException):
                vr._con.execute("DELETE FROM vault_parts")

            # 2. Verify exact integer nm geometry on real pins and pads
            hits = vr.search_parts("STM32", limit=5)
            assert len(hits) >= 1, "expected official KiCad STM32 parts in vault"
            sample_pins = vr.get_symbol_pins(hits[0]["symbol_lib_id"])
            assert len(sample_pins) >= 16
            for p in sample_pins:
                assert type(p["x_nm"]) is int
                assert type(p["y_nm"]) is int
                assert type(p["rot_mdeg"]) is int
                assert 0 <= p["rot_mdeg"] < 360_000

            # 3. Verify pin parity passes on real matched symbol/footprint & fails closed on planted pin swap
            pair = vr.find_symbol_with_matching_footprint(min_pins=4)
            assert pair is not None, "expected at least one matched official symbol/footprint pair"
            sym_id, fp_id = pair
            ok = vr.verify_pin_parity(sym_id, fp_id)
            assert ok["ok"] is True
            assert ok["pin_count"] >= 4

            sym_pins = vr.get_symbol_pins(sym_id)
            swapped = {sym_pins[0]["pin_number"]: "PLANTED_WRONG_PIN_NAME"}
            with pytest.raises(vault_mod.VaultError, match="PIN_PARITY_MISMATCH"):
                vr.verify_pin_parity(sym_id, fp_id, expected_pin_names=swapped)

            with pytest.raises(vault_mod.VaultError, match="PIN_PARITY_MISMATCH"):
                vr.verify_pin_parity(sym_id, "NonExistent:FP_999")

        # 4. Concurrent read_only=True readers must succeed with zero lock contention
        def _read_worker(_: int) -> int:
            with vault_mod.VaultReader(db_path) as r:
                return r.stats()["pins"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            counts = list(pool.map(_read_worker, range(8)))
        assert counts == [stats["pins"]] * 8


def test_build_vault_fails_closed_below_threshold() -> None:
    with tempfile.TemporaryDirectory(prefix="vd_vault_tiny_") as td:
        tmp = pathlib.Path(td)
        sym_dir = tmp / "symbols"
        fp_dir = tmp / "footprints"
        sym_dir.mkdir()
        fp_dir.mkdir()
        (sym_dir / "Tiny.kicad_sym").write_text(
            '(kicad_symbol_lib (version 20231120) (symbol "R_ONE" '
            '(property "Footprint" "Tiny:FP1") '
            '(symbol "R_ONE_1_1" '
            '(pin passive line (at 0 0 0) (length 2.54) (name "A") (number "1")) '
            '(pin passive line (at 0 5.08 180) (length 2.54) (name "B") (number "2")))))',
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="VAULT_THRESHOLD_FAILED"):
            build_vault_mod.build_vault(
                tmp / "parts.duckdb",
                symbols_dir=sym_dir,
                footprints_dir=fp_dir,
                min_parts=2000,
                min_pins=25000,
            )
        assert not (tmp / "parts.duckdb").exists()
