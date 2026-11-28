"""Senior EE Verification REST routes for Prompt 9 (Z3 + SymPy + Pint + python-control, loopback only)."""

from __future__ import annotations

import json
import pathlib
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional

_SV_SRC = str(pathlib.Path(__file__).resolve().parents[2] / "symbolic-verifier" / "src")
if _SV_SRC not in sys.path:
    sys.path.insert(0, _SV_SRC)

from ee_audit_runner import (  # noqa: E402
    apply_auto_patch_to_circuit,
    build_8_broken_circuits_benchmark,
    run_full_ee_audit,
)

try:
    from .kg_routes import _KG_LOCK, _kg_db_path, open_kg_connection
    from .kicad_routes import _ACTIVE_STATE, _ensure_active_workspace, broadcast_ws_event
    from .pi_worker import get_last_pi_result
    from .db_queries import (
        InternalSchemaError,
        assert_core_schema,
        compute_board_geometry_sha256,
        fetch_active_waivers,
        fetch_component_pin_nets,
        fetch_components,
        fetch_net_specs,
        fetch_traces_summary,
        insert_drc_waiver,
    )
    from .evidence import EvidenceRecord, require_known_param, summarize_evidence_gate
except ImportError:
    from kg_routes import _KG_LOCK, _kg_db_path, open_kg_connection
    from kicad_routes import _ACTIVE_STATE, _ensure_active_workspace, broadcast_ws_event
    from pi_worker import get_last_pi_result
    from db_queries import (
        InternalSchemaError,
        assert_core_schema,
        compute_board_geometry_sha256,
        fetch_active_waivers,
        fetch_component_pin_nets,
        fetch_components,
        fetch_net_specs,
        fetch_traces_summary,
        insert_drc_waiver,
    )
    from evidence import EvidenceRecord, require_known_param, summarize_evidence_gate


def _send_json(handler: Any, status: int, body: Dict[str, Any]) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler._send_cors()
    handler.end_headers()
    handler.wfile.write(json.dumps(body).encode("utf-8"))


def _parse_capacitance_uf(val: str) -> Optional[float]:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(uF|µF|nF|pF)", val or "", re.IGNORECASE)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith("n"):
        return num * 1e-3
    if unit.startswith("p"):
        return num * 1e-6
    return num


def _parse_resistance_ohm(val: str) -> Optional[float]:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(k|m|ohm|R)\b", val or "", re.IGNORECASE)
    if not m:
        return None
    num = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit == "k":
        return num * 1000.0
    if unit == "m":
        return num * 1e6
    return num


def _parse_inductance_uh(val: str) -> Optional[float]:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(uH|µH|mH|nH)", val or "", re.IGNORECASE)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith("m"):
        return num * 1000.0
    if unit.startswith("n"):
        return num * 1e-3
    return num


def _parse_voltage_rating(val: str) -> Optional[float]:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*V\b", val or "", re.IGNORECASE)
    return float(m.group(1)) if m else None


def _build_workspace_circuit_spec(con: Optional[sqlite3.Connection]) -> Dict[str, Any]:
    """Derives an epistemic audit spec from HW-IR SQLite without fabricating missing ratings."""
    _ensure_active_workspace()
    proj_dir = _ACTIVE_STATE.get("project_dir")
    resistors: List[Dict[str, Any]] = []
    capacitors: List[Dict[str, Any]] = []
    inductors: List[Dict[str, Any]] = []
    traces: List[Dict[str, Any]] = []
    i2c_buses: List[Dict[str, Any]] = []
    ev_records: List[EvidenceRecord] = []
    geom_sha = "no-db"
    ambient_temp_c: Optional[float] = None
    smps_spec: Optional[Dict[str, Any]] = None

    if con is not None:
        assert_core_schema(con)
        geom_sha = compute_board_geometry_sha256(con)
        pin_nets = fetch_component_pin_nets(con)
        comps = fetch_components(con)
        nets = fetch_net_specs(con)
        trace_rows = fetch_traces_summary(con)

        net_voltage_map: Dict[str, float] = {}
        for n in nets:
            nu = n["name"].upper()
            if nu in ("GND", "VSS", "PGND", "AGND", "0"):
                net_voltage_map[nu] = 0.0
            elif n["nominal_voltage_v"] is not None:
                net_voltage_map[nu] = float(n["nominal_voltage_v"])

        resistor_nets: Dict[str, List[str]] = {}
        net_by_ref: Dict[str, str] = {}
        for pn in pin_nets:
            resistor_nets.setdefault(pn["refdes"], []).append(pn["net_name"])
            if pn["net_name"].upper() not in ("GND", "VSS", "PGND", "AGND", ""):
                net_by_ref[pn["refdes"]] = pn["net_name"].upper()

        for c in comps:
            ref_s = c["refdes"]
            val_s = c["value_str"]
            pkg_s = c["package_name"]
            params = c["params"]
            net_name_u = net_by_ref.get(ref_s, "")
            v_rail = net_voltage_map.get(net_name_u)

            if ref_s.startswith("R"):
                r_ohm, r_ev = require_known_param(
                    params.get("r_ohm") if "r_ohm" in params else _parse_resistance_ohm(val_s),
                    entity=ref_s,
                    param_name="r_ohm",
                    source_hint="component_value_or_params",
                    upstream_sha256=geom_sha,
                    required_for_signoff=False,
                )
                if r_ev:
                    ev_records.append(r_ev)
                rnets = resistor_nets.get(ref_s, [])
                dv: Optional[float] = None
                if len(rnets) >= 2 and rnets[0].upper() in net_voltage_map and rnets[1].upper() in net_voltage_map:
                    dv = abs(net_voltage_map[rnets[0].upper()] - net_voltage_map[rnets[1].upper()])
                i_est = float(params["current_a"]) if "current_a" in params else (round(dv / r_ohm, 4) if (dv is not None and r_ohm and r_ohm > 0) else None)
                rated_w = float(params["rated_w"]) if "rated_w" in params else None
                if i_est is not None and rated_w is not None and r_ohm is not None:
                    resistors.append({
                        "refdes": ref_s,
                        "package": pkg_s,
                        "r_ohm": r_ohm,
                        "current_a": i_est,
                        "rated_w": rated_w,
                    })
                else:
                    _, ev_i = require_known_param(
                        i_est if rated_w is not None else None,
                        entity=ref_s,
                        param_name="rated_w_and_current_a",
                        source_hint="component_params_and_net_voltage",
                        upstream_sha256=geom_sha,
                        required_for_signoff=False,
                    )
                    if ev_i:
                        ev_records.append(ev_i)

            elif ref_s.startswith("C"):
                c_nom, c_ev = require_known_param(
                    params.get("c_nom_uf") if "c_nom_uf" in params else _parse_capacitance_uf(val_s),
                    entity=ref_s,
                    param_name="c_nom_uf",
                    source_hint="component_value_or_params",
                    upstream_sha256=geom_sha,
                )
                v_rating, vr_ev = require_known_param(
                    params.get("v_rating_v") if "v_rating_v" in params else _parse_voltage_rating(val_s),
                    entity=ref_s,
                    param_name="v_rating_v",
                    source_hint="component_params_or_kg",
                    upstream_sha256=geom_sha,
                )
                v_bias, vb_ev = require_known_param(
                    params.get("v_bias_v") if "v_bias_v" in params else v_rail,
                    entity=ref_s,
                    param_name="v_bias_v",
                    source_hint="net_nominal_voltage_v",
                    upstream_sha256=geom_sha,
                )
                for ev in (c_ev, vr_ev, vb_ev):
                    if ev:
                        ev_records.append(ev)
                if c_nom is not None and v_rating is not None and v_bias is not None:
                    capacitors.append({
                        "refdes": ref_s,
                        "c_nom_uf": c_nom,
                        "v_bias_v": v_bias,
                        "v_rating_v": v_rating,
                        "dielectric": str(params.get("dielectric") or ("X5R" if "X5R" in val_s.upper() else "X7R")),
                        "min_required_uf": float(params.get("min_required_uf", round(c_nom * 0.45, 3))),
                    })

            elif ref_s.startswith("L"):
                l_uh, l_ev = require_known_param(
                    params.get("l_uh") if "l_uh" in params else _parse_inductance_uh(val_s),
                    entity=ref_s,
                    param_name="l_uh",
                    source_hint="component_value_or_params",
                    upstream_sha256=geom_sha,
                )
                i_peak, ip_ev = require_known_param(
                    params.get("i_peak_a"),
                    entity=ref_s,
                    param_name="i_peak_a",
                    source_hint="spice_or_component_params",
                    upstream_sha256=geom_sha,
                )
                i_sat, is_ev = require_known_param(
                    params.get("i_sat_a"),
                    entity=ref_s,
                    param_name="i_sat_a",
                    source_hint="component_params_or_kg",
                    upstream_sha256=geom_sha,
                )
                for ev in (l_ev, ip_ev, is_ev):
                    if ev:
                        ev_records.append(ev)
                if l_uh is not None and i_peak is not None and i_sat is not None:
                    inductors.append({"refdes": ref_s, "l_uh": l_uh, "i_peak_a": i_peak, "i_sat_a": i_sat})

        for tr in trace_rows[:6]:
            _, t_ev = require_known_param(
                None,
                entity=tr["net_name"] or f"TRACE_W{tr['width_nm']}",
                param_name="current_a",
                source_hint="net_current_budget",
                upstream_sha256=geom_sha,
                required_for_signoff=False,
            )
            if t_ev:
                ev_records.append(t_ev)

        net_names = [n["name"] for n in nets]
        sda_nets = [n for n in net_names if "SDA" in n.upper()]
        scl_nets = [n for n in net_names if "SCL" in n.upper()]
        if sda_nets or scl_nets:
            def _has_pullup(target_net: str) -> bool:
                for ref_k, rnets in resistor_nets.items():
                    if ref_k.startswith("R") and target_net in rnets:
                        if any(rn.upper().startswith(("+", "3V3", "5V", "VCC", "VDD", "VBUS")) for rn in rnets if rn != target_net):
                            return True
                return False

            i2c_buses.append({
                "name": "I2C1",
                "has_sda_pullup": all(_has_pullup(n) for n in sda_nets) if sda_nets else False,
                "has_scl_pullup": all(_has_pullup(n) for n in scl_nets) if scl_nets else False,
                "devices": {},
            })

    if proj_dir:
        sys_yaml = pathlib.Path(proj_dir) / "system.yaml"
        if sys_yaml.is_file():
            text = sys_yaml.read_text(encoding="utf-8", errors="ignore")
            m_amb = re.search(r"ambient_temp_c\s*:\s*([0-9]+(?:\.[0-9]+)?)", text)
            if m_amb:
                ambient_temp_c = float(m_amb.group(1))
            if "I2C" in text and "pullup: false" in text.lower() and i2c_buses:
                i2c_buses[0]["has_sda_pullup"] = False

    if ambient_temp_c is None:
        _, amb_ev = require_known_param(
            None,
            entity="BOARD",
            param_name="ambient_temp_c",
            source_hint="system.yaml",
            upstream_sha256=geom_sha,
            required_for_signoff=False,
        )
        if amb_ev:
            ev_records.append(amb_ev)

    _, smps_ev = require_known_param(
        None,
        entity="SMPS_STAGE",
        param_name="compensation_and_load_network",
        source_hint="system.yaml_or_spice_model",
        upstream_sha256=geom_sha,
        required_for_signoff=True,
    )
    if smps_ev:
        ev_records.append(smps_ev)

    return {
        "ambient_temp_c": ambient_temp_c if ambient_temp_c is not None else 25.0,
        "resistors": resistors,
        "capacitors": capacitors,
        "inductors": inductors,
        "traces": traces,
        "i2c_buses": i2c_buses,
        "smps": smps_spec,
        "evidence_records": [r.to_dict() for r in ev_records],
        "evidence_summary": summarize_evidence_gate(ev_records),
    }


def _run_with_kg(spec: Dict[str, Any]) -> Dict[str, Any]:
    with _KG_LOCK:
        kg_path = _kg_db_path()
        con_kg = open_kg_connection(kg_path) if kg_path.is_file() else None
        try:
            return run_full_ee_audit(spec, con_kg=con_kg)
        finally:
            if con_kg is not None:
                con_kg.close()


def collect_unified_diagnostics(con: Optional[sqlite3.Connection]) -> Dict[str, Any]:
    """Collect real consolidated ERC/Footgun/DRC/PI diagnostics, excluding active human waivers."""
    spec = _build_workspace_circuit_spec(con)
    audit = _run_with_kg(spec)
    waived_keys = fetch_active_waivers(con) if con is not None else set()

    rows: List[Dict[str, Any]] = []
    for idx, f in enumerate(audit.get("findings") or []):
        rule_id = str(f.get("rule_id") or "EE_RULE")
        entity = str(f.get("refdes") or (f.get("entity_uuids") or ["BOARD"])[0])
        if (rule_id, entity) in waived_keys:
            continue
        sev_raw = str(f.get("severity") or "warning").lower()
        sev = "error" if sev_raw == "error" else ("warn" if "warn" in sev_raw else "info")
        rows.append({
            "id": f"ee-{idx}-{rule_id}-{entity}",
            "rule_id": rule_id,
            "severity": sev,
            "domain": str(f.get("domain") or "Physics"),
            "entity": entity,
            "cause": str(f.get("why_it_fails_plain_english") or f.get("calculated_value") or rule_id),
            "fix": str(f.get("recommended_fix") or "Inspect schematic and parameters"),
            "finding": f,
            "auto_fixable": bool(f.get("auto_patch_proposal")),
            "epistemic_class": "MATHEMATICALLY_PROVEN" if sev == "error" else "INFERRED",
        })

    for idx, ev in enumerate(spec.get("evidence_records") or []):
        if ev.get("epistemic_class") == "UNKNOWN":
            ent = (ev.get("entity_refs") or ["BOARD"])[0]
            rows.append({
                "id": f"ev-{idx}-{ent}",
                "rule_id": "EVIDENCE_UNKNOWN",
                "severity": "warn",
                "domain": "Epistemic",
                "entity": ent,
                "cause": str(ev.get("message") or "Missing verifiable rating/parameter (UNKNOWN != SAFE)"),
                "fix": "Supply explicit parameter in component metadata, system.yaml, or linked datasheet KG.",
                "finding": ev,
                "auto_fixable": False,
                "epistemic_class": "UNKNOWN",
            })

    if con is not None:
        daemon_mod = sys.modules.get("daemon") or sys.modules.get("__main__")
        load_snapshot = getattr(daemon_mod, "load_snapshot", None) if daemon_mod else None
        run_deterministic_verify = getattr(daemon_mod, "run_deterministic_verify", None) if daemon_mod else None
        if load_snapshot and run_deterministic_verify:
            snap = load_snapshot(con)
            drc = run_deterministic_verify(snap)
            for idx, chk in enumerate(drc.get("checks") or []):
                if chk.get("passed"):
                    continue
                rule_id = str(chk.get("code") or "DRC")
                ent = str((chk.get("entity_ids") or ["BOARD"])[0])
                if (rule_id, ent) in waived_keys:
                    continue
                rows.append({
                    "id": f"drc-{idx}-{rule_id}",
                    "rule_id": rule_id,
                    "severity": "error" if chk.get("severity") == "error" else "warn",
                    "domain": "DRC",
                    "entity": ent,
                    "cause": str(chk.get("message") or rule_id),
                    "fix": str(chk.get("remediation") or "Resolve PCB placement clearance"),
                    "finding": chk,
                    "auto_fixable": False,
                    "epistemic_class": "MATHEMATICALLY_PROVEN",
                })

    return {
        "ok": True,
        "error_count": sum(1 for r in rows if r["severity"] == "error"),
        "warning_count": sum(1 for r in rows if r["severity"] == "warn"),
        "diagnostics": rows,
        "engines": audit.get("engines", []),
        "evidence_summary": spec.get("evidence_summary"),
        "evidence_records": spec.get("evidence_records"),
    }


def handle_ee_get(handler: Any, path: str, full_path: str = "", con: Any = None) -> bool:
    if path == "/api/v1/diagnostics":
        try:
            _send_json(handler, 200, collect_unified_diagnostics(con))
        except InternalSchemaError as exc:
            _send_json(handler, 500, {"ok": False, "error_code": "FAILED_INTERNAL", "error": str(exc)})
        return True

    if path == "/api/v1/ee/audit":
        try:
            spec = _build_workspace_circuit_spec(con)
            audit = _run_with_kg(spec)
        except InternalSchemaError as exc:
            _send_json(handler, 500, {"ok": False, "error_code": "FAILED_INTERNAL", "error": str(exc)})
            return True
        last_pi = get_last_pi_result()
        _send_json(handler, 200, {
            "mode": "workspace",
            "spec": spec,
            "audit": audit,
            "evidence_summary": spec.get("evidence_summary"),
            "pi_summary": {
                "worst_case": last_pi.get("worst_case"),
                "findings": (last_pi.get("cross_integration") or {}).get("p13_findings", []),
            } if last_pi else None,
        })
        return True

    if path == "/api/v1/ee/audit/benchmark-8":
        cases_out: List[Dict[str, Any]] = []
        caught = 0
        repaired_green = 0
        for case in build_8_broken_circuits_benchmark():
            res_before = _run_with_kg(case["spec"])
            rules = [f["rule_id"] for f in res_before["findings"]]
            matched = case["expected_rule"] in rules
            if matched:
                caught += 1
            target = next(
                (f for f in res_before["findings"] if f["rule_id"] == case["expected_rule"]),
                (res_before["findings"][0] if res_before["findings"] else None),
            )
            repaired_spec = (
                apply_auto_patch_to_circuit(case["spec"], target) if target is not None else case["spec"]
            )
            res_after = _run_with_kg(repaired_spec)
            if res_after["passed"]:
                repaired_green += 1
            cases_out.append({
                "id": case["id"],
                "expected_rule": case["expected_rule"],
                "caught": matched,
                "repaired_green": res_after["passed"],
                "spec": case["spec"],
                "audit": res_before,
                "repaired_spec": repaired_spec,
                "repaired_audit": res_after,
            })

        _send_json(handler, 200, {
            "total": len(cases_out),
            "caught": caught,
            "repaired_green": repaired_green,
            "cases": cases_out,
        })
        return True

    return False


def handle_ee_post(handler: Any, path: str, req: Dict[str, Any], con: Any = None) -> bool:
    if path == "/api/v1/ee/audit":
        spec = req.get("spec")
        if not isinstance(spec, dict):
            spec = _build_workspace_circuit_spec(con)
        audit = _run_with_kg(spec)
        _send_json(handler, 200, {
            "mode": "custom" if isinstance(req.get("spec"), dict) else "workspace",
            "spec": spec,
            "audit": audit,
        })
        return True

    if path == "/api/v1/ee/audit/apply-fix":
        spec = req.get("spec")
        if not isinstance(spec, dict):
            spec = _build_workspace_circuit_spec(con)
        finding = req.get("finding")
        if not isinstance(finding, dict):
            _send_json(handler, 400, {"error": "Missing 'finding' object"})
            return True
        repaired_spec = apply_auto_patch_to_circuit(spec, finding)
        audit = _run_with_kg(repaired_spec)
        broadcast_ws_event({
            "type": "ee:audit_repaired",
            "rule_id": finding.get("rule_id"),
            "refdes": finding.get("refdes"),
            "passed": audit["passed"],
            "error_count": audit["error_count"],
        })
        _send_json(handler, 200, {
            "repaired_spec": repaired_spec,
            "audit": audit,
        })
        return True

    if path == "/api/v1/ee/standards/isolation":
        std_src = str(pathlib.Path(__file__).resolve().parents[2] / "standards-engine" / "src")
        if std_src not in sys.path:
            sys.path.insert(0, std_src)
        from standards_engine import MilledSlot, evaluate_isolation_compliance  # type: ignore

        raw_slots = req.get("slots") or []
        slots = [
            MilledSlot(
                float(s["x_min_mm"]),
                float(s["y_min_mm"]),
                float(s["x_max_mm"]),
                float(s["y_max_mm"]),
            )
            for s in raw_slots
            if isinstance(s, dict)
        ]
        res = evaluate_isolation_compliance(
            working_voltage_vrms=float(req.get("working_voltage_vrms", 240.0)),
            working_voltage_vpeak=float(req["working_voltage_vpeak"]) if req.get("working_voltage_vpeak") is not None else None,
            insulation_type=str(req.get("insulation_type") or "reinforced"),
            pollution_degree=int(req.get("pollution_degree", 2)),
            cti_material_group=str(req.get("cti_material_group") or "IIIa"),
            altitude_m=float(req.get("altitude_m", 2000.0)),
            standard=str(req.get("standard") or "IEC_62368_1"),
            p1_mm=(float((req.get("p1_mm") or [0.0, 0.0])[0]), float((req.get("p1_mm") or [0.0, 0.0])[1])),
            p2_mm=(float((req.get("p2_mm") or [5.0, 0.0])[0]), float((req.get("p2_mm") or [5.0, 0.0])[1])),
            slots=slots,
        )
        _send_json(handler, 200, res)
        return True

    if path == "/api/v1/diagnostics/waive":
        rule_code = str(req.get("rule_id") or req.get("rule_code") or "").strip()
        entity_id = str(req.get("entity_id") or req.get("entity") or "BOARD").strip()
        rationale = str(req.get("rationale") or "Waived by engineer in Workstation").strip()
        if not rule_code:
            _send_json(handler, 400, {"error": "Missing rule_id"})
            return True
        waiver_id = ""
        if con is not None:
            try:
                waiver_id = insert_drc_waiver(
                    con,
                    rule_code,
                    entity_id,
                    rationale,
                    actor=str(req.get("actor") or "human"),
                )
            except InternalSchemaError as exc:
                _send_json(handler, 500, {"ok": False, "error_code": "FAILED_INTERNAL", "error": str(exc)})
                return True
        _send_json(handler, 200, {"ok": True, "waiver_id": waiver_id, "rule_id": rule_code, "entity_id": entity_id})
        return True

    return False
