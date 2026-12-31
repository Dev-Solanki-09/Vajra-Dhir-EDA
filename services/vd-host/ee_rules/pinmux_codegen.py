"""S8.05 — Real Z3 SAT/SMT pinmux solver & synchronized C (`board_pins.h`) + Rust (`board_pins.rs`) codegen."""

from __future__ import annotations

import re

import z3

from adapters.common import AdapterError


def _ident(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", raw).upper()


def solve_pinmux_z3(
    signals: dict[str, list[str]],  # signal_name -> list of allowed MCU pin names
    *,
    locked_pins: dict[str, str] | None = None,  # signal_name -> required pin name
) -> dict[str, str]:
    """Solve conflict-free bijective pinmux assignment via Z3 Distinct + domain constraints."""
    if not signals:
        raise AdapterError("INVALID_SCHEMA", "signals map must be non-empty")
    all_pins = sorted({p for allowed in signals.values() for p in allowed})
    pin_to_idx = {p: idx for idx, p in enumerate(all_pins)}

    solver = z3.Solver()
    vars_by_sig: dict[str, z3.ArithRef] = {}
    for sig, allowed in sorted(signals.items()):
        if not allowed:
            raise AdapterError("INVALID_SCHEMA", f"Signal {sig!r} has zero allowed MCU pins")
        v = z3.Int(f"pin_{_ident(sig)}")
        vars_by_sig[sig] = v
        solver.add(z3.Or(*[v == pin_to_idx[p] for p in allowed]))
        if locked_pins and sig in locked_pins:
            req = locked_pins[sig]
            if req not in pin_to_idx:
                raise AdapterError("INVALID_SCHEMA", f"Locked pin {req!r} unknown for signal {sig!r}")
            solver.add(v == pin_to_idx[req])

    solver.add(z3.Distinct(*vars_by_sig.values()))
    if solver.check() != z3.sat:
        raise AdapterError("INVALID_SCHEMA", "PINMUX_UNSAT: no conflict-free MCU pin assignment exists")
    model = solver.model()
    return {sig: all_pins[model[v].as_long()] for sig, v in sorted(vars_by_sig.items())}


def generate_board_pins_c_header(assignment: dict[str, str], *, project_tag: str = "VAJRA_BOARD") -> str:
    """Emit deterministic C HAL header `board_pins.h` synchronized with Z3 pinmux output."""
    guard = f"{_ident(project_tag)}_PINS_H"
    lines = [
        "/* Auto-generated from Z3 pinmux_z3 solver (S8.05) — do not hand-edit. */",
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
    ]
    for sig, pin in sorted(assignment.items()):
        lines.append(f'#define PIN_{_ident(sig)} "{pin}"')
    lines.extend(["", f"#endif /* {guard} */", ""])
    return "\n".join(lines)


def generate_board_pins_rust(assignment: dict[str, str]) -> str:
    """Emit deterministic Rust HAL module `board_pins.rs` synchronized with Z3 pinmux output."""
    lines = ["//! Auto-generated from Z3 pinmux_z3 solver (S8.05) — do not hand-edit.", ""]
    for sig, pin in sorted(assignment.items()):
        lines.append(f'pub const PIN_{_ident(sig)}: &str = "{pin}";')
    lines.append("")
    return "\n".join(lines)
