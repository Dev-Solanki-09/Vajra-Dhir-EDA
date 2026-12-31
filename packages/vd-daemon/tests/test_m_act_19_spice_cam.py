"""Phase 5 (M-ACT-19) verification: Parasitic-coupled spice_compiler and CAM-to-netlist parity."""

from __future__ import annotations

import pathlib
import sqlite3
import sys
import tempfile

SRC_DIR = pathlib.Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cam_parity import verify_cam_netlist_parity  # noqa: E402
from db_queries import apply_hwir_migrations  # noqa: E402
from spice_compiler import compile_hwir_to_spice  # noqa: E402


def _seed_board_with_copper() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    apply_hwir_migrations(con)
    cur = con.cursor()
    cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
    cur.execute(
        """
        INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate,
            target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc)
        VALUES ('proj-1', 'phase5-test', 'pcb', 'PRIVATE_CLOUD_OK', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK',
            'jlcpcb_4l_7628', '{}', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    cur.execute(
        """
        INSERT INTO boards (id, project_id, name, board_kind, outline_polygon_nm, thickness_nm,
            layer_count, provenance, locked, rev_lamport, deleted)
        VALUES ('brd-1', 'proj-1', 'main', 'rigid_pcb', '[]', 1600000, 4, 'human', 0, 1, 0)
        """
    )
    cur.execute(
        """
        INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm,
            via_drill_nm, via_diameter_nm, working_voltage_v, provenance)
        VALUES ('nc1', 'brd-1', 'PWR', 250000, 150000, 150000, 300000, 600000, 5.0, 'human')
        """
    )
    cur.execute(
        "INSERT INTO nets (id, board_id, net_class_id, name, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport, deleted) "
        "VALUES ('net-vin', 'brd-1', 'nc1', 'VIN_5V', 'power_rail', 5.0, 0, 'human', 0, 1, 0)"
    )
    cur.execute(
        "INSERT INTO nets (id, board_id, net_class_id, name, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport, deleted) "
        "VALUES ('net-gnd', 'brd-1', 'nc1', 'GND', 'gnd_ref', 0.0, 0, 'human', 0, 1, 0)"
    )
    cur.execute(
        "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, symbol_ref, footprint_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport, deleted) "
        "VALUES ('cmp-r1', 'brd-1', 'R1', '1k', 'RC0603', '0603', 'Device:R', 'R_0603', 'passive', 10000000, 10000000, 0, 'top', 2000000, 1000000, '{}', 'human', 0, 1, 0)"
    )
    cur.execute(
        "INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES ('pin-1', 'cmp-r1', '1', '1', 'passive')"
    )
    cur.execute(
        "INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES ('pin-2', 'cmp-r1', '2', '2', 'passive')"
    )
    cur.execute(
        "INSERT INTO pin_net_bindings (id, pin_id, net_id, provenance, locked, rev_lamport, deleted) VALUES ('pnb-1', 'pin-1', 'net-vin', 'human', 0, 1, 0)"
    )
    cur.execute(
        "INSERT INTO pin_net_bindings (id, pin_id, net_id, provenance, locked, rev_lamport, deleted) VALUES ('pnb-2', 'pin-2', 'net-gnd', 'human', 0, 1, 0)"
    )
    # 20 mm trace, 0.25 mm wide on VIN_5V
    cur.execute(
        "INSERT INTO traces (id, board_id, net_id, layer_name, width_nm, x1_nm, y1_nm, x2_nm, y2_nm, provenance, locked, rev_lamport, deleted) "
        "VALUES ('tr-1', 'brd-1', 'net-vin', 'F.Cu', 250000, 10000000, 10000000, 30000000, 10000000, 'human', 0, 1, 0)"
    )
    # 0.3 mm drill via on VIN_5V
    cur.execute(
        "INSERT INTO vias (id, board_id, net_id, x_nm, y_nm, drill_nm, diameter_nm, start_layer, end_layer, provenance, locked, rev_lamport, deleted) "
        "VALUES ('via-1', 'brd-1', 'net-vin', 30000000, 10000000, 300000, 600000, 'F.Cu', 'B.Cu', 'human', 0, 1, 0)"
    )
    cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
    con.commit()
    return con


def test_spice_compiler_extracts_and_couples_copper_parasitics() -> None:
    con = _seed_board_with_copper()
    res = compile_hwir_to_spice(con, mode="tran", inject_parasitic_elements=True)

    assert res["parasitic_extraction_included"] is True
    assert "vin_5v" in res["parasitic_summary"]
    p = res["parasitic_summary"]["vin_5v"]
    assert p["trace_count"] == 1
    assert p["via_count"] == 1
    assert p["length_mm"] == 20.0
    assert 0.01 < p["r_ohm"] < 0.2  # 20mm x 0.25mm 1oz Cu ~ 0.0384 ohm
    assert p["l_nh"] > 1.0
    assert "PARASITIC_COUPLED_RL" in res["netlist"]
    assert "R_par_vin_5v vin_5v vin_5v_par_mid" in res["netlist"]
    assert "L_par_vin_5v vin_5v_par_mid vin_5v_par" in res["netlist"]


def test_cam_netlist_parity_matches_and_catches_drift() -> None:
    con = _seed_board_with_copper()
    gerber_ok = (
        "%FSLAX46Y46*%\n"
        "%MOMM*%\n"
        "%ADD10C,0.250000*%\n"
        "D10*\n"
        "X10000000Y10000000D02*\n"
        "X30000000Y10000000D01*\n"
        "M02*\n"
    )
    drill_ok = (
        "M48\n"
        "METRIC\n"
        "T01C0.300\n"
        "%\n"
        "T01\n"
        "X30.000Y10.000\n"
        "M30\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        tp = pathlib.Path(tmp)
        g_path = tp / "F_Cu.gbr"
        d_path = tp / "drill.drl"
        g_path.write_text(gerber_ok, encoding="utf-8")
        d_path.write_text(drill_ok, encoding="utf-8")

        ok_res = verify_cam_netlist_parity(con, gerber_files=[g_path], drill_files=[d_path])
        assert ok_res["passed"] is True
        assert ok_res["checked_traces"] == 1
        assert ok_res["checked_vias"] == 1
        assert ok_res["missing_traces"] == []
        assert ok_res["missing_vias"] == []
        assert ok_res["orphan_drills"] == []

        # Shift drill by 1 mm -> must fail closed with missing via & orphan drill
        d_path.write_text(drill_ok.replace("X30.000Y10.000", "X31.000Y10.000"), encoding="utf-8")
        bad_res = verify_cam_netlist_parity(con, gerber_files=[g_path], drill_files=[d_path])
        assert bad_res["passed"] is False
        assert bad_res["missing_vias"] == ["via-1"]
        assert len(bad_res["orphan_drills"]) == 1
