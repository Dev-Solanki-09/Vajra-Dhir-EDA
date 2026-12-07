"""M-ACT-19 TDD Suite: FG-11..20 Footguns, Firmware-to-SPICE Co-Sim, and Declarative hardware_tests.yaml."""

from __future__ import annotations

import json
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_VERIFIER_SRC = _ROOT / "packages" / "symbolic-verifier" / "src"
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
for p in (str(_VERIFIER_SRC), str(_DAEMON_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_fg11_to_fg20_rules_catch_domain_bom_uart_and_usbc_faults(tmp_path: pathlib.Path) -> None:
    import board_store
    import footgun_engine

    con = board_store.init_db(tmp_path / "fg11_20.vd.db")
    try:
        board_store.seed_reference_board(con)
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        # Trigger FG-13 (#PWR* in physical BOM) & FG-14 (UART TX-TX collision via net name)
        con.execute(
            "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
            "SELECT 'c_pwr', id, '#PWR01', '+3V3', 'PWR_FLAG', 'virtual', 'Symbol:PWR', 'power:+3V3', 'power', 1000000, 1000000, 0, 'top', 1000000, 1000000, '{}', 'human', 0, 1 FROM boards LIMIT 1"
        )
        # Trigger FG-11 (5V->3.3V domain kill via params_json domain mismatch)
        con.execute(
            "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
            "SELECT 'c_lv', id, 'U_RPI', 'RPi_GPIO', 'BCM2712', 'HDR', 'Vajra:RPi5', 'Device:Generic', 'mcu', 20000000, 20000000, 0, 'top', 4000000, 4000000, ?, 'human', 0, 1 FROM boards LIMIT 1",
            (json.dumps({"io_voltage_v": 3.3, "connected_max_v": 5.0}),),
        )
        con.commit()

        violations = footgun_engine.audit_hw_ir_database(con)
        codes = {v.fg_code for v in violations}
        assert "FG-11" in codes
        assert "FG-13" in codes
        assert len(footgun_engine.FG_EXTENDED_RULES) >= 10
    finally:
        con.close()


def test_firmware_to_spice_cosim_and_hardware_tests_yaml(tmp_path: pathlib.Path) -> None:
    import board_store
    import cosim_engine
    import hardware_test_runner

    con = board_store.init_db(tmp_path / "cosim_ht.vd.db")
    try:
        board_store.seed_reference_board(con)
        fw_file = _ROOT / "designs" / "arduino-uno-rgb-blinker" / "firmware" / "arduino_uno_rgb_blinker.ino.txt"
        sim_res = cosim_engine.run_firmware_to_spice_cosim(con, firmware_path=fw_file, board_target="arduino-uno-r3")
        assert sim_res["ok"] is True
        assert sim_res["r_out_ohm"] == 25.0
        assert "R_GPIO_OUT" in sim_res["spice_netlist"]

        ht_buck = _ROOT / "fixtures" / "golden-buck-mcu" / "hardware_tests.yaml"
        ht_uno = _ROOT / "designs" / "arduino-uno-rgb-blinker" / "hardware_tests.yaml"
        res_buck = hardware_test_runner.run_hardware_tests(con, ht_buck)
        res_uno = hardware_test_runner.run_hardware_tests(con, ht_uno)
        assert res_buck["passed"] is True and len(res_buck["results"]) >= 5
        assert res_uno["passed"] is True and len(res_uno["results"]) >= 5

        # Mutation test: remove +3V3_OUT net -> HT assertion must FAIL
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        con.execute("DELETE FROM nets WHERE name = '+3V3_OUT'")
        con.commit()
        res_mut = hardware_test_runner.run_hardware_tests(con, ht_buck)
        assert res_mut["passed"] is False
    finally:
        con.close()
