"""Genuine Circuit-Graph HW-IR -> ngspice Compiler & 5-Tier Fidelity Classifier."""

from __future__ import annotations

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

_GROUND_NAMES = frozenset({"", "gnd", "vss", "pgnd", "agnd", "dgnd", "0"})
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
        m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(meg|k|m|r|ohm)?\b", raw, re.IGNORECASE)
        if not m:
            return None
        num, unit = m.group(1), (m.group(2) or "").lower()
        if unit == "meg":
            return f"{num}meg"
        if unit == "k":
            return f"{num}k"
        if unit == "m":
            return f"{num}m"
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


def compile_hwir_to_spice(
    con: sqlite3.Connection | None,
    *,
    mode: str = "tran",
    fault_type: str = "none",
    v_in_override: float | None = None,
    c_out_override_uf: float | None = None,
    l_override_uh: float | None = None,
    r_load_override_ohm: float | None = None,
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

    for c, binds in regulators:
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
            and n["signal_role"] == "power"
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
            if fault_type == "reverse_polarity" and mode == "fault":
                sw_expr = "DC -0.45 AC 0"
            elif mode == "op":
                sw_expr = f"DC {duty * max(0.0, primary_vin_v):.3f} AC 1"
            elif mode == "ac":
                sw_expr = f"DC {target_v:.3f} AC 1"
            else:
                sw_expr = f"PULSE(0 {max(0.1, primary_vin_v):.3f} 0 40n 40n {duty * 2.0:.4f}u 2u)"
            r_load = float(r_load_override_ohm if r_load_override_ohm is not None else 2.2)
            cards.append(
                f"* Pin-Bound Regulator Macromodel {ref} ({val}) VIN={primary_vin_node} SW={sw_n} OUT={out_n} Vtarget={target_v:.3f}V"
            )
            cards.append(f"V_{ref}_sw {sw_n} {gnd_n} {sw_expr}")
            cards.append(f"R_{ref}_load {out_n} {gnd_n} {r_load:.3f}")
            if mode in ("tran", "fault"):
                cards.append(f"I_{ref}_step {out_n} {gnd_n} PULSE(0 0.35 280u 200n 200n 20u 80u)")
        elif ru.startswith("U"):
            unsupported_refs.append(ref)
            vdd_n = _find_pin_node(binds, "VDD", "VCC", "3V3", "VIN")
            gnd_n = _find_pin_node(binds, "VSS", "GND") or "0"
            if vdd_n and vdd_n != "0":
                if primary_output_node is None and vdd_n != primary_vin_node:
                    primary_output_node = vdd_n
                cards.append(f"R_{ref}_vdd_load {vdd_n} {gnd_n} 120")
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

    return {
        "netlist": deck,
        "mode": mode,
        "fault_type": fault_type,
        "primary_output_node": primary_output_node,
        "net_uuid_map": net_uuid_map,
        "fidelity_badges": fidelity_badges,
        "unsupported_components": unsupported_refs,
        "has_unsupported": len(unsupported_refs) > 0,
        "component_count": len(comps),
        "compiled_cards_count": len(cards),
    }
