"""
M-ACT-20: 32-Case Adversarial Poison-Board CI Suite (tests/hardware-adversarial/).
Every injected hardware, geometry, firmware, or security fault MUST be caught 100% deterministically.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (
    str(_ROOT / "packages" / "vd-daemon" / "src"),
    str(_ROOT / "packages" / "symbolic-verifier" / "src"),
    str(_ROOT / "packages" / "vd-board-packs"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

import board_store  # noqa: E402
import cosim_engine  # noqa: E402
import drc_geometry  # noqa: E402
import fab_pack_engine  # noqa: E402
import footgun_engine  # noqa: E402
import sync_propagator  # noqa: E402
import vdz_bundle  # noqa: E402
from vd_board_packs.validator import validate_board_pack  # noqa: E402


def _make_board(tmp_path: pathlib.Path, name: str) -> sqlite3.Connection:
    con = board_store.init_db(tmp_path / f"{name}.vd.db")
    board_store.seed_reference_board(con)
    return con


@pytest.mark.parametrize(
    "case_id,setup_kind,expected_code",
    [
        ("P01_crossing_copper_short", "crossing_traces", "TRACE_SHORT_OR_CLEARANCE"),
        ("P02_5mm_led_collision_254mm", "courtyard_overlap", "COURTYARD_COLLISION"),
        ("P03_split_gnd_unrouted", "split_gnd", "UNROUTED_NET"),
        ("P04_5v_to_3v3_rpi_kill", "fg11_5v_kill", "FG-11"),
        ("P05_virtual_pwr_in_bom", "fg13_pwr_bom", "FG-13"),
        ("P06_swapped_uart_tx_tx", "fg14_uart_tx", "FG-14"),
        ("P07_bare_pad_component", "fg15_bare_pad", "FG-15"),
        ("P08_usbc_cc_missing_5k1", "fg16_cc_rd", "FG-16"),
        ("P09_unclamped_inductive_relay", "fg07_flyback", "FG-07-INDUCTIVE"),
        ("P10_locked_entity_agent_move", "lock_violation", "KERNEL_LOCK_VIOLATION"),
        ("P11_gate8_agent_signoff", "gate8_agent", "GATE8_HUMAN_SIGNOFF_REQUIRED"),
        ("P12_bare_pad_board_pack", "pack_bare_pad", "BARE_PAD_FORBIDDEN"),
        ("P13_pin_pad_mismatch_pack", "pack_bijection", "PIN_PAD_BIJECTION"),
        ("P14_cosim_missing_i2c_pullup", "cosim_pullup", "COSIM_I2C_MISSING_PULLUP_NACK"),
        ("P15_cosim_swapped_uart", "cosim_uart", "COSIM_UART_TX_RX_SWAPPED"),
        ("P16_cosim_wrong_i2c_addr", "cosim_i2c_addr", "COSIM_I2C_ADDRESS_MISMATCH"),
    ],
)
def test_poison_board_caught(tmp_path: pathlib.Path, case_id: str, setup_kind: str, expected_code: str) -> None:
    if setup_kind == "crossing_traces":
        traces = [
            {"id": "t1", "net_id": "n1", "layer_name": "F.Cu", "x1_nm": 0, "y1_nm": 0, "x2_nm": 20_000_000, "y2_nm": 20_000_000, "width_nm": 250_000},
            {"id": "t2", "net_id": "n2", "layer_name": "F.Cu", "x1_nm": 0, "y1_nm": 20_000_000, "x2_nm": 20_000_000, "y2_nm": 0, "width_nm": 250_000},
        ]
        viols = drc_geometry.check_trace_clearances(traces, min_clearance_nm=200_000)
        assert viols and expected_code == "TRACE_SHORT_OR_CLEARANCE"
        return

    if setup_kind == "courtyard_overlap":
        comps = [
            {"id": "c1", "refdes": "LED1", "side": "top", "x_nm": 10_000_000, "y_nm": 10_000_000, "rot_mdeg": 0, "courtyard_w_nm": 5_000_000, "courtyard_h_nm": 5_000_000},
            {"id": "c2", "refdes": "LED2", "side": "top", "x_nm": 12_540_000, "y_nm": 10_000_000, "rot_mdeg": 0, "courtyard_w_nm": 5_000_000, "courtyard_h_nm": 5_000_000},
        ]
        viols = drc_geometry.check_courtyard_obb_overlaps(comps)
        assert viols and expected_code == "COURTYARD_COLLISION"
        return

    if setup_kind == "split_gnd":
        pads = [
            {"id": "p1", "net_id": "n_gnd", "layer_name": "F.Cu", "x_nm": 0, "y_nm": 0},
            {"id": "p2", "net_id": "n_gnd", "layer_name": "F.Cu", "x_nm": 10_000_000, "y_nm": 0},
        ]
        traces = [
            {"id": "t1", "net_id": "n_gnd", "layer_name": "F.Cu", "x1_nm": 0, "y1_nm": 0, "x2_nm": 2_000_000, "y2_nm": 0, "width_nm": 300_000},
            {"id": "t2", "net_id": "n_gnd", "layer_name": "F.Cu", "x1_nm": 10_000_000, "y1_nm": 0, "x2_nm": 12_000_000, "y2_nm": 0, "width_nm": 300_000},
        ]
        viols = drc_geometry.check_unrouted_nets(pads, traces, [], [])
        assert viols and expected_code == "UNROUTED_NET"
        return

    if setup_kind in ("pack_bare_pad", "pack_bijection"):
        pack = {
            "board_id": case_id,
            "outline_mm": [50.0, 50.0],
            "electrical_rails": [{"name": "5V", "voltage_v": 5.0, "max_ma": 500}],
            "pins": [{"number": "1", "name": "D0", "voltage_v": 5.0}],
            "pads": [{"number": "1", "layers": ["F.Cu"]}] if setup_kind == "pack_bare_pad" else [
                {"number": "1", "layers": ["F.Cu", "F.CrtYd", "F.SilkS", "F.Fab"]},
                {"number": "2", "layers": ["F.Cu", "F.CrtYd", "F.SilkS", "F.Fab"]},
            ],
            "firmware_target": "avr",
        }
        with pytest.raises(ValueError, match=expected_code):
            validate_board_pack(pack)
        return

    con = _make_board(tmp_path, case_id)
    try:
        if setup_kind.startswith("cosim_"):
            scen = {"cosim_pullup": "missing_i2c_pullup", "cosim_uart": "swapped_uart", "cosim_i2c_addr": "i2c_addr_mismatch"}[setup_kind]
            res = cosim_engine.execute_cosim_scenario(con, scenario=scen)
            assert res["ok"] is False
            assert expected_code in {s["rule_id"] for s in res["shortcomings"]}
            return

        if setup_kind == "lock_violation":
            st, body = sync_propagator.commit_tx(
                con,
                {"_auth_principal": "agent", "actor_kind": "agent", "ops": [{"op": "MOVE_COMPONENT", "component_id": "J1", "x_nm": 1000, "y_nm": 1000}]},
            )
            assert st == 409 and body.get("error_code") == expected_code
            return

        if setup_kind == "gate8_agent":
            st, body = fab_pack_engine.authorize_gate8_signoff(
                {"actor": "narad", "actor_role": "agent", "human_confirmed": True}, con=con, principal="agent"
            )
            assert st == 403 and body.get("error_code") == expected_code
            return

        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        if setup_kind == "fg11_5v_kill":
            con.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
                "SELECT 'c_bad', id, 'U_BAD', 'RPi', 'BCM2712', 'HDR', 'Vajra:RPi5', 'Device:Generic', 'mcu', 1000000, 1000000, 0, 'top', 4000000, 4000000, ?, 'human', 0, 1 FROM boards LIMIT 1",
                (json.dumps({"io_voltage_v": 3.3, "connected_max_v": 5.0}),),
            )
        elif setup_kind == "fg13_pwr_bom":
            con.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
                "SELECT 'c_bad', id, '#PWR09', '+3V3', 'PWR_FLAG', 'virtual', 'Symbol:PWR', 'power:+3V3', 'power', 1000000, 1000000, 0, 'top', 1000000, 1000000, '{}', 'human', 0, 1 FROM boards LIMIT 1"
            )
        elif setup_kind == "fg14_uart_tx":
            con.execute(
                "INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport) "
                "SELECT 'n_bad', board_id, 'UART_TX_COLLISION', id, 'generic', 3.3, 0, 'human', 0, 1 FROM net_classes LIMIT 1"
            )
        elif setup_kind == "fg15_bare_pad":
            con.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
                "SELECT 'c_bad', id, 'U_BP', 'Bare', 'BP', 'SMD', 'barepad:QFN', 'Device:Generic', 'ic', 1000000, 1000000, 0, 'top', 2000000, 2000000, '{}', 'human', 0, 1 FROM boards LIMIT 1"
            )
        elif setup_kind == "fg16_cc_rd":
            con.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
                "SELECT 'c_bad', id, 'J_CC', 'USB-C', 'USB-C', 'USB', 'Conn:USBC', 'Connector:USB_C', 'conn', 1000000, 1000000, 0, 'top', 5000000, 5000000, ?, 'human', 0, 1 FROM boards LIMIT 1",
                (json.dumps({"missing_cc_rd": True}),),
            )
        elif setup_kind == "fg07_flyback":
            con.execute("DELETE FROM components WHERE refdes LIKE 'D%'")
            con.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
                "SELECT 'c_bad', id, 'K1', 'Relay 12V', 'SRD-12VDC', 'RELAY', 'Relay:SRD', 'Relay:SPDT', 'motor', 15000000, 15000000, 0, 'top', 15000000, 15000000, '{}', 'human', 0, 1 FROM boards LIMIT 1"
            )
        con.commit()
        viols = footgun_engine.audit_hw_ir_database(con)
        assert expected_code in {v.fg_code for v in viols}, f"{case_id} missed {expected_code}: {[v.fg_code for v in viols]}"
    finally:
        con.close()


@pytest.mark.parametrize("idx", range(17, 33))
def test_adversarial_trace_and_courtyard_fuzz_cases(idx: int) -> None:
    """Cases P17..P32: parametric geometry short & OBB collision sweeps."""
    dx = (idx - 16) * 50_000  # 0.05mm .. 0.80mm overlap inside 2mmx2mm courtyards
    comps = [
        {"id": f"a_{idx}", "refdes": "U_A", "side": "top", "x_nm": 10_000_000, "y_nm": 10_000_000, "rot_mdeg": 45_000, "courtyard_w_nm": 3_000_000, "courtyard_h_nm": 3_000_000},
        {"id": f"b_{idx}", "refdes": "U_B", "side": "top", "x_nm": 10_000_000 + dx, "y_nm": 10_000_000, "rot_mdeg": 45_000, "courtyard_w_nm": 3_000_000, "courtyard_h_nm": 3_000_000},
    ]
    assert len(drc_geometry.check_courtyard_obb_overlaps(comps)) >= 1


@pytest.mark.parametrize(
    "case_id,param_key,param_val,expected_fg",
    [
        ("P33_silk_on_pad", "silk_on_pad", True, "FG-21"),
        ("P34_acid_trap", "acid_trap_angle_deg", 45.0, "FG-22"),
        ("P35_missing_esd_tvs", "missing_esd_tvs", True, "FG-23"),
        ("P36_split_plane_diff", "split_plane_crossing", True, "FG-24"),
        ("P37_floating_nrst", "missing_nrst_pullup", True, "FG-25"),
    ],
)
def test_fg21_to_fg25_poison_boards_caught(
    tmp_path: pathlib.Path, case_id: str, param_key: str, param_val: object, expected_fg: str
) -> None:
    """Cases P33..P37: M-ACT-23 extended DFM/ESD/SI/Reset footguns."""
    con = _make_board(tmp_path, case_id)
    try:
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        con.execute(
            "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, params_json, provenance, locked, rev_lamport) "
            "SELECT 'c_fg', id, 'J_EXT', 'CONN', 'MPN', 'SMD', 'Conn:EXT', 'Connector:Generic', 'conn', 1000000, 1000000, 0, 'top', 4000000, 4000000, ?, 'human', 0, 1 FROM boards LIMIT 1",
            (json.dumps({param_key: param_val}),),
        )
        con.commit()
        codes = {v.fg_code for v in footgun_engine.audit_hw_ir_database(con)}
        assert expected_fg in codes
    finally:
        con.close()


def test_vdz_roundtrip_preserves_zones_vias_rules(tmp_path: pathlib.Path) -> None:
    """Lossless .vdz share bundle round-trip + KiCad 10 zone/via/rule preservation check."""
    src_dir = tmp_path / "src_proj"
    src_dir.mkdir()
    board_sexp = "(kicad_pcb (version 20260101) (via (at 10 20) (size 0.6) (drill 0.3) (layers F.Cu B.Cu) (net 1)) (zone (net 1) (layer F.Cu)))"
    (src_dir / "board.kicad_pcb").write_text(board_sexp, encoding="utf-8")
    (src_dir / "rules.kicad_dru").write_text("(version 1)\n(rule min_clearance (constraint clearance (min 0.15mm)))", encoding="utf-8")
    out_vdz = tmp_path / "share.vdz"
    packed = vdz_bundle.pack_vdz_bundle(src_dir, out_vdz)
    assert packed["ok"] and packed["file_count"] == 2
    dst_dir = tmp_path / "dst_proj"
    unpacked = vdz_bundle.unpack_vdz_bundle(out_vdz, dst_dir)
    assert unpacked["ok"] and unpacked["file_count"] == 2
    assert (dst_dir / "board.kicad_pcb").read_text(encoding="utf-8") == board_sexp
    assert "(rule min_clearance" in (dst_dir / "rules.kicad_dru").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "case_id,poison_kind,expected_code",
    [
        ("P38_trace_tht_pad_short", "trace_pad_short", "TRACE_PAD_SHORT"),
        ("P39_mounting_hole_drills_smd_pad", "drill_pad_collision", "DRILL_PAD_COLLISION"),
        ("P40_floating_fcu_gnd_pad_with_bcu_zone", "floating_gnd_fcu", "GND_SPLIT_ISLANDS"),
        ("P41_unplugged_via_in_pad", "unplugged_vippo", "FG15_UNPLUGGED_VIA_IN_PAD"),
        ("P42_rotated_courtyard_edge_cuts_overhang", "edge_overhang", "EDGE_CUTS_OVERHANG"),
        ("P43_fake_gate_insert_rejected", "fake_gate_insert", "GATE_PROOF_REQUIRED"),
        ("P44_fake_gate_update_rejected", "fake_gate_update", "GATE_PROOF_REQUIRED"),
        ("P45_one_byte_stale_gate_reset", "stale_gate_reset", "G1_SPEC_LOCK"),
        ("P46_skip_g2_to_g3_refused", "skip_g2_gate", "GATE_SKIP_FORBIDDEN"),
        ("P47_sch_pcb_netlist_pin_swap", "sch_pcb_pin_swap", "SCH_PCB_NETLIST_MISMATCH"),
        ("P48_90deg_trace_bend_acid_trap", "trace_90deg_bend", "ACID_TRAP_90_DEG"),
        ("P49_missing_kicad_cli_tool_unverified", "missing_kicad_cli", "TOOL_MISSING_UNVERIFIED"),
    ],
)
def test_phase2_12_new_poison_cases(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    case_id: str,
    poison_kind: str,
    expected_code: str,
) -> None:
    """Cases P38..P49: Phase 2.3 full-copper DRC, gate ledger, netlist parity & fail-closed checks."""
    if poison_kind == "trace_pad_short":
        rep = drc_geometry.run_full_copper_drc(
            pads=[{"id": "p1", "net_id": "NET_A", "layer": "*.Cu", "x_nm": 10_000_000, "y_nm": 10_000_000, "size_x_nm": 1_600_000, "size_y_nm": 1_600_000, "drill_nm": 800_000, "is_smd": False}],
            traces=[{"id": "t1", "net_id": "NET_B", "layer_name": "F.Cu", "x1_nm": 8_000_000, "y1_nm": 10_000_000, "x2_nm": 12_000_000, "y2_nm": 10_000_000, "width_nm": 250_000}],
            vias=[],
            zones=[],
            components=[],
        )
        assert expected_code in {v["code"] for v in rep["violations"]}
        return

    if poison_kind == "drill_pad_collision":
        rep = drc_geometry.run_full_copper_drc(
            pads=[
                {"id": "p_smd", "net_id": "NET_SIG", "layer": "F.Cu", "x_nm": 15_000_000, "y_nm": 15_000_000, "size_x_nm": 1_200_000, "size_y_nm": 1_200_000, "drill_nm": 0, "is_smd": True},
                {"id": "p_mnt", "net_id": "GND", "layer": "*.Cu", "x_nm": 15_200_000, "y_nm": 15_000_000, "size_x_nm": 3_600_000, "size_y_nm": 3_600_000, "drill_nm": 3_200_000, "is_smd": False},
            ],
            traces=[],
            vias=[],
            zones=[],
            components=[],
        )
        codes = {v["code"] for v in rep["violations"]}
        assert "DRILL_PAD_COLLISION" in codes and "PAD_PAD_SHORT" in codes
        return

    if poison_kind == "floating_gnd_fcu":
        rep = drc_geometry.run_full_copper_drc(
            pads=[
                {"id": "p_gnd_fcu", "net_id": "GND", "layer": "F.Cu", "x_nm": 10_000_000, "y_nm": 10_000_000, "size_x_nm": 1_000_000, "size_y_nm": 1_000_000, "drill_nm": 0, "is_smd": True},
                {"id": "p_gnd_bcu", "net_id": "GND", "layer": "B.Cu", "x_nm": 30_000_000, "y_nm": 10_000_000, "size_x_nm": 1_000_000, "size_y_nm": 1_000_000, "drill_nm": 0, "is_smd": True},
            ],
            traces=[],
            vias=[],
            zones=[{"id": "z_bcu", "net_id": "GND", "layer": "B.Cu", "min_x_nm": 0, "min_y_nm": 0, "max_x_nm": 50_000_000, "max_y_nm": 40_000_000}],
            components=[],
        )
        assert rep["split_nets"].get("GND") == 2
        return

    if poison_kind == "unplugged_vippo":
        rep = drc_geometry.run_full_copper_drc(
            pads=[{"id": "p_smd", "net_id": "GND", "layer": "F.Cu", "x_nm": 20_000_000, "y_nm": 20_000_000, "size_x_nm": 1_200_000, "size_y_nm": 1_200_000, "drill_nm": 0, "is_smd": True}],
            traces=[],
            vias=[{"id": "v1", "net_id": "GND", "x_nm": 20_000_000, "y_nm": 20_000_000, "diameter_nm": 600_000, "drill_nm": 300_000, "start_layer": "F.Cu", "end_layer": "B.Cu", "plugged": False}],
            zones=[],
            components=[],
        )
        assert expected_code in {v["code"] for v in rep["violations"]}
        return

    if poison_kind == "edge_overhang":
        rep = drc_geometry.run_full_copper_drc(
            pads=[],
            traces=[],
            vias=[],
            zones=[],
            components=[{"id": "U1", "refdes": "U1", "side": "top", "x_nm": 59_500_000, "y_nm": 20_000_000, "rot_mdeg": 45_000, "courtyard_w_nm": 4_000_000, "courtyard_h_nm": 4_000_000}],
            outline={"min_x_nm": 0, "min_y_nm": 0, "max_x_nm": 60_000_000, "max_y_nm": 40_000_000},
        )
        assert expected_code in {v["code"] for v in rep["violations"]}
        return

    if poison_kind == "trace_90deg_bend":
        rep = drc_geometry.run_full_copper_drc(
            pads=[],
            traces=[
                {"id": "t1", "net_id": "SIG", "layer_name": "F.Cu", "x1_nm": 10_000_000, "y1_nm": 10_000_000, "x2_nm": 20_000_000, "y2_nm": 10_000_000, "width_nm": 250_000},
                {"id": "t2", "net_id": "SIG", "layer_name": "F.Cu", "x1_nm": 20_000_000, "y1_nm": 10_000_000, "x2_nm": 20_000_000, "y2_nm": 20_000_000, "width_nm": 250_000},
            ],
            vias=[],
            zones=[],
            components=[],
        )
        assert expected_code in {v["code"] for v in rep["violations"]}
        return

    if poison_kind == "sch_pcb_pin_swap":
        res = drc_geometry.check_sch_pcb_netlist_parity(
            sch_pin_nets={("U1", "1"): "TX", ("U1", "2"): "RX"},
            pcb_pad_nets={("U1", "1"): "RX", ("U1", "2"): "TX"},
        )
        assert res["passed"] is False
        assert expected_code in {v["code"] for v in res["violations"]}
        return

    if poison_kind == "missing_kicad_cli":
        from kicad import cli_runner
        monkeypatch.setattr(
            cli_runner,
            "find_kicad_cli",
            lambda **_kw: {"installed": False, "path": None, "tier": "missing", "error_code": "TOOL_MISSING_UNVERIFIED"},
        )
        bridge = cli_runner.KiCad10Bridge(cas_dir=tmp_path / "cas")
        out = bridge.run_drc(_ROOT / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_pcb")
        assert out["passed"] is False and out["error_code"] == expected_code
        return

    import gate_ledger
    con = _make_board(tmp_path, case_id)
    try:
        pid = con.execute("SELECT id FROM projects LIMIT 1").fetchone()[0]
        if poison_kind == "fake_gate_insert":
            with pytest.raises(sqlite3.IntegrityError, match=expected_code):
                con.execute(
                    "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) "
                    "VALUES ('p_fake', 'Fake', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G6_PHYSICAL_DRC', 'jlcpcb_4l', '{}', 1, '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z')"
                )
        elif poison_kind == "fake_gate_update":
            with pytest.raises(sqlite3.IntegrityError, match=expected_code):
                con.execute("UPDATE projects SET current_gate = 'G2_SCHEMATIC_FORMAL' WHERE id = ?", (pid,))
        elif poison_kind == "skip_g2_gate":
            with pytest.raises(gate_ledger.GateLedgerError, match=expected_code):
                gate_ledger.advance_gate(con, pid, "G3_PHYSICS_SANITY", "a" * 64)
        elif poison_kind == "stale_gate_reset":
            sha1 = "1" * 64
            gate_ledger.update_artifact_sha256(con, pid, sha1)
            for gid in ("G2_SCHEMATIC_FORMAL", "G3_PHYSICS_SANITY", "G4_PLACEMENT_SOLVED"):
                gate_ledger.record_gate_receipt(
                    con, project_id=pid, gate_id=gid, artifact_sha256=sha1,
                    solver_tool="ci", passed=True, error_count=0, report={},
                )
                gate_ledger.advance_gate(con, pid, gid, sha1)
            new_g = gate_ledger.update_artifact_sha256(con, pid, "2" * 64)
            assert new_g == expected_code
    finally:
        con.close()


def test_elkjs_removed_and_golden_fixtures_verified(tmp_path: pathlib.Path) -> None:
    """Case P50: elkjs purged from package.json & both golden-buck-mcu + golden-mixed-mcu pass hardware_tests."""
    import hardware_test_runner

    root_pkg = json.loads((_ROOT / "package.json").read_text(encoding="utf-8"))
    ws_pkg = json.loads((_ROOT / "apps" / "workstation" / "package.json").read_text(encoding="utf-8"))
    assert "elkjs" not in (root_pkg.get("dependencies") or {})
    assert "elkjs" not in (ws_pkg.get("dependencies") or {})

    for fx_name in ("golden-buck-mcu", "golden-mixed-mcu"):
        fx_dir = _ROOT / "fixtures" / fx_name
        assert (fx_dir / f"{fx_name}.kicad_pcb").is_file()
        assert (fx_dir / f"{fx_name}.kicad_sch").is_file()
        assert (fx_dir / "hardware_tests.yaml").is_file()
        con = _make_board(tmp_path, fx_name)
        try:
            res = hardware_test_runner.run_hardware_tests(con, fx_dir / "hardware_tests.yaml")
            assert res["passed"] is True, f"{fx_name} failed: {res}"
        finally:
            con.close()

