"""Differential Root-Cause Hardware Failure Debugger with Falsification Tests (<220 LOC)."""

from __future__ import annotations

from typing import Any, Dict, List


def diagnose_failure_symptom(symptom: str, *, rail_voltage_v: float | None = None, measured_v: float | None = None) -> Dict[str, Any]:
    """Ranks root-cause failure hypotheses with explicit bench falsification tests."""
    low = (symptom or "").lower()
    hypotheses: List[Dict[str, Any]] = []

    if "oscillat" in low or "ripple" in low or "droop" in low or "instab" in low:
        hypotheses.extend([
            {
                "rank": 1,
                "hypothesis": "Output MLCC DC-bias capacitance collapse starving control loop phase margin",
                "confidence_pct": 84,
                "falsification_test": "Solder 22uF X7R electrolytic/ceramic temporarily across VOUT close to L1; if oscillation stops or ripple drops >50%, hypothesis is confirmed.",
                "expected_if_true": "Ripple drops < 40 mVpp under step load",
                "expected_if_false": "Oscillation frequency unchanged -> check SW bootstrap or GND return",
            },
            {
                "rank": 2,
                "hypothesis": "Split GND return / noisy FB divider trace picking up SW node switching dv/dt",
                "confidence_pct": 68,
                "falsification_test": "Probe FB pin directly with spring-ground barrel (<10mm); check for >150mVpp switching spikes synchronous with SW rising edge.",
                "expected_if_true": "High-frequency ringing on FB matches SW edge",
                "expected_if_false": "Clean FB DC waveform -> check inductor saturation",
            },
        ])
    elif "no power" in low or "0v" in low or "dead" in low or "usb" in low:
        hypotheses.extend([
            {
                "rank": 1,
                "hypothesis": "Missing/shared 5.1 kOhm pulldown resistors on USB-C CC1/CC2 blocking VBUS negotiation",
                "confidence_pct": 90,
                "falsification_test": "Measure VBUS pad and CC1/CC2 resistance to GND with DMM unpowered.",
                "expected_if_true": "CC1 or CC2 shows open circuit (>100k) or shorted together -> source withhold 5V VBUS",
                "expected_if_false": "Both CC1 & CC2 read ~5.1k to GND -> test VBUS with USB-A-to-C legacy cable",
            },
            {
                "rank": 2,
                "hypothesis": "Rail short circuit to GND or reversed protection diode clamping supply",
                "confidence_pct": 75,
                "falsification_test": "Measure resistance VBUS->GND and VOUT->GND before powering; apply 3.3V current-limited bench PSU @ 100mA.",
                "expected_if_true": "Resistance < 5 Ohm or PSU enters CC current limit immediately",
                "expected_if_false": "Resistance > 500 Ohm -> check EN pullup / solder bridge on IC",
            },
        ])
    else:
        hypotheses.append({
            "rank": 1,
            "hypothesis": "Supply rail under-voltage, thermal foldback, or unstrapped boot/reset pin",
            "confidence_pct": 65,
            "falsification_test": "Measure all rail voltages and NRST/BOOT0 levels with current-limited bench supply.",
            "expected_if_true": "NRST stuck low (<0.8V) or rail sags >10%",
            "expected_if_false": "All rails & reset clean -> inspect clock crystal startup / SWD wiring",
        })

    delta_v = round(measured_v - rail_voltage_v, 4) if (rail_voltage_v is not None and measured_v is not None) else None
    return {
        "ok": True,
        "epistemic_class": "INFERRED",
        "symptom": symptom,
        "measured_delta_v": delta_v,
        "ranked_hypotheses": hypotheses,
    }
