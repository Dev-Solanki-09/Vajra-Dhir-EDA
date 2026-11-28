"""Conditional Firmware Co-Sync Guard — skips pure analog/passive boards without MCUs (<120 LOC)."""

from __future__ import annotations

import pathlib
import sqlite3
from typing import Any, Dict


def has_firmware_target(con: sqlite3.Connection, project_dir: pathlib.Path) -> Dict[str, Any]:
    """Returns True only if project contains a firmware/ dir or programmable IC/MCU."""
    fw_dir = project_dir / "firmware"
    if fw_dir.is_dir() and any(fw_dir.rglob("*")):
        return {"has_firmware": True, "reason": "firmware_dir_present"}

    rows = con.execute(
        "SELECT refdes, value_str, functional_group FROM components WHERE COALESCE(deleted, 0) = 0"
    ).fetchall()
    mcu_keywords = ("STM32", "ESP32", "RP2040", "NRF52", "NRF53", "ATMEGA", "PIC", "MCU", "FPGA", "CH32")
    for ref, val, grp in rows:
        txt = f"{ref} {val} {grp}".upper()
        if any(kw in txt for kw in mcu_keywords):
            return {"has_firmware": True, "reason": f"programmable_ic:{ref}:{val}"}

    return {"has_firmware": False, "reason": "pure_analog_or_passive_board"}
