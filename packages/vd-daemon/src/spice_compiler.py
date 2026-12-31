"""Genuine Circuit-Graph HW-IR -> ngspice Compiler & 5-Tier Fidelity Classifier."""

from __future__ import annotations
import logging

import math
import re
import sqlite3
from typing import Any

try:
    from .db_queries import (
        InternalSchemaError,
        assert_core_schema,
        fetch_component_pin_nets,
        fetch_components,
        fetch_net_specs,
    )
except ImportError:
    from db_queries import (
        InternalSchemaError,
        assert_core_schema,
        fetch_component_pin_nets,
        fetch_components,
        fetch_net_specs,
    )

FIDELITY_TIERS = (
    "MANUFACTURER_VALIDATED",
    "GENERIC_MODEL",
    "BEHAVIORAL_MACROMODEL",
    "PASSIVE_IDEAL",
    "UNSUPPORTED",
)

_GROUND_NAMES = frozenset({"", "gnd", "0"})
_SPLIT_RETURN_TOKENS = ("agnd", "dgnd", "pgnd", "gnda", "gndd", "gndp", "vss", "avss", "dvss")
_REGULATOR_TOKENS = ("BUCK", "TPS54", "LM25", "MP15", "LDO", "AMS1117", "REG", "XC62")
_INPUT_SUPPLY_TOKENS = ("VBUS", "VIN", "+12", "12V", "+24", "24V", "+5V", "5V", "VBAT")


def _spice_node(raw_net: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]", "_", (raw_net or "0")).lower().strip("_")
    if clean in _GROUND_NAMES:
        return "0"
    if clean[0].isdigit():
        return f"n_{clean}"
    return clean


def _parse_passive_token(val: str, kind: str) -> str | None:
    raw = (val or "").strip()
    if kind == "R":
        # Check RKM notation first (e.g. 4k7, 1M2, 2R2) preserving M (mega) vs m (milli)
        rkm = re.search(r"\b([0-9]+)(MEG|meg|M|K|k|m|R|r)([0-9]+)\b", raw)
        if rkm:
            whole, sym, frac = rkm.group(1), rkm.group(2), rkm.group(3)
            num_str = f"{whole}.{frac}"
            if sym in ("M", "MEG", "meg"):
                return f"{num_str}meg"
            if sym in ("K", "k"):
                return f"{num_str}k"
            if sym == "m":
                return f"{num_str}m"
            return num_str

        m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(megohm|meg|Mohm|MOHM|mohm|M|K|k|m|R|r|ohm|OHM)?\b", raw)
        if not m:
            return None
        num, raw_unit = m.group(1), (m.group(2) or "")
        if raw_unit in ("M", "Mohm", "MOHM") or raw_unit.lower() in ("meg", "megohm"):
            return f"{num}meg"
        if raw_unit.lower() == "k":
            return f"{num}k"
        if raw_unit in ("m", "mohm"):
            return f"{num}m"
        if float(num) == 0.0:
            return "1m"
        return num
    if kind == "C":
        m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(u|µ|n|p|m)f?\b", raw, re.IGNORECASE)
        if not m:
            return None
        num, unit = m.group(1), m.group(2).lower()
        return f"{num}u" if unit in ("u", "µ") else f"{num}{unit}"
    if kind == "L":
        m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(u|µ|m|n)h?\b", raw, re.IGNORECASE)
        if not m:
            return None
        num, unit = m.group(1), m.group(2).lower()
        return f"{num}u" if unit in ("u", "µ") else f"{num}{unit}"
    return None


def _tok_to_float(tok: str) -> float | None:
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(meg|k|m|u|n|p)?", tok.strip().lower())
    if not m:
        return None
    val = float(m.group(1))
    scale = {
        None: 1.0,
        "meg": 1e6,
        "k": 1e3,
        "m": 1e-3,
        "u": 1e-6,
        "n": 1e-9,
        "p": 1e-12,
    }.get(m.group(2), 1.0)
    return val * scale


def classify_component_fidelity(comp: dict[str, Any]) -> dict[str, str]:
    """Classifies each component into the honest 5-tier SPICE fidelity taxonomy."""
    ref = str(comp.get("refdes") or "").upper()
    val = str(comp.get("value_str") or "")
    params = comp.get("params") or {}
    if params.get("spice_subckt") or params.get("spice_model_validated"):
        return {
            "refdes": ref,
            "tier": "MANUFACTURER_VALIDATED",
            "detail": f"Validated vendor SPICE subckt/model for {comp.get('mpn') or val}",
        }
    if ref.startswith(("R", "C", "L")):
        return {
            "refdes": ref,
            "tier": "PASSIVE_IDEAL",
            "detail": f"Linear {ref[0]} card from schematic value '{val}'",
        }
    if ref.startswith(("D", "Q", "M")):
        return {
            "refdes": ref,
            "tier": "GENERIC_MODEL",
            "detail": f"Built-in ngspice semiconductor model for '{val}'",
        }
    if ref.startswith("U"):
        uval = val.upper()
        if any(k in uval for k in _REGULATOR_TOKENS):
            return {
                "refdes": ref,
                "tier": "BEHAVIORAL_MACROMODEL",
                "detail": f"Pin-bound power-stage macromodel for '{val}'",
            }
        return {
            "refdes": ref,
            "tier": "UNSUPPORTED",
            "detail": f"Digital/mixed-signal IC '{val}' — modeled only via power-pin load / uncoupled I/O",
        }
    if ref.startswith(("J", "P", "H", "TP")):
        return {
            "refdes": ref,
            "tier": "UNSUPPORTED",
            "detail": f"Connector/header '{ref}' ({val}) acts as external interface net",
        }
    return {
        "refdes": ref,
        "tier": "UNSUPPORTED",
        "detail": f"No SPICE primitive mapped for component '{ref}' ({val})",
    }


def _find_pin_node(binds: list[dict[str, str]], *keywords: str) -> str | None:
    for pn in binds:
        pname = (pn.get("pin_name") or "").upper()
        if any(k in pname for k in keywords):
            return _spice_node(pn["net_name"])
    return None


def _estimate_fb_vout(
    fb_node: str,
    resistors: list[tuple[str, str, str, float]],
    out_candidates: set[str],
    vref_v: float,
) -> tuple[float, str | None]:
    """Derives regulation target directly from feedback resistor divider in HW-IR."""
    r_top_val: float | None = None
    r_bot_val: float | None = None
    top_rail: str | None = None
    for _ref, n1, n2, ohm in resistors:
        if fb_node in (n1, n2):
            other = n2 if n1 == fb_node else n1
            if other == "0":
                r_bot_val = ohm
            elif other in out_candidates or other != fb_node:
                r_top_val = ohm
                top_rail = other
    if r_top_val and r_bot_val and r_bot_val > 0:
        return vref_v * (1.0 + (r_top_val / r_bot_val)), top_rail
    return 3.3, next(iter(out_candidates), None)


_CU_RESISTIVITY_OHM_M = 1.68e-8
_CU_1OZ_THICKNESS_M = 35e-6
_MICROSTRIP_H_M = 2.0e-4
_BOARD_THICKNESS_IN = 1.6 / 25.4


def extract_hwir_net_parasitics(con: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Compute per-net copper trace R (ohm) and trace+via L (nH) from HW-IR geometry."""
    net_names: dict[str, str] = {}
    try:
        for row in con.execute("SELECT id, name FROM nets").fetchall():
            net_names[str(row[0])] = _spice_node(str(row[1]))
    except sqlite3.Error:
        return {}

    summary: dict[str, dict[str, Any]] = {}

    def _entry(net: str) -> dict[str, Any]:
        return summary.setdefault(
            net,
            {"r_ohm": 0.0, "l_nh": 0.0, "length_mm": 0.0, "trace_count": 0, "via_count": 0},
        )

    try:
        trace_rows = con.execute(
            "SELECT net_id, x1_nm, y1_nm, x2_nm, y2_nm, width_nm FROM traces"
        ).fetchall()
    except sqlite3.Error:
        trace_rows = []

    for net_id, x1, y1, x2, y2, w_nm in trace_rows:
        sp_net = net_names.get(str(net_id))
        if not sp_net:
            continue
        length_m = math.hypot(int(x2) - int(x1), int(y2) - int(y1)) * 1e-9
        if length_m <= 0.0:
            continue
        width_m = max(int(w_nm or 200_000), 50_000) * 1e-9
        r_seg = _CU_RESISTIVITY_OHM_M * length_m / (width_m * _CU_1OZ_THICKNESS_M)
        ratio = max(1.5, (2.0 * _MICROSTRIP_H_M) / (width_m + _CU_1OZ_THICKNESS_M))
        l_seg_nh = 200.0 * length_m * math.log(ratio)
        ent = _entry(sp_net)
        ent["r_ohm"] += r_seg
        ent["l_nh"] += l_seg_nh
        ent["length_mm"] += length_m * 1e3
        ent["trace_count"] += 1

    try:
        via_rows = con.execute("SELECT net_id, drill_nm FROM vias").fetchall()
    except sqlite3.Error:
        via_rows = []

    for net_id, drill_nm in via_rows:
        sp_net = net_names.get(str(net_id))
        if not sp_net:
            continue
        d_in = max(int(drill_nm or 300_000), 150_000) * 1e-6 / 25.4
        l_via_nh = 5.08 * _BOARD_THICKNESS_IN * (math.log((4.0 * _BOARD_THICKNESS_IN) / d_in) + 1.0)
        ent = _entry(sp_net)
        ent["l_nh"] += max(0.05, l_via_nh)
        ent["via_count"] += 1

    for ent in summary.values():
        ent["r_ohm"] = round(ent["r_ohm"], 6)
        ent["l_nh"] = round(ent["l_nh"], 4)
        ent["length_mm"] = round(ent["length_mm"], 4)
    return summary


def compile_hwir_to_spice(
    con: sqlite3.Connection | None,
    *,
    mode: str = "tran",
    fault_type: str = "none",
    v_in_override: float | None = None,
    c_out_override_uf: float | None = None,
    l_override_uh: float | None = None,
    r_load_override_ohm: float | None = None,
    include_parasitics: bool = True,
    inject_parasitic_elements: bool = False,
) -> dict[str, Any]:
    """Compiles full HW-IR component & pin-net topology into a genuine ngspice deck."""
    if con is None:
        raise InternalSchemaError(
            "VD_INTERNAL_SCHEMA_ERROR: SPICE compilation requires active HW-IR database connection"
        )
    assert_core_schema(con)

    comps = fetch_components(con)
    nets = fetch_net_specs(con)
    pin_nets = fetch_component_pin_nets(con)

    pins_by_ref: dict[str, list[dict[str, str]]] = {}
    for pn in pin_nets:
        pins_by_ref.setdefault(pn["refdes"], []).append(pn)

    net_uuid_map: dict[str, str] = {}
    for n in nets:
        sp_n = _spice_node(n["name"])
        if sp_n not in net_uuid_map:
            net_uuid_map[sp_n] = n["id"]

    cards: list[str] = []
    fidelity_badges: list[dict[str, str]] = []
    generic_models_needed: set[str] = set()
    unsupported_refs: list[str] = []
    warnings: list[str] = []
    macromodel_assumptions: list[dict[str, Any]] = []

    distinct_ground_domains = sorted(
        {
            _spice_node(n["name"])
            for n in nets
            if _spice_node(n["name"]) in _SPLIT_RETURN_TOKENS
        }
    )

    # Read optional PEC net current constraints if present
    pec_net_max_ma: dict[str, int] = {}
    try:
        for row in con.execute(
            "SELECT n.name, p.max_current_ma FROM pec_net_constraints p JOIN nets n ON n.id = p.net_id WHERE p.max_current_ma IS NOT NULL"
        ).fetchall():
            pec_net_max_ma[_spice_node(str(row[0]))] = int(row[1])
    except sqlite3.Error:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 316)

    # Collect passive resistors first so regulator feedback divider math uses real R values
    resistor_info: list[tuple[str, str, str, float]] = []
    regulators: list[tuple[dict[str, Any], list[dict[str, str]]]] = []
    driven_sw_nodes: set[str] = set()
    inductor_targets: dict[str, list[str]] = {}

    for c in comps:
        ref = re.sub(r"[^a-zA-Z0-9_]", "_", c["refdes"].strip())
        val = c["value_str"]
        binds = pins_by_ref.get(c["refdes"], [])
        if ref.upper().startswith("R") and len(binds) >= 2:
            n1 = _spice_node(binds[0]["net_name"])
            n2 = _spice_node(binds[1]["net_name"])
            tok = _parse_passive_token(val, "R") or (
                f"{c['params']['r_ohm']}" if "r_ohm" in (c.get("params") or {}) else "1k"
            )
            ohm = _tok_to_float(tok) or 1000.0
            resistor_info.append((ref, n1, n2, ohm))
        elif ref.upper().startswith("L") and len(binds) >= 2:
            n1 = _spice_node(binds[0]["net_name"])
            n2 = _spice_node(binds[1]["net_name"])
            inductor_targets.setdefault(n1, []).append(n2)
            inductor_targets.setdefault(n2, []).append(n1)
        elif classify_component_fidelity(c)["tier"] == "BEHAVIORAL_MACROMODEL":
            regulators.append((c, binds))
            sw_n = _find_pin_node(binds, "SW", "LX", "PH", "OUT")
            if sw_n and sw_n != "0":
                driven_sw_nodes.add(sw_n)

    # Identify downstream regulated output rail(s) reached from regulator SW -> inductor -> rail
    regulated_rails: set[str] = set()
    for sw_n in driven_sw_nodes:
        for downstream in inductor_targets.get(sw_n, []):
            if downstream not in ("0", sw_n):
                regulated_rails.add(downstream)

    # Identify input supply node(s) — never emit stiff DC sources on regulated downstream rails
    emitted_sources: set[str] = set()
    primary_vin_node: str | None = None
    primary_vin_v: float = float(v_in_override if v_in_override is not None else 12.0)

    for _c, binds in regulators:
        vin_n = _find_pin_node(binds, "VIN", "PVIN", "IN", "VCC", "VDD")
        if vin_n and vin_n != "0":
            primary_vin_node = vin_n
            break

    for n in nets:
        raw_n = n["name"]
        sp_n = _spice_node(raw_n)
        if sp_n == "0" or sp_n in emitted_sources or sp_n in regulated_rails or sp_n in driven_sw_nodes:
            continue
        nu = raw_n.upper()
        is_explicit_in = (sp_n == primary_vin_node) or any(k in nu for k in _INPUT_SUPPLY_TOKENS)
        is_unregulated_pwr = (
            not regulators
            and n["signal_role"] in ("power", "power_rail")
            and (n["nominal_voltage_v"] or 0.0) > 0.0
        )
        if not (is_explicit_in or is_unregulated_pwr):
            continue
        vnom = (
            float(v_in_override)
            if (is_explicit_in and v_in_override is not None)
            else float(n["nominal_voltage_v"] or 12.0)
        )
        if fault_type == "overvoltage" and vnom > 0:
            vnom *= 2.0
        elif fault_type == "reverse_polarity":
            vnom = -abs(vnom)
        if is_explicit_in and primary_vin_node is None:
            primary_vin_node = sp_n
        if sp_n == primary_vin_node:
            primary_vin_v = vnom
        if fault_type == "brownout_dip":
            cards.append(f"V_{sp_n} {sp_n} 0 PWL(0 {vnom:.3f} 20u {vnom * 0.45:.3f} 60u {vnom:.3f}) AC 1")
        else:
            cards.append(f"V_{sp_n} {sp_n} 0 DC {vnom:.3f} AC 1")
        emitted_sources.add(sp_n)

    if primary_vin_node is None:
        primary_vin_node = next(iter(emitted_sources), "vin_12v")
    if primary_vin_node not in emitted_sources:
        v_eff = primary_vin_v
        if fault_type == "overvoltage" and v_eff > 0:
            v_eff *= 2.0
        elif fault_type == "reverse_polarity":
            v_eff = -abs(v_eff)
        primary_vin_v = v_eff
        cards.append(f"V_{primary_vin_node} {primary_vin_node} 0 DC {v_eff:.3f} AC 1")
        emitted_sources.add(primary_vin_node)

    # Pick which capacitor C* on a regulated output rail corresponds to C_out override
    c_out_override_target: str | None = None
    if c_out_override_uf is not None:
        best_score = -1.0
        for c in comps:
            if not c["refdes"].upper().startswith("C"):
                continue
            binds = pins_by_ref.get(c["refdes"], [])
            cnets = {_spice_node(b["net_name"]) for b in binds}
            on_reg = bool(cnets & regulated_rails)
            tok = _parse_passive_token(c["value_str"], "C") or "100n"
            cap_f = _tok_to_float(tok) or 0.0
            score = (1000.0 if on_reg else 0.0) + cap_f * 1e6 + (10.0 if c["refdes"].upper() in ("C3", "COUT") else 0.0)
            if score > best_score:
                best_score = score
                c_out_override_target = c["refdes"].upper()

    primary_output_node: str | None = next(iter(sorted(regulated_rails)), None)

    for c in comps:
        ref_raw = c["refdes"].strip()
        ref = re.sub(r"[^a-zA-Z0-9_]", "_", ref_raw)
        val = c["value_str"]
        params = c.get("params") or {}
        binds = pins_by_ref.get(c["refdes"], [])
        badge = classify_component_fidelity(c)
        fidelity_badges.append(badge)
        ru = ref.upper()

        if ru.startswith(("R", "C", "L")):
            if len(binds) < 2:
                cards.append(f"* {ref} ({val}): fewer than 2 pin bindings in HW-IR, left open")
                continue
            n1 = _spice_node(binds[0]["net_name"])
            n2 = _spice_node(binds[1]["net_name"])
            if n1 == n2:
                cards.append(f"* {ref} ({val}): shorted pin nets ({n1}), omitted")
                continue
            if ru.startswith("R"):
                tok = _parse_passive_token(val, "R") or (f"{params['r_ohm']}" if "r_ohm" in params else "1k")
                cards.append(f"R_{ref} {n1} {n2} {tok}")
            elif ru.startswith("C"):
                if c_out_override_uf is not None and ru == c_out_override_target:
                    tok = f"{c_out_override_uf:.3f}u"
                else:
                    tok = _parse_passive_token(val, "C") or (
                        f"{params['c_nom_uf']}u" if "c_nom_uf" in params else "100n"
                    )
                esr = float(params.get("esr_ohm", 0.012))
                esr_n = f"esr_{ref.lower()}"
                cards.append(f"C_{ref} {n1} {esr_n} {tok}")
                cards.append(f"R_{ref}_esr {esr_n} {n2} {esr:.4f}")
            else:
                on_sw = bool({n1, n2} & driven_sw_nodes)
                if l_override_uh is not None and (on_sw or ru in ("L1", "LOUT")):
                    tok = f"{l_override_uh:.3f}u"
                else:
                    tok = _parse_passive_token(val, "L") or (
                        f"{params['l_uh']}u" if "l_uh" in params else "4.7u"
                    )
                dcr = float(params.get("dcr_ohm", 0.045))
                dcr_n = f"dcr_{ref.lower()}"
                cards.append(f"R_{ref}_dcr {n1} {dcr_n} {dcr:.4f}")
                cards.append(f"L_{ref} {dcr_n} {n2} {tok}")
        elif ru.startswith("D"):
            if len(binds) >= 2:
                n1 = _spice_node(binds[0]["net_name"])
                n2 = _spice_node(binds[1]["net_name"])
                generic_models_needed.add("D")
                cards.append(f"D_{ref} {n1} {n2} VD_GEN_D")
            else:
                cards.append(f"* D_{ref} ({val}): insufficient pin bindings")
        elif badge["tier"] == "BEHAVIORAL_MACROMODEL":
            sw_n = _find_pin_node(binds, "SW", "LX", "PH", "OUT") or "sw"
            gnd_n = _find_pin_node(binds, "GND", "VSS") or "0"
            fb_n = _find_pin_node(binds, "FB", "ADJ")
            vref_v = float(params.get("v_ref_v", 0.596 if "TPS54" in val.upper() else 0.8))
            if fb_n:
                target_v, fb_rail = _estimate_fb_vout(fb_n, resistor_info, regulated_rails, vref_v)
                if fb_rail and primary_output_node is None:
                    primary_output_node = fb_rail
            else:
                target_v = 3.3
            out_n = primary_output_node or "3_3v"
            duty = min(0.95, max(0.05, target_v / max(3.5, abs(primary_vin_v))))
            raw_fsw = params.get("f_sw_hz") or params.get("switching_freq_hz") or params.get("fsw_hz")
            if raw_fsw is not None and float(raw_fsw) > 0:
                f_sw_hz = float(raw_fsw)
                macromodel_assumptions.append({"refdes": ref, "parameter": "f_sw_hz", "value": f_sw_hz, "source": "hwir_params"})
            else:
                f_sw_hz = 500_000.0
                macromodel_assumptions.append({"refdes": ref, "parameter": "f_sw_hz", "value": f_sw_hz, "source": "default_assumed"})
                warnings.append(f"{ref}: f_sw_hz absent in params_json; assumed 500 kHz for macromodel")
            period_us = 1e6 / f_sw_hz
            ton_us = duty * period_us
            tr_ns = min(40.0, period_us * 1000.0 * 0.02)

            if fault_type == "reverse_polarity" and mode == "fault":
                sw_expr = "DC -0.45 AC 0"
            elif mode == "op":
                sw_expr = f"DC {duty * max(0.0, primary_vin_v):.3f} AC 1"
            elif mode == "ac":
                sw_expr = f"DC {target_v:.3f} AC 1"
            else:
                sw_expr = (
                    f"PULSE(0 {max(0.1, primary_vin_v):.3f} 0 {tr_ns:.2f}n {tr_ns:.2f}n "
                    f"{ton_us:.4f}u {period_us:.4f}u)"
                )

            raw_rload = params.get("r_load_ohm") or params.get("load_resistance_ohm")
            raw_iload = params.get("i_load_a")
            pec_ma = pec_net_max_ma.get(out_n)
            if r_load_override_ohm is not None:
                r_load = float(r_load_override_ohm)
                macromodel_assumptions.append({"refdes": ref, "parameter": "r_load_ohm", "value": r_load, "source": "override"})
            elif raw_rload is not None and float(raw_rload) > 0:
                r_load = float(raw_rload)
                macromodel_assumptions.append({"refdes": ref, "parameter": "r_load_ohm", "value": r_load, "source": "hwir_params"})
            elif raw_iload is not None and float(raw_iload) > 0:
                r_load = max(0.1, target_v / float(raw_iload))
                macromodel_assumptions.append({"refdes": ref, "parameter": "r_load_ohm", "value": r_load, "source": "hwir_i_load_a"})
            elif pec_ma and pec_ma > 0:
                r_load = max(0.1, target_v / (pec_ma / 1000.0))
                macromodel_assumptions.append({"refdes": ref, "parameter": "r_load_ohm", "value": r_load, "source": "pec_net_constraints"})
            else:
                r_load = 2.2
                macromodel_assumptions.append({"refdes": ref, "parameter": "r_load_ohm", "value": r_load, "source": "default_assumed"})
                warnings.append(f"{ref}: r_load_ohm absent in params_json/PEC; assumed 2.2 ohm")

            raw_istep = params.get("i_step_a")
            i_step_a = float(raw_istep) if raw_istep is not None else 0.35
            if raw_istep is None and mode in ("tran", "fault"):
                macromodel_assumptions.append({"refdes": ref, "parameter": "i_step_a", "value": i_step_a, "source": "default_assumed"})

            cards.append(
                f"* Pin-Bound Regulator Macromodel {ref} ({val}) VIN={primary_vin_node} SW={sw_n} OUT={out_n} Vtarget={target_v:.3f}V Fsw={f_sw_hz:.0f}Hz"
            )
            cards.append(f"V_{ref}_sw {sw_n} {gnd_n} {sw_expr}")
            cards.append(f"R_{ref}_load {out_n} {gnd_n} {r_load:.3f}")
            if mode in ("tran", "fault"):
                cards.append(f"I_{ref}_step {out_n} {gnd_n} PULSE(0 {i_step_a:.3f} 280u 200n 200n 20u 80u)")
        elif ru.startswith("U"):
            unsupported_refs.append(ref)
            vdd_n = _find_pin_node(binds, "VDD", "VCC", "3V3", "VIN")
            gnd_n = _find_pin_node(binds, "VSS", "GND") or "0"
            if vdd_n and vdd_n != "0":
                if primary_output_node is None and vdd_n != primary_vin_node:
                    primary_output_node = vdd_n
                raw_vdd_r = params.get("vdd_load_ohm")
                pd_mw = float(c.get("power_diss_mw") or 0.0)
                if raw_vdd_r is not None and float(raw_vdd_r) > 0:
                    ic_load_r = float(raw_vdd_r)
                elif pd_mw > 0:
                    nom_v = next((float(n["nominal_voltage_v"]) for n in nets if _spice_node(n["name"]) == vdd_n and n.get("nominal_voltage_v")), 3.3)
                    ic_load_r = max(1.0, (nom_v * nom_v) / (pd_mw / 1000.0))
                else:
                    ic_load_r = 120.0
                    warnings.append(f"{ref}: IC power dissipation unspecified; assumed {ic_load_r:.1f} ohm rail load")
                cards.append(f"R_{ref}_vdd_load {vdd_n} {gnd_n} {ic_load_r:.3f}")
            cards.append(
                f"* {ref} ({val}): digital/mixed-signal IC — power pin {vdd_n or 'none'} modeled as load; signal pins uncoupled"
            )
        else:
            unsupported_refs.append(ref)
            cards.append(f"* UNSUPPORTED_MODEL {ref} ({val})")

    if primary_output_node is None:
        primary_output_node = next((n for n in net_uuid_map if n not in ("0", primary_vin_node)), primary_vin_node)

    if fault_type == "short_circuit" and primary_output_node:
        cards.append(f"Rfault_short {primary_output_node} 0 0.02")

    parasitic_summary = extract_hwir_net_parasitics(con) if include_parasitics else {}
    if parasitic_summary:
        cards.append("* PARASITIC_COUPLED_RL (extracted from HW-IR traces & vias)")
        for pnet, pvals in sorted(parasitic_summary.items()):
            cards.append(
                f"* PARASITIC_NET {pnet} R={pvals['r_ohm']:.6f}ohm L={pvals['l_nh']:.4f}nH "
                f"traces={pvals['trace_count']} vias={pvals['via_count']}"
            )
            if inject_parasitic_elements and pnet != "0" and pvals["r_ohm"] > 0:
                mid = f"{pnet}_par_mid"
                cards.append(f"R_par_{pnet} {pnet} {mid} {max(pvals['r_ohm'], 1e-4):.6f}")
                cards.append(f"L_par_{pnet} {mid} {pnet}_par {max(pvals['l_nh'], 0.05):.4f}n")

    model_cards = []
    if "D" in generic_models_needed:
        model_cards.append(".model VD_GEN_D D(Is=1e-9 Rs=0.08 N=1.5 BV=40)")

    analysis_cmd = ".op" if mode == "op" else (".ac dec 25 100 10meg" if mode == "ac" else ".tran 80n 360u")

    deck = "\n".join([
        f"* Vajra-Dhir Genuine HW-IR Circuit-Graph SPICE Netlist (Mode: {mode}, Fault: {fault_type})",
        ".option reltol=0.002",
        *model_cards,
        *cards,
        analysis_cmd,
        ".end",
        "",
    ])

    # Check whether split return domains (agnd/dgnd/pgnd/vss) have a DC path to global '0'
    adj: dict[str, set[str]] = {}
    for _ref, rn1, rn2, _ohm in resistor_info:
        adj.setdefault(rn1, set()).add(rn2)
        adj.setdefault(rn2, set()).add(rn1)
    for ln1, neighbors in inductor_targets.items():
        for ln2 in neighbors:
            adj.setdefault(ln1, set()).add(ln2)
            adj.setdefault(ln2, set()).add(ln1)
    reachable_from_gnd: set[str] = {"0"}
    stack = ["0"]
    while stack:
        cur_n = stack.pop()
        for nxt in adj.get(cur_n, ()):
            if nxt not in reachable_from_gnd:
                reachable_from_gnd.add(nxt)
                stack.append(nxt)
    floating_return_domains = [d for d in distinct_ground_domains if d not in reachable_from_gnd]
    for dom in floating_return_domains:
        warnings.append(f"SPLIT_GROUND_NO_STAR_TIE: domain '{dom}' has no explicit return bridge to '0'")

    return {
        "netlist": deck,
        "mode": mode,
        "fault_type": fault_type,
        "primary_output_node": primary_output_node,
        "net_uuid_map": net_uuid_map,
        "distinct_ground_domains": distinct_ground_domains,
        "floating_return_domains": floating_return_domains,
        "macromodel_assumptions": macromodel_assumptions,
        "warnings": warnings,
        "fidelity_badges": fidelity_badges,
        "unsupported_components": unsupported_refs,
        "has_unsupported": len(unsupported_refs) > 0,
        "component_count": len(comps),
        "compiled_cards_count": len(cards),
        "parasitic_extraction_included": bool(parasitic_summary),
        "parasitic_summary": parasitic_summary,
    }
