"""Requirement Decomposition, DFMEA Table Synthesis & Conservative MTBF Estimator (<300 LOC)."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List


def decompose_system_spec(prompt: str, *, ambient_temp_c: float | None = None) -> Dict[str, Any]:
    """Deterministically decomposes an engineering prompt into power rails, blocks, interfaces, and UNKNOWNs."""
    text = (prompt or "").strip()
    low = text.lower()
    subsystems: List[Dict[str, Any]] = []
    rails: List[Dict[str, Any]] = [{"net": "GND", "voltage_v": 0.0, "role": "reference"}]
    interfaces: List[str] = []
    open_unknowns: List[str] = []

    if "usb" in low or "type-c" in low or "5v" in low or "12v" in low or "pd" in low:
        v_in = 20.0 if "pd" in low or "20v" in low else (12.0 if "12v" in low else 5.0)
        rails.append({"net": "VBUS", "voltage_v": v_in, "role": "power_input"})
        subsystems.append({"id": "blk_power_in", "name": "Input Protection & USB-C/PD", "notes": "Add CC1/CC2 5.1k + TVS + reverse-current guard"})
    if "3.3v" in low or "3v3" in low or "buck" in low or "ldo" in low or "mcu" in low:
        rails.append({"net": "VOUT_3V3", "voltage_v": 3.3, "role": "logic_rail"})
        subsystems.append({"id": "blk_reg_3v3", "name": "3.3V Step-Down / LDO Stage", "notes": "Verify inductor Isat, X7R DC-bias derating, and loop phase margin"})
    if any(k in low for k in ("stm32", "esp32", "rp2040", "mcu", "nrf")):
        subsystems.append({"id": "blk_mcu", "name": "MCU Core & SWD Debug", "notes": "Dedicated 100nF per VDD pin, crystal load caps, NRST pullup"})
    if "i2c" in low:
        interfaces.append("I2C")
    if "spi" in low:
        interfaces.append("SPI")
    if "can" in low:
        interfaces.append("CAN")
    if "uart" in low or "rs485" in low:
        interfaces.append("UART")

    if "ma" not in low and "a " not in low and "amp" not in low:
        open_unknowns.append("Peak load current budget per rail not specified (required for trace width & thermal checks)")
    if ambient_temp_c is None:
        open_unknowns.append("Maximum ambient operating temperature not specified")

    return {
        "ok": True,
        "epistemic_class": "INFERRED",
        "subsystems": subsystems,
        "power_rails": rails,
        "interfaces": interfaces,
        "open_unknowns": open_unknowns,
    }


def generate_dfmea_and_mtbf(con: sqlite3.Connection, *, ambient_temp_c: float = 35.0) -> Dict[str, Any]:
    """Generates per-component DFMEA failure modes and empirical MIL-HDBK-217F parts-count MTBF estimate."""
    rows = con.execute(
        "SELECT refdes, value_str, package_name, power_diss_mw, tj_max_c FROM components WHERE COALESCE(deleted, 0) = 0 ORDER BY refdes"
    ).fetchall()

    # Base failure rates in failures per 10^6 hours (FPMH, GB ground benign @ ~35C)
    base_fpmh = {
        "R": 0.0037,
        "C": 0.012,
        "L": 0.018,
        "D": 0.025,
        "Q": 0.045,
        "U": 0.120,
        "J": 0.080,
    }
    temp_factor = 1.0 + max(0.0, (ambient_temp_c - 25.0) * 0.025)

    dfmea_rows: List[Dict[str, Any]] = []
    total_fpmh = 0.0
    for ref, val, pkg, _pmw, tj_max in rows:
        r = str(ref or "X")
        kind = r[0].upper()
        lam = base_fpmh.get(kind, 0.03) * temp_factor
        total_fpmh += lam

        if kind == "C":
            fmode = "Dielectric short / DC-bias capacitance collapse"
            sev, occ, det = 8, 3, 4
            mit = "Maintain V_bias <= 50% V_rating and verify C_eff vs bias curve"
        elif kind == "R":
            fmode = "Thermal overload / open-circuit drift"
            sev, occ, det = 6, 2, 3
            mit = "Enforce <= 50% rated wattage derating"
        elif kind == "L":
            fmode = "Core saturation causing switch overcurrent"
            sev, occ, det = 8, 3, 4
            mit = "Ensure I_sat >= 1.4x peak inductor current"
        elif kind == "U":
            fmode = "Thermal shutdown / ESD pin latchup"
            sev, occ, det = 9, 3, 5
            mit = f"Thermal via array + ESD clamp; keep Tj well below {tj_max or 125}C"
        else:
            fmode = "Mechanical solder joint fatigue / intermittent pin"
            sev, occ, det = 6, 2, 4
            mit = "Verify IPC-7351 courtyard & fillet relief"

        dfmea_rows.append({
            "refdes": r,
            "value": str(val or ""),
            "package": str(pkg or ""),
            "failure_mode": fmode,
            "severity": sev,
            "occurrence": occ,
            "detection": det,
            "rpn": sev * occ * det,
            "mitigation": mit,
            "est_fpmh": round(lam, 5),
        })

    mtbf_hours = int(round(1_000_000.0 / total_fpmh)) if total_fpmh > 0 else 0
    return {
        "ok": True,
        "epistemic_class": "INFERRED",
        "method": "MIL-HDBK-217F Parts Count Estimate (GB environment)",
        "ambient_temp_c": ambient_temp_c,
        "component_count": len(dfmea_rows),
        "total_failure_rate_fpmh": round(total_fpmh, 4),
        "estimated_mtbf_hours": mtbf_hours,
        "dfmea": dfmea_rows,
    }
