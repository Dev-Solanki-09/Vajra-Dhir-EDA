"""Phase 6 (M-ACT-20) verification: Zero-hallucination DuckDB KG pin contract & Z3-verified board_pins.h sync."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
KG_SRC = ROOT / "packages" / "kg-brain" / "src"
FW_SRC = ROOT / "packages" / "compilers" / "firmware-sync" / "src"
for p in (KG_SRC, FW_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from catalog_store import open_kg_connection, verify_part_pin_contract  # noqa: E402
from sync_pins import generate_board_pins_h, validate_and_reverse_sync_board_pins  # noqa: E402


def test_kg_verify_part_pin_contract_fail_closed() -> None:
    con = open_kg_connection(":memory:", read_only=False)
    try:
        unknown = verify_part_pin_contract(con, "NONEXISTENT_PART_XYZ")
        assert unknown["ok"] is False
        assert unknown["error_code"] == "UNKNOWN_PART"

        # Seed a verified part with 2 pins
        con.execute(
            """
            INSERT INTO kg_parts (lcsc_id, mpn, manufacturer, category, description, package,
                symbol_ref, footprint_ref, v_max, i_max_a, price_usd, feeder_type, stock_qty)
            VALUES ('C999001', 'VD_REG_3V3', 'VajraTest', 'PMIC', 'Test 3.3V LDO', 'SOT-23-5',
                'Device:LDO', 'Package_TO_SOT_SMD:SOT-23-5', 5.5, 0.5, 0.25, 'basic', 1000)
            """
        )
        con.execute(
            "INSERT INTO kg_pins (mpn, pin_num, pin_name, electrical_type, v_max, tol_3v3_only) VALUES ('VD_REG_3V3', '1', 'VIN', 'power_in', 5.5, FALSE)"
        )
        con.execute(
            "INSERT INTO kg_pins (mpn, pin_num, pin_name, electrical_type, v_max, tol_3v3_only) VALUES ('VD_REG_3V3', '2', 'GND', 'power_in', 0.0, FALSE)"
        )

        ok_res = verify_part_pin_contract(
            con,
            "VD_REG_3V3",
            expected_pins=[{"pin": "1", "name": "VIN"}, {"pin": "2", "name": "GND"}],
        )
        assert ok_res["ok"] is True
        assert ok_res["pin_count"] == 2

        bad_res = verify_part_pin_contract(
            con,
            "VD_REG_3V3",
            expected_pins=[{"pin": "1", "name": "SW_OUT"}],
        )
        assert bad_res["ok"] is False
        assert bad_res["error_code"] == "PIN_CONTRACT_MISMATCH"
    finally:
        con.close()


def test_bidirectional_board_pins_h_z3_verification() -> None:
    pad_candidates = [
        {"pad_id": "PA9", "pin_num": 9, "signal": "UART_TX", "alt_fn": "AF7", "electrical_type": "IO"},
        {"pad_id": "PA10", "pin_num": 10, "signal": "UART_RX", "alt_fn": "AF7", "electrical_type": "IO"},
        {"pad_id": "PA9", "pin_num": 9, "signal": "UART_RX", "alt_fn": "AF7", "electrical_type": "IO"},
    ]
    header_ok = generate_board_pins_h(
        [
            {"signal_name": "UART_TX", "pin_number": 9, "port": "GPIOA"},
            {"signal_name": "UART_RX", "pin_number": 10, "port": "GPIOA"},
        ]
    )
    res_ok = validate_and_reverse_sync_board_pins(header_ok, pad_candidates)
    assert res_ok["ok"] is True
    assert res_ok["pin_map"] == {"UART_TX": 9, "UART_RX": 10}

    # Conflicting assignment: both signals mapped to pin 9 (PA9) -> Z3 UNSAT
    header_conflict = "#define PIN_UART_TX (9U)\n#define PIN_UART_RX (9U)\n"
    res_unsat = validate_and_reverse_sync_board_pins(header_conflict, pad_candidates)
    assert res_unsat["ok"] is False
    assert res_unsat["error_code"] == "PINMUX_UNSAT"

    # Locked signal mutation -> fail closed
    res_locked = validate_and_reverse_sync_board_pins(
        header_ok,
        pad_candidates,
        locked_assignments={"UART_TX": 11},
    )
    assert res_locked["ok"] is False
    assert res_locked["error_code"] == "LOCKED_SIGNAL_MUTATION"
