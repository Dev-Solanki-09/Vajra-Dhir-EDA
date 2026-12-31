"""Part Vault pin-parity contract & electrical abs_max_mv safety checks."""

from __future__ import annotations

import re
from typing import Iterable

_MECH_PAD_RE = re.compile(r"^(?:MP|MH|SH|S|EP)\d*$", re.IGNORECASE)


def verify_part_pin_contract(
    *,
    symbol_pins: Iterable[str],
    footprint_pads: Iterable[str],
) -> None:
    """
    Verify symbol pins match electrical footprint pads, permitting mechanical/shield pads
    matching `^(?:MP|MH|SH|S|EP)\\d*$` while rejecting missing/extra electrical pads.
    """
    sym_set = {str(p).strip() for p in symbol_pins if str(p).strip()}
    elec_pads = {
        str(p).strip()
        for p in footprint_pads
        if str(p).strip() and not _MECH_PAD_RE.match(str(p).strip())
    }
    if sym_set != elec_pads:
        missing_in_fp = sorted(sym_set - elec_pads)
        extra_in_fp = sorted(elec_pads - sym_set)
        raise ValueError(
            f"PIN_PARITY_MISMATCH: symbol_pins({len(sym_set)}) != elec_pads({len(elec_pads)}); "
            f"missing={missing_in_fp}, extra={extra_in_fp}"
        )


def validate_pin_voltage(
    *,
    applied_mv: int,
    abs_max_mv: int,
    pin_name: str = "",
) -> None:
    """Reject any net voltage exceeding the pin's datasheet abs_max_mv rating."""
    if applied_mv > abs_max_mv:
        raise ValueError(
            f"ERR_OVERVOLTAGE_PIN: Pin '{pin_name}' applied {applied_mv} mV exceeds abs_max {abs_max_mv} mV"
        )
