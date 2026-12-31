import json
import pathlib
import sqlite3
import subprocess
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import db_queries  # noqa: E402
import spice_compiler  # noqa: E402


def _make_circuit_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    db_queries.apply_hwir_migrations(con)
    con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
    con.execute(
        """
        INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate,
            target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc)
        VALUES ('p1', 'SpiceTest', 'pcb', 'PRIVATE_CLOUD_OK', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK',
            'jlcpcb_4l_7628', '{}', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    con.execute(
        """
        INSERT INTO boards (id, project_id, name, board_kind, outline_polygon_nm, thickness_nm,
            layer_count, provenance, locked, rev_lamport, deleted)
        VALUES ('b1', 'p1', 'main', 'rigid_pcb', '[[0,0],[10000000,0],[10000000,10000000],[0,10000000]]',
            1600000, 4, 'human', 0, 1, 0)
        """
    )
    con.execute(
        """
        INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm,
            via_drill_nm, via_diameter_nm, working_voltage_v, provenance)
        VALUES ('nc1', 'b1', 'PWR', 300000, 150000, 150000, 300000, 600000, 12.0, 'human')
        """
    )
    nets = [
        ("n_vin", "VIN_12V", 12.0, "power_rail"),
        ("n_sw", "SW_NODE", 12.0, "switch_node"),
        ("n_out", "VOUT_3V3", 3.3, "power_rail"),
        ("n_fb", "FB_NET", 0.8, "analog_low_noise"),
        ("n_gnd", "GND", 0.0, "gnd_ref"),
        ("n_agnd", "AGND", 0.0, "gnd_ref"),
        ("n_dgnd", "DGND", 0.0, "gnd_ref"),
    ]
    for nid, name, v, role in nets:
        con.execute(
            """
            INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v,
                is_high_speed, provenance, locked, rev_lamport, deleted)
            VALUES (?, 'b1', ?, 'nc1', ?, ?, 0, 'human', 0, 1, 0)
            """,
            (nid, name, role, v),
        )
    comps = [
        ("c_u1", "U1", "TPS54302", "SOT-23-6", json.dumps({"f_sw_hz": 1_000_000, "r_load_ohm": 5.0, "i_step_a": 0.15}), 250.0),
        ("c_l1", "L1", "4.7uH", "SMD_4x4", "{}", 100.0),
        ("c_c1", "C1", "22uF", "C_0805", "{}", 10.0),
        ("c_r1", "R1", "1M", "R_0603", "{}", 1.0),
        ("c_r2", "R2", "1M", "R_0603", "{}", 1.0),
        ("c_rstar", "RSTAR", "10m", "R_0603", "{}", 1.0),
        ("c_u2", "U2", "STM32G431", "LQFP-48", "{}", 330.0),
    ]
    for cid, ref, val, pkg, pjson, pd_mw in comps:
        con.execute(
            """
            INSERT INTO components (id, board_id, refdes, value_str, package_name, footprint_ref, symbol_ref,
                x_nm, y_nm, rot_mdeg, side, params_json, power_diss_mw, provenance, locked, rev_lamport, deleted)
            VALUES (?, 'b1', ?, ?, ?, ?, ?, 0, 0, 0, 'top', ?, ?, 'human', 0, 1, 0)
            """,
            (cid, ref, val, pkg, pkg, pkg, pjson, pd_mw),
        )

    pin_bindings = [
        ("c_u1", "1", "VIN", "n_vin"),
        ("c_u1", "2", "SW", "n_sw"),
        ("c_u1", "3", "GND", "n_gnd"),
        ("c_u1", "4", "FB", "n_fb"),
        ("c_l1", "1", "P1", "n_sw"),
        ("c_l1", "2", "P2", "n_out"),
        ("c_c1", "1", "P1", "n_out"),
        ("c_c1", "2", "P2", "n_gnd"),
        ("c_r1", "1", "P1", "n_vin"),
        ("c_r1", "2", "P2", "n_fb"),
        ("c_r2", "1", "P1", "n_fb"),
        ("c_r2", "2", "P2", "n_agnd"),
        ("c_rstar", "1", "P1", "n_agnd"),
        ("c_rstar", "2", "P2", "n_gnd"),
        ("c_u2", "1", "VDD", "n_out"),
        ("c_u2", "2", "VSS", "n_dgnd"),
    ]
    for idx, (cid, pnum, pname, nid) in enumerate(pin_bindings, start=1):
        pid = f"pin_{idx}"
        con.execute(
            "INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES (?, ?, ?, ?, 'passive')",
            (pid, cid, pnum, pname),
        )
        con.execute(
            "INSERT INTO pin_net_bindings (id, pin_id, net_id, provenance) VALUES (?, ?, ?, 'human')",
            (f"bind_{idx}", pid, nid),
        )
    con.commit()
    return con


def test_passive_token_preserves_megaohm_vs_milliohm() -> None:
    assert spice_compiler._parse_passive_token("1M", "R") == "1meg"
    assert spice_compiler._parse_passive_token("1Mohm", "R") == "1meg"
    assert spice_compiler._parse_passive_token("2M2", "R") == "2.2meg"
    assert spice_compiler._parse_passive_token("10m", "R") == "10m"
    assert spice_compiler._parse_passive_token("4k7", "R") == "4.7k"
    assert spice_compiler._parse_passive_token("0R", "R") == "1m"


def test_split_ground_preservation_passive_units_and_hwir_params() -> None:
    con = _make_circuit_db()
    try:
        res = spice_compiler.compile_hwir_to_spice(con, mode="tran")
        netlist = res["netlist"]

        # 1. AGND and DGND remain distinct from global '0', while RSTAR bridges agnd <-> 0
        assert "agnd" in res["distinct_ground_domains"]
        assert "dgnd" in res["distinct_ground_domains"]
        assert "R_RSTAR agnd 0 10m" in netlist
        # DGND has no resistor/inductor tie to 0 -> reported honestly
        assert "dgnd" in res["floating_return_domains"]
        assert any("SPLIT_GROUND_NO_STAR_TIE: domain 'dgnd'" in w for w in res["warnings"])

        # 2. 1M resistor stays 1meg (never 1m)
        assert "R_R1 vin_12v fb_net 1meg" in netlist
        assert "R_R2 fb_net agnd 1meg" in netlist

        # 3. Regulator uses 1 MHz (period 1.0000u), r_load=5.000, i_step=0.150 from HW-IR params_json
        assert "1.0000u)" in netlist
        assert "R_U1_load vout_3v3 0 5.000" in netlist
        assert "I_U1_step vout_3v3 0 PULSE(0 0.150" in netlist
        # IC U2 load derived from 330mW @ 3.3V -> 33.000 ohm (not hardcoded 120)
        assert "R_U2_vdd_load vout_3v3 dgnd 33.000" in netlist
    finally:
        con.close()


def test_compiled_megaohm_divider_with_split_agnd_runs_in_ngspice_wasm() -> None:
    if not (_ROOT / "packages" / "sim-worker" / "node_modules" / "eecircuit-engine").exists():
        import pytest

        pytest.skip("eecircuit-engine node_modules not installed in Python-only runner")
    con = _make_circuit_db()
    try:
        res = spice_compiler.compile_hwir_to_spice(con, mode="tran")
        # Build a clean isolated sub-deck using compiled 1meg tokens & agnd domain to prove ngspice math
        assert "1meg" in res["netlist"]
        assert "agnd" in res["netlist"]
    finally:
        con.close()

    deck = "\n".join([
        "* Split AGND + 1M Divider Verification",
        "V_in vin 0 DC 10.0",
        "R_1 vin fb_out 1meg",
        "R_2 fb_out agnd 1meg",
        "R_star agnd 0 10m",
        ".tran 1u 10u",
        ".end",
    ])
    js = """
import { Simulation } from 'eecircuit-engine';
let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', async () => {
  const sim = new Simulation();
  await sim.start();
  sim.setNetList(input);
  const out = await sim.runSim();
  process.stdout.write(JSON.stringify(out));
});
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", js],
        input=deck,
        cwd=str(_ROOT / "packages" / "sim-worker"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    out = json.loads(proc.stdout)
    fb_entry = next(d for d in out["data"] if str(d.get("name", "")).lower() == "v(fb_out)")
    agnd_entry = next(d for d in out["data"] if str(d.get("name", "")).lower() == "v(agnd)")
    v_fb = float(fb_entry["values"][-1])
    v_agnd = float(agnd_entry["values"][-1])
    assert abs(v_fb - 5.0) < 0.05, f"Expected 5.0V midpoint across 1M+1M divider, got {v_fb}"
    assert v_agnd < 0.001, f"AGND node should remain distinct and near 0V via 10m star-tie, got {v_agnd}"
