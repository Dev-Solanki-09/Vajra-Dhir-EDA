"""S7.02.a — Pint-enforced electrical rules: series-passive V propagation, MLCC DC-bias collapse,
resistor power derating, I2C pull-up RC rise time, and multi-driver / floating-pin checks.
"""

from __future__ import annotations

from typing import Any

import pint

from ee_rules import RuleFinding

UREG: pint.UnitRegistry[Any] = pint.UnitRegistry()

# Conservative MLCC DC-bias capacitance retention vs V_applied / V_rated fraction.
# Derived from typical Class I (C0G) and Class II (X7R / X5R) datasheet curves.
def mlcc_effective_ratio(dielectric: str, v_applied_v: float, v_rated_v: float) -> float:
    if v_rated_v <= 0:
        raise ValueError("MLCC v_rated_v must be positive")
    if v_applied_v < 0:
        raise ValueError("MLCC v_applied_v must be non-negative")
    frac = v_applied_v / v_rated_v
    d = dielectric.strip().upper()
    if d in ("C0G", "NP0"):
        return 0.99
    if d == "X7R":
        # ~100% at 0%, ~82% at 50%, ~52% at 80%, ~38% at 100%
        return max(0.20, 1.0 - 0.55 * (frac**1.35))
    if d == "X5R":
        # Steeper collapse: ~100% at 0%, ~68% at 50%, ~35% at 80%, ~22% at 100%
        return max(0.12, 1.0 - 0.78 * (frac**1.15))
    raise ValueError(f"Unsupported MLCC dielectric: {dielectric!r}")


def check_series_passive_voltage_propagation(
    source_v: float,
    series_drop_v: float,
    target_abs_max_v: float,
    target_ref: str,
    *,
    derating_margin: float = 0.90,
) -> list[RuleFinding]:
    """Propagate DC voltage across series passive (R / ferrite / diode) using Pint Volts."""
    v_src = source_v * UREG.volt
    v_drop = series_drop_v * UREG.volt
    v_abs_max = target_abs_max_v * UREG.volt
    v_pin = v_src - v_drop
    v_safe_limit = v_abs_max * derating_margin

    findings: list[RuleFinding] = []
    if v_pin > v_abs_max:
        findings.append(
            RuleFinding(
                rule_id="EE-ELEC-001",
                code="ERR_OVERVOLTAGE_PIN",
                severity="error",
                target=target_ref,
                message=f"Propagated pin voltage {v_pin.magnitude:.3f} V exceeds AbsMax {v_abs_max.magnitude:.3f} V",
                remediation="Insert level shifter, voltage divider, or clamp diode before IC pin.",
                uncertainty_band="±5% supply tolerance",
                details={"v_pin_v": float(v_pin.magnitude), "v_abs_max_v": float(v_abs_max.magnitude)},
            )
        )
    elif v_pin > v_safe_limit:
        findings.append(
            RuleFinding(
                rule_id="EE-ELEC-002",
                code="VOLTAGE_DERATING_MARGIN",
                severity="warning",
                target=target_ref,
                message=f"Pin voltage {v_pin.magnitude:.3f} V exceeds {int(derating_margin*100)}% derating ({v_safe_limit.magnitude:.3f} V)",
                remediation="Increase voltage headroom or verify worst-case rail tolerance.",
                uncertainty_band="±5% supply tolerance",
            )
        )
    return findings


def check_mlcc_dc_bias(
    refdes: str,
    dielectric: str,
    c_nominal_uf: float,
    v_applied_v: float,
    v_rated_v: float,
    *,
    min_effective_uf: float,
    max_voltage_ratio: float = 0.65,
) -> list[RuleFinding]:
    """Flag MLCC voltage overstress and DC-bias effective capacitance collapse (Pint uF/V)."""
    findings: list[RuleFinding] = []
    if c_nominal_uf <= 0 or min_effective_uf <= 0:
        raise ValueError("Capacitance values must be positive")
    ratio = v_applied_v / v_rated_v if v_rated_v > 0 else float("inf")
    if v_applied_v > v_rated_v:
        findings.append(
            RuleFinding(
                rule_id="EE-MLCC-001",
                code="MLCC_OVERVOLTAGE",
                severity="error",
                target=refdes,
                message=f"Applied {v_applied_v:.2f} V exceeds rated {v_rated_v:.2f} V",
                remediation=f"Upgrade {refdes} voltage rating to >= {v_applied_v / max_voltage_ratio:.1f} V.",
            )
        )
    elif ratio > max_voltage_ratio and dielectric.strip().upper() != "C0G":
        findings.append(
            RuleFinding(
                rule_id="EE-MLCC-002",
                code="MLCC_VOLTAGE_DERATING",
                severity="error",
                target=refdes,
                message=f"MLCC bias {ratio*100:.1f}% exceeds {max_voltage_ratio*100:.0f}% commercial/AEC-Q200 derating",
                remediation=f"Select higher V_rated (>= {v_applied_v / max_voltage_ratio:.1f} V) capacitor.",
            )
        )

    retention = mlcc_effective_ratio(dielectric, v_applied_v, v_rated_v)
    c_eff = (c_nominal_uf * retention) * UREG.microfarad
    c_min = min_effective_uf * UREG.microfarad
    if c_eff < c_min:
        findings.append(
            RuleFinding(
                rule_id="EE-MLCC-003",
                code="MLCC_DC_BIAS_COLLAPSE",
                severity="error",
                target=refdes,
                message=(
                    f"{dielectric} effective capacitance {c_eff.magnitude:.2f} uF "
                    f"({retention*100:.0f}% of {c_nominal_uf:.2f} uF @ {v_applied_v:.1f}V/{v_rated_v:.1f}V) "
                    f"< required {c_min.magnitude:.2f} uF"
                ),
                remediation="Use larger package/higher voltage rating or parallel X7R/C0G capacitors.",
                uncertainty_band="±15% DC-bias curve",
                details={"c_eff_uf": float(c_eff.magnitude), "retention": retention},
            )
        )
    return findings


def check_resistor_power_derating(
    refdes: str,
    resistance_ohm: float,
    voltage_across_v: float,
    rated_power_w: float,
    *,
    derating_factor: float = 0.50,
) -> list[RuleFinding]:
    """Verify resistor dissipation P = V^2 / R against derated wattage using Pint."""
    if resistance_ohm <= 0 or rated_power_w <= 0:
        raise ValueError("Resistance and rated power must be positive")
    v = voltage_across_v * UREG.volt
    r = resistance_ohm * UREG.ohm
    p_diss = ((v**2) / r).to(UREG.watt)
    p_lim = (rated_power_w * derating_factor) * UREG.watt
    if p_diss > p_lim:
        return [
            RuleFinding(
                rule_id="EE-RES-001",
                code="RESISTOR_POWER_EXCEEDED",
                severity="error",
                target=refdes,
                message=f"Resistor dissipates {p_diss.magnitude:.3f} W > derated limit {p_lim.magnitude:.3f} W",
                remediation="Increase package wattage rating or raise resistance value.",
            )
        ]
    return []


def check_i2c_pullup_rise_time(
    net: str,
    r_pullup_ohm: float,
    bus_cap_pf: float,
    *,
    max_rise_time_ns: float = 300.0,
) -> list[RuleFinding]:
    """Check I2C rise time t_r = 0.8473 * R_pu * C_bus (Fast-Mode limit 300 ns)."""
    if r_pullup_ohm <= 0 or bus_cap_pf <= 0:
        raise ValueError("Pull-up resistance and bus capacitance must be positive")
    r_pu = r_pullup_ohm * UREG.ohm
    c_bus = bus_cap_pf * UREG.picofarad
    t_rise = (0.8473 * r_pu * c_bus).to(UREG.nanosecond)
    limit = max_rise_time_ns * UREG.nanosecond
    if t_rise > limit:
        return [
            RuleFinding(
                rule_id="EE-I2C-001",
                code="I2C_RISE_TIME_TOO_SLOW",
                severity="error",
                target=net,
                message=f"I2C rise time {t_rise.magnitude:.1f} ns exceeds limit {limit.magnitude:.1f} ns",
                remediation=f"Lower pull-up below {(limit / (0.8473 * c_bus)).to(UREG.ohm).magnitude:.0f} ohm or reduce bus capacitance.",
            )
        ]
    return []


def check_digital_driver_conflicts(nets: dict[str, list[tuple[str, str]]]) -> list[RuleFinding]:
    """Detect multi-driver shorts (`OUTPUT`/`PWR_OUT`) and floating `INPUT` pins."""
    findings: list[RuleFinding] = []
    for net, members in sorted(nets.items()):
        pwr_outs = [ref for ref, kind in members if kind == "PWR_OUT"]
        outs = [ref for ref, kind in members if kind == "OUTPUT"]
        if len(pwr_outs) > 1:
            findings.append(
                RuleFinding(
                    rule_id="EE-NET-001",
                    code="PWR_OUT_CONFLICT",
                    severity="error",
                    target=net,
                    message=f"Multiple power outputs tied together: {pwr_outs}",
                    remediation="Separate rails or insert ideal-diode ORing controller.",
                )
            )
        if len(outs) > 1:
            findings.append(
                RuleFinding(
                    rule_id="EE-NET-002",
                    code="MULTI_DRIVER_CONFLICT",
                    severity="error",
                    target=net,
                    message=f"Multiple push-pull drivers on net: {outs}",
                    remediation="Convert to open-drain with pull-up or tristate mux.",
                )
            )
        if len(members) == 1 and members[0][1] == "INPUT":
            findings.append(
                RuleFinding(
                    rule_id="EE-NET-003",
                    code="FLOATING_INPUT_PIN",
                    severity="error",
                    target=members[0][0],
                    message=f"Digital input {members[0][0]} on {net} is undriven/floating",
                    remediation="Tie unused input to VDD/GND via pull resistor or drive from logic.",
                )
            )
    return findings
