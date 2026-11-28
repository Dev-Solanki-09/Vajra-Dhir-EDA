"""Vajra-Bench Suites A-E Offline Qualification Runner (<300 LOC)."""

from __future__ import annotations

import os
import pathlib
import sqlite3
import sys
import tempfile
from typing import Any, Callable, Dict, List

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
_DAEMON_SRC = str(_REPO_ROOT / "packages" / "vd-daemon" / "src")
_STD_SRC = str(_REPO_ROOT / "packages" / "standards-engine" / "src")
_KG_SRC = str(_REPO_ROOT / "packages" / "kg-brain" / "src")
for _p in (_DAEMON_SRC, _STD_SRC, _KG_SRC):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _new_test_con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for ddl_name in ("001_v001_init.sql", "002_manual_perfection.sql", "003_pec_ir.sql"):
        ddl = _REPO_ROOT / "packages" / "hw-ir" / "schema" / ddl_name
        if ddl.is_file():
            con.executescript(ddl.read_text(encoding="utf-8"))
    con.execute("UPDATE _tx_actor_ctx SET actor_kind='human', allow_lock_override=1 WHERE singleton=1")
    con.execute(
        "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_max_c, rev_lamport, created_at_utc, updated_at_utc) "
        "VALUES ('p1', 'bench-board', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G4_VIRTUAL_LAB', 'jlcpcb_4l', 25.0, 40.0, 1, '2026-11-28T00:00:00Z', '2026-11-28T00:00:00Z')"
    )
    con.execute(
        "INSERT INTO boards (id, project_id, name, board_kind, width_nm, height_nm, thickness_nm, layer_count, provenance, locked, rev_lamport) "
        "VALUES ('b1', 'p1', 'main', 'rigid_pcb', 50000000, 50000000, 1600000, 4, 'human', 0, 1)"
    )
    con.execute(
        "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v) "
        "VALUES ('nc1', 'b1', 'DEFAULT', 200000, 150000, 200000, 300000, 600000, 5.0)"
    )
    con.execute("INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked) VALUES ('n_gnd', 'b1', 'GND', 'nc1', 'ground', 0.0, 0, 'human', 0)")
    con.execute("INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked) VALUES ('n_3v3', 'b1', 'VOUT_3V3', 'nc1', 'power', 3.3, 0, 'human', 0)")
    con.execute(
        "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked) "
        "VALUES ('c1', 'b1', 'C1', '22uF X5R', 'CL21A226', '0805', 'C_0805', 'power', 10000000, 10000000, 0, 'top', 2400000, 1600000, 0.0, 0.05, '{}', 'human', 1)"
    )
    con.execute("UPDATE _tx_actor_ctx SET actor_kind='readonly_untrusted', allow_lock_override=0 WHERE singleton=1")
    con.commit()
    return con


def suite_a_epistemic_schema() -> Dict[str, Any]:
    import db_queries
    import ee_audit_routes
    from agent import vault

    bad = sqlite3.connect(":memory:")
    raised_schema = False
    try:
        db_queries.assert_core_schema(bad)
    except db_queries.InternalSchemaError:
        raised_schema = True
    finally:
        bad.close()
    assert raised_schema, "Broken schema must raise InternalSchemaError"

    con = _new_test_con()
    try:
        diag = ee_audit_routes.collect_unified_diagnostics(con)
        assert diag["evidence_summary"]["signoff_eligible"] is False, "Missing ratings must block signoff (UNKNOWN != PASS)"
        assert diag["evidence_summary"]["verdict"] == "NEEDS_EVIDENCE"
    finally:
        con.close()

    with tempfile.TemporaryDirectory() as td:
        orig_dir = os.environ.get("VD_DB_DIR")
        os.environ["VD_DB_DIR"] = td
        try:
            raised_vault = False
            try:
                vault.set_provider_secret("openai", "sk-test-secret", passphrase=None)
            except PermissionError as exc:
                if "VAULT_PASSPHRASE_REQUIRED" in str(exc):
                    raised_vault = True
            assert raised_vault or vault.keyring_available()
        finally:
            if orig_dir is None:
                os.environ.pop("VD_DB_DIR", None)
            else:
                os.environ["VD_DB_DIR"] = orig_dir
    return {"passed": True, "checks": 3}


def suite_b_locks_toctou_auditor() -> Dict[str, Any]:
    import approval_ledger
    import independent_auditor

    con = _new_test_con()
    try:
        lock_blocked = False
        try:
            con.execute("UPDATE _tx_actor_ctx SET actor_kind='agent', allow_lock_override=0 WHERE singleton=1")
            con.execute("UPDATE components SET x_nm = 12345 WHERE id = 'c1'")
        except sqlite3.IntegrityError as exc:
            lock_blocked = "KERNEL_LOCK_VIOLATION" in str(exc)
            con.rollback()
        finally:
            con.execute("UPDATE _tx_actor_ctx SET actor_kind='readonly_untrusted', allow_lock_override=0 WHERE singleton=1")
        assert lock_blocked, "Locked component mutation by agent must trigger KERNEL_LOCK_VIOLATION"

        with tempfile.TemporaryDirectory() as td:
            led = pathlib.Path(td) / "ledger.jsonl"
            apr = approval_ledger.create_bound_approval(
                con, led, kind="skill_write", payload={"id": "x"}, project_id="p1", rev_id=1, patch_id="patch1"
            )
            res_stale = approval_ledger.resolve_bound_approval(con, led, apr["approval_id"], accept=True, current_rev_id=2)
            assert res_stale["ok"] is False and res_stale["error"] == "TOCTOU_REVISION_DRIFT"

        audit_res = independent_auditor.run_isolated_independent_audit(con, {"error_count": 0, "warning_count": 0})
        assert audit_res["isolated_context"] is True and int(audit_res["independent_pid"]) != os.getpid()
    finally:
        con.close()
    return {"passed": True, "checks": 3}


def suite_c_git_truth_kicad_sch() -> Dict[str, Any]:
    import git_truth
    import kicad_bridge
    import kicad_sch_compiler

    sch_sample = """(kicad_sch (version 20250114) (generator kicad)
      (lib_symbols
        (symbol "Device:R"
          (symbol "Device:R_1_1"
            (pin passive line (at 0 3.81 270) (length 1.27) (name "~") (number "1"))
            (pin passive line (at 0 -3.81 90) (length 1.27) (name "~") (number "2")))))
      (symbol (lib_id "Device:R") (at 50 50 0) (uuid "u-r1")
        (property "Reference" "R1") (property "Value" "10k"))
      (wire (pts (xy 50 46.19) (xy 60 46.19)))
      (junction (at 60 46.19))
      (wire (pts (xy 60 46.19) (xy 60 40)))
      (label "VOUT_3V3" (at 60 40 0))
      (wire (pts (xy 50 53.81) (xy 50 60)))
      (global_label "GND" (at 50 60 0)))"""

    g = kicad_sch_compiler.parse_kicad_schematic_graph(
        sch_sample,
        parse_sexpr=kicad_bridge.parse_sexpr,
        find_child=kicad_bridge._find_child,
        find_children=kicad_bridge._find_children,
        atom_val=kicad_bridge._atom_or_str_val,
    )
    by_pin = {b["pin_number"]: b["net_name"] for b in g["pin_bindings"] if b["refdes"] == "R1"}
    assert by_pin.get("1") == "VOUT_3V3", f"Expected VOUT_3V3 on pin 1, got {by_pin}"
    assert by_pin.get("2") == "GND", f"Expected GND on pin 2, got {by_pin}"

    con = _new_test_con()
    try:
        with tempfile.TemporaryDirectory() as td:
            t1 = git_truth.serialize_git_truth(con, pathlib.Path(td))
            t2 = git_truth.serialize_git_truth(con, pathlib.Path(td))
            assert t1["vajra_sha256"] == t2["vajra_sha256"] and t1["locks_sha256"] == t2["locks_sha256"]
            con.execute("UPDATE _tx_actor_ctx SET actor_kind='human', allow_lock_override=1 WHERE singleton=1")
            con.execute("UPDATE components SET x_nm = 99999999 WHERE id = 'c1'")
            con.execute("UPDATE _tx_actor_ctx SET actor_kind='readonly_untrusted', allow_lock_override=0 WHERE singleton=1")
            rec = git_truth.reconcile_external_locks(con, pathlib.Path(td))
            assert rec["ok"] is False and rec["error_code"] == "LOCK_CONFLICT"
    finally:
        con.close()
    return {"passed": True, "checks": 3}


def suite_d_spice_standards_errata() -> Dict[str, Any]:
    import duckdb
    import spice_compiler
    from errata_kb import query_errata_and_notes
    from standards_engine import MilledSlot, evaluate_isolation_compliance

    con = _new_test_con()
    try:
        sp = spice_compiler.compile_hwir_to_spice(con, mode="tran")
        assert "C_C1" in sp["netlist"] and not any(b["tier"] == "Exact SPICE" for b in sp["fidelity_badges"])
    finally:
        con.close()

    iso = evaluate_isolation_compliance(
        working_voltage_vrms=240.0, insulation_type="reinforced", p1_mm=(0, 0), p2_mm=(6, 0), slots=[MilledSlot(2.5, -4, 4.0, 4)]
    )
    assert iso["geometry"]["surface_creepage_mm"] > iso["geometry"]["air_clearance_mm"]

    kcon = duckdb.connect(":memory:")
    err = query_errata_and_notes(kcon, "STM32G4")
    kcon.close()
    assert len(err["errata"]) >= 1
    return {"passed": True, "checks": 3}


def suite_e_intelligence_and_budget() -> Dict[str, Any]:
    import dse_pareto
    import failure_debugger
    import intelligence_core
    import sim_to_real
    from agent.providers import compute_token_cost_usd

    cost = compute_token_cost_usd("anthropic", "claude-sonnet-4-5", 1000, 1000)
    assert cost != 0.0025 and cost > 0
    dec = intelligence_core.decompose_system_spec("24V USB-C PD to 3.3V buck powering STM32G4 with I2C and CAN")
    assert len(dec["subsystems"]) >= 2 and "CAN" in dec["interfaces"]
    pf = dse_pareto.evaluate_pareto_candidates()
    assert pf["pareto_optimal_count"] >= 2
    dbg = failure_debugger.diagnose_failure_symptom("3.3V rail has heavy oscillation under load")
    assert len(dbg["ranked_hypotheses"]) >= 2
    sr = sim_to_real.calibrate_sim_to_real(sim_metrics={"mean_v": 3.3, "ripple_mv_pp": 25.0}, measured_samples_v=[3.28, 3.32])
    assert sr["ok"] and sr["epistemic_class"] == "EMPIRICALLY_MEASURED"
    return {"passed": True, "checks": 5}


def run_all_suites() -> Dict[str, Any]:
    suites: Dict[str, Callable[[], Dict[str, Any]]] = {
        "Suite_A_Epistemic_Schema": suite_a_epistemic_schema,
        "Suite_B_Locks_TOCTOU_Auditor": suite_b_locks_toctou_auditor,
        "Suite_C_GitTruth_KiCadSch": suite_c_git_truth_kicad_sch,
        "Suite_D_SPICE_Standards_Errata": suite_d_spice_standards_errata,
        "Suite_E_Intelligence_Budget": suite_e_intelligence_and_budget,
    }
    results: Dict[str, Any] = {}
    all_ok = True
    for name, fn in suites.items():
        try:
            results[name] = fn()
        except Exception as exc:
            all_ok = False
            results[name] = {"passed": False, "error": str(exc)}
    return {"ok": all_ok, "suites": results}
