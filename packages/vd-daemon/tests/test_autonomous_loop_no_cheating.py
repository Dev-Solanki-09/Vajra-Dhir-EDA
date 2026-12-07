"""M-ACT-12 TDD Suite: 6 Specialized EE Subagents & Zero Fixture Substring Cheats."""

from __future__ import annotations

import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_NARAD_PARENT = _ROOT / "packages" / "narad-core"
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
for p in (str(_NARAD_PARENT), str(_DAEMON_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_autonomous_loop_has_zero_fixture_substring_cheats() -> None:
    src = (_DAEMON_SRC / "autonomous_loop.py").read_text(encoding="utf-8")
    for forbidden in ("LID_HEIGHT_MM = 2.0", "CUTOUT_PADDING_MM = 0.0", '"0x49"', '"i2c" in ato_txt'):
        assert forbidden not in src, f"Fixture substring cheat still in autonomous_loop.py: {forbidden}"


def test_6_ee_subagents_and_unseen_adversarial_board(tmp_path: pathlib.Path) -> None:
    import board_store
    from narad_core.ee_subagents import EE_SUBAGENT_NAMES, run_6_ee_subagents

    assert set(EE_SUBAGENT_NAMES) == {
        "Narad-Architect",
        "Narad-Circuit",
        "Narad-Layout",
        "Narad-Physics",
        "Narad-Auditor",
        "Narad-BringUp",
    }

    con = board_store.init_db(tmp_path / "unseen.vd.db")
    try:
        # Unseen board (no golden-buck-mcu fixtures, custom component with empty value_str to trigger verifier)
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        con.execute(
            "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) "
            "VALUES ('p_unseen', 'Unseen Sensor Node', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G4_VIRTUAL_LAB', 'jlcpcb_4l_7628', 12.0, 40.0, '{}', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        con.execute(
            "INSERT INTO boards (id, project_id, name, board_kind, outline_polygon_nm, thickness_nm, layer_count, provenance, locked, rev_lamport) "
            "VALUES ('b_unseen', 'p_unseen', 'main', 'rigid_pcb', '[[0,0],[40000000,0],[40000000,30000000],[0,30000000]]', 1600000, 4, 'human', 0, 1)"
        )
        con.execute(
            "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked, rev_lamport) "
            "VALUES ('c_x1', 'b_unseen', 'U99', 'BME280', 'BME280', 'LGA-8', 'Sensor:BME280', 'Device:Generic', 'sensor', 10000000, 10000000, 0, 'top', 3000000, 3000000, 1.0, 2.5, '{}', 'human', 1, 1)"
        )
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
        con.commit()

        res = run_6_ee_subagents(con=con)
        assert len(res["agents"]) == 6
        assert all(a["ok"] for a in res["agents"])
        assert res["auditor_isolated"] is True
    finally:
        con.close()
