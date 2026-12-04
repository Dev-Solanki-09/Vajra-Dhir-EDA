# packages/dfm-dfa-safety/src/ipc2221_creepage.py
"""
Backward-compatible safety facade separating IPC-2221B air/laminate clearance
(`ipc2221_clearance.py`) from IEC 60664-1 surface creepage (`iec60664_creepage.py`).

Historically this file mixed both concepts; new callers should import from
`ipc2221_clearance` (clearances B1-B4) or `iec60664_creepage` (creepage PD/CTI).
"""

from iec60664_creepage import get_required_creepage_nm, verify_surface_creepage
from ipc2221_clearance import (
    IPC_2221B_B1_INTERNAL_NM,
    IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM,
    IPC_2221B_B3_EXTERNAL_UNCOATED_GT3050M_NM,
    IPC_2221B_B4_EXTERNAL_COATED_NM,
    IPC_2221_EXTERNAL_UNCOATED_NM,
    IPC_2221_INTERNAL_NM,
    get_required_clearance_nm,
    resolve_conductor_class,
    verify_trace_clearance,
)

__all__ = [
    "IPC_2221B_B1_INTERNAL_NM",
    "IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM",
    "IPC_2221B_B3_EXTERNAL_UNCOATED_GT3050M_NM",
    "IPC_2221B_B4_EXTERNAL_COATED_NM",
    "IPC_2221_EXTERNAL_UNCOATED_NM",
    "IPC_2221_INTERNAL_NM",
    "get_required_clearance_nm",
    "get_required_creepage_nm",
    "resolve_conductor_class",
    "verify_surface_creepage",
    "verify_trace_clearance",
]
