# packages/symbolic-verifier/tests/test_z3_verifier.py
import os
import sys
import sqlite3

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from z3_pinmux import solve_pinmux_smt, verify_i2c_bus_addresses
from physics_derating import (
    calculate_mlcc_derated_capacitance,
    calculate_ipc2152_trace_temp_rise,
    calculate_ipc2221_trace_temp_rise,
    verify_component_derating
)
from footgun_engine import audit_hw_ir_database

def test_z3_pinmux_sat():
    signals = ["USART1_TX", "USART1_RX", "I2C1_SDA", "I2C1_SCL"]
    candidates = {
        "USART1_TX": ["PA9", "PB6"],
        "USART1_RX": ["PA10", "PB7"],
        "I2C1_SDA": ["PB7", "PB9"],
        "I2C1_SCL": ["PB6", "PB8"]
    }
    solution, unsat_core = solve_pinmux_smt(signals, candidates)
    assert solution is not None, f"Expected SAT, got UNSAT: {unsat_core}"
    assert len(solution) == 4
    # All pads must be distinct
    assigned_pads = list(solution.values())
    assert len(set(assigned_pads)) == 4
    for sig in signals:
        assert solution[sig] in candidates[sig]
    print("[PASS] Z3 SMT Pinmux SAT solved successfully.")

def test_z3_pinmux_unsat_core():
    # 2 signals competing for a single available pad -> MUST BE UNSAT with core
    signals = ["SIG_A", "SIG_B"]
    candidates = {
        "SIG_A": ["PA0"],
        "SIG_B": ["PA0"]
    }
    solution, unsat_core = solve_pinmux_smt(signals, candidates)
    assert solution is None, "Expected UNSAT for conflicting pads"
    assert len(unsat_core) > 0
    assert any("conflict_SIG_A_vs_SIG_B" in c for c in unsat_core)
    print(f"[PASS] Z3 SMT UNSAT core correctly identified: {unsat_core}")

def test_i2c_bus_verification():
    # Unique addresses
    valid_bus = {"U1_BME280": 0x76, "U2_EEPROM": 0x50, "U3_RTC": 0x68}
    ok, err = verify_i2c_bus_addresses(valid_bus)
    assert ok is True
    assert err is None

    # Address collision
    clash_bus = {"U1_BME280": 0x76, "U2_ANOTHER_BME": 0x76}
    ok, err = verify_i2c_bus_addresses(clash_bus)
    assert ok is False
    assert "I2C Address Collision" in err
    print("[PASS] I2C bus collision verification verified.")

def test_physics_derating_calculations():
    # MLCC DC-bias derating
    c_nom = 10.0 # 10uF
    c_eff = calculate_mlcc_derated_capacitance(c_nom, v_applied_v=12.0, v_rating_v=16.0, dielectric="X7R")
    assert c_eff < c_nom, "Capacitance must degrade under 75% rated voltage"
    assert c_eff > 2.0, "Capacitance should not completely vanish"
    
    # IPC-2152 universal-chart trace temperature rise vs IPC-2221 empirical formula
    # 2A through 0.25mm (250,000 nm) 1oz copper (35,000 nm)
    delta_t_2152 = calculate_ipc2152_trace_temp_rise(current_amps=2.0, width_nm=250000, thickness_nm=35000, is_external=True)
    delta_t_2221 = calculate_ipc2221_trace_temp_rise(current_amps=2.0, width_nm=250000, thickness_nm=35000, is_external=True)
    assert 0.0 < delta_t_2152 < 150.0
    assert 0.0 < delta_t_2221 < 200.0
    assert abs(delta_t_2152 - delta_t_2221) > 10.0, "IPC-2152 universal curve must not alias IPC-2221 k=0.048"
    
    # Derating check
    res = verify_component_derating(v_applied=12.0, v_rated=16.0, p_dissipated_w=0.1, p_rated_w=0.25, category="capacitor")
    assert res["passes_voltage_derating"] is False # 12/16 = 75% > 50% limit for capacitor
    assert res["passes_power_derating"] is True   # 0.1/0.25 = 40% <= 50% limit
    print("[PASS] Physics-based derating and IPC-2152 verified.")

def test_sqlite_footgun_checks():
    conn = sqlite3.connect(":memory:")
    with open("packages/hw-ir/schema/001_init.sql", "r", encoding="utf-8") as f:
        conn.executescript(f.read())
        
    # Insert dummy project & board
    conn.execute("""
        INSERT INTO projects (id, name, domain, target_fab_or_pdk, spec_contract_json, created_at_utc, updated_at_utc)
        VALUES ('018e0000-0000-7000-8000-000000000001', 'Test', 'pcb', 'jlcpcb', '{}', '2026-11-24T00:00:00Z', '2026-11-24T00:00:00Z')
    """)
    conn.execute("""
        INSERT INTO boards (id, project_id, name, board_kind, outline_polygon_nm, provenance, locked)
        VALUES ('018e0000-0000-7000-8000-000000000002', '018e0000-0000-7000-8000-000000000001', 'main', 'rigid_pcb', '[]', 'human', 0)
    """)
    conn.execute("""
        INSERT INTO components (id, board_id, refdes, value_str, package_name, footprint_ref, symbol_ref, provenance)
        VALUES ('018e0000-0000-7000-8000-000000000003', '018e0000-0000-7000-8000-000000000002', 'U1', 'MCU', 'QFN-32', 'pkg:QFN', 'sym:MCU', 'human')
    """)
    # Floating input pin on U1 + strapping pin without pull resistor
    conn.execute("""
        INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type, is_strapping_pin)
        VALUES ('018e0000-0000-7000-8000-000000000004', '018e0000-0000-7000-8000-000000000003', '1', 'EN', 'input', 0)
    """)
    conn.execute("""
        INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type, is_strapping_pin)
        VALUES ('018e0000-0000-7000-8000-000000000005', '018e0000-0000-7000-8000-000000000003', '2', 'BOOT0', 'input', 1)
    """)
    conn.execute("""
        INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, provenance)
        VALUES ('018e0000-0000-7000-8000-000000000010', '018e0000-0000-7000-8000-000000000002', 'HS_USB', 200000, 150000, 150000, 300000, 600000, 'human')
    """)
    conn.execute("""
        INSERT INTO nets (id, board_id, name, net_class_id, signal_role, is_high_speed, provenance)
        VALUES ('018e0000-0000-7000-8000-000000000011', '018e0000-0000-7000-8000-000000000002', 'USB_DP', '018e0000-0000-7000-8000-000000000010', 'diff_pos', 1, 'human')
    """)
    conn.execute("""
        INSERT INTO copper_zones (id, board_id, layer_name, zone_kind, polygon_nm_json, provenance)
        VALUES ('018e0000-0000-7000-8000-000000000012', '018e0000-0000-7000-8000-000000000002', 'In1.Cu', 'keepout_copper', '[[10000000,10000000],[20000000,10000000],[20000000,20000000],[10000000,20000000]]', 'human')
    """)
    conn.execute("""
        INSERT INTO traces (id, board_id, net_id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, provenance)
        VALUES ('018e0000-0000-7000-8000-000000000013', '018e0000-0000-7000-8000-000000000002', '018e0000-0000-7000-8000-000000000011', 'F.Cu', 5000000, 15000000, 25000000, 15000000, 200000, 'human')
    """)
    conn.execute("""
        INSERT INTO traces (id, board_id, net_id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, provenance)
        VALUES ('018e0000-0000-7000-8000-000000000014', '018e0000-0000-7000-8000-000000000002', '018e0000-0000-7000-8000-000000000011', 'F.Cu', 5000000, 5000000, 25000000, 5000000, 200000, 'human')
    """)

    violations = audit_hw_ir_database(conn)
    codes = {v.fg_code for v in violations}
    fg05_ids = {v.entity_id for v in violations if v.fg_code == "FG-05"}
    assert "FG-03" in codes, "FG-03 Floating CMOS Input pin must be flagged"
    assert fg05_ids == {"018e0000-0000-7000-8000-000000000013"}, f"Only crossing trace should trigger FG-05, got {fg05_ids}"
    assert "FG-08" in codes, "FG-08 Unstrapped BOOT0 pin must be flagged"
    print(f"[PASS] SQLite HW-IR Footgun Engine detected {len(violations)} violations ({sorted(codes)}).")

if __name__ == "__main__":
    test_z3_pinmux_sat()
    test_z3_pinmux_unsat_core()
    test_i2c_bus_verification()
    test_physics_derating_calculations()
    test_sqlite_footgun_checks()
    print("ALL SYMBOLIC-VERIFIER TESTS PASSED CLEANLY.")
