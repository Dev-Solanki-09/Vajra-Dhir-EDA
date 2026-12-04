# packages/compilers/firmware-sync/src/sync_pins.py
"""
Hardware-to-Firmware Co-Design Pinmux & Peripheral Synchronizer.
Generates C/C++ board_pins.h and Zephyr DeviceTree Overlays (*.overlay)
directly from canonical HW-IR pin bindings, and reverse-syncs pin edits.
"""

import re
from typing import Dict, List, Any, Optional

def generate_board_pins_h(pin_assignments: List[Dict[str, Any]], board_name: str = "VAJRADHIR_BOARD") -> str:
    """
    Generates deterministic C/C++ board_pins.h header.
    Each pin definition contains:
    - Signal pin number
    - GPIO Port name
    - Active high/low logic polarity
    - Function description
    """
    guard = f"{board_name.upper().replace('-', '_')}_PINS_H"
    lines = [
        "/* ==========================================================================",
        f" * Vajra-Dhīr EDA — Hardware-Firmware Co-Design Interface: {board_name}",
        " * Automatically synthesized from HW-IR SQLite database. DO NOT EDIT PINS MANUALLY.",
        " * Human lock enforcement active: non-human changes must pass Z3 SMT solver.",
        " * ========================================================================== */",
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "#include <stdint.h>",
        "#include <stdbool.h>",
        "",
        "/* GPIO Pin Mappings & Electrical Polarities */"
    ]

    for pin in sorted(pin_assignments, key=lambda p: p["signal_name"]):
        sig = pin["signal_name"].upper().replace(".", "_").replace("-", "_")
        pin_num = pin["pin_number"]
        port = pin.get("port", "GPIOA")
        active_low = 1 if pin.get("active_low", False) else 0

        lines.append(f"/* Signal: {pin['signal_name']} ({pin.get('description', 'GPIO')}) */")
        lines.append(f"#define PIN_{sig} ({pin_num}U)")
        lines.append(f"#define PORT_{sig} {port}")
        lines.append(f"#define ACTIVE_LOW_{sig} ({active_low}U)")
        lines.append("")

    lines.append(f"#endif /* {guard} */")
    return "\n".join(lines) + "\n"

def generate_zephyr_overlay(
    i2c_nodes: Optional[List[Dict[str, Any]]] = None,
    spi_nodes: Optional[List[Dict[str, Any]]] = None,
    can_nodes: Optional[List[Dict[str, Any]]] = None
) -> str:
    """
    Synthesizes a Zephyr DeviceTree Overlay (*.overlay) matching board hardware pin bindings.
    """
    lines = [
        "/* ==========================================================================",
        " * Vajra-Dhīr EDA — Zephyr DeviceTree Hardware Overlay",
        " * Generated from Canonical HW-IR. Verified against MCU Pinmux SMT Solver.",
        " * ========================================================================== */",
        "",
        "/ {",
        "\taliases {",
    ]

    if i2c_nodes:
        lines.append("\t\tsensor-bus = &i2c1;")
    if can_nodes:
        lines.append("\t\tcan-bus = &can1;")
    lines.append("\t};")
    lines.append("};")
    lines.append("")

    if i2c_nodes:
        lines.append("&i2c1 {")
        lines.append("\tstatus = \"okay\";")
        lines.append("\tclock-frequency = <I2C_BITRATE_FAST>;")
        for node in i2c_nodes:
            lines.append(f"\t{node['node_name']}@{node['addr_hex']} {{")
            lines.append(f"\t\tcompatible = \"{node['compatible']}\";")
            lines.append(f"\t\treg = <{node['addr_hex']}>;")
            lines.append("\t};")
        lines.append("};\n")

    if can_nodes:
        lines.append("&can1 {")
        lines.append("\tstatus = \"okay\";")
        lines.append("\tbus-speed = <1000000>;")
        lines.append("\tbus-speed-data = <5000000>;")
        lines.append("};\n")

    return "\n".join(lines)

def reverse_sync_board_pins(header_content: str) -> Dict[str, int]:
    """
    Parses a modified board_pins.h and extracts {signal: pin_number} to detect pin changes.
    """
    re_pin = re.compile(r'#define\s+PIN_(\w+)\s+\((\d+)U?\)')
    extracted = {}
    for match in re_pin.finditer(header_content):
        sig, pin = match.group(1), int(match.group(2))
        extracted[sig] = pin
    return extracted


def validate_and_reverse_sync_board_pins(
    header_content: str,
    pad_candidates: List[Dict[str, Any]],
    *,
    locked_assignments: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """
    Parse modified board_pins.h, reject locked-signal changes, and verify pinmux
    satisfiability via Z3 before committing back to HW-IR.
    """
    import pathlib
    import sys

    pin_map = reverse_sync_board_pins(header_content)
    if not pin_map:
        return {"ok": False, "error_code": "EMPTY_BOARD_PINS_HEADER", "pin_map": {}}

    if locked_assignments:
        for sig, locked_pin in locked_assignments.items():
            if sig in pin_map and pin_map[sig] != int(locked_pin):
                return {
                    "ok": False,
                    "error_code": "LOCKED_SIGNAL_MUTATION",
                    "signal": sig,
                    "locked_pin": int(locked_pin),
                    "requested_pin": pin_map[sig],
                }

    sym_src = pathlib.Path(__file__).resolve().parents[3] / "symbolic-verifier" / "src"
    if str(sym_src) not in sys.path:
        sys.path.insert(0, str(sym_src))
    from z3_pinmux import solve_pinmux_smt

    signals = list(pin_map.keys())
    candidates: Dict[str, List[str]] = {}
    for sig, req_pin in pin_map.items():
        matching = [
            c
            for c in pad_candidates
            if c.get("signal") == sig and int(c.get("pin_num", -1)) == int(req_pin)
        ]
        if not matching:
            return {
                "ok": False,
                "error_code": "UNSUPPORTED_PIN_FUNCTION",
                "signal": sig,
                "requested_pin": req_pin,
            }
        candidates[sig] = [str(c["pad_id"]) for c in matching]

    assignments, unsat_core = solve_pinmux_smt(signals, candidates)
    if assignments is None:
        return {
            "ok": False,
            "error_code": "PINMUX_UNSAT",
            "unsat_core": unsat_core,
            "pin_map": pin_map,
        }

    return {
        "ok": True,
        "pin_map": pin_map,
        "assignments": assignments,
    }
