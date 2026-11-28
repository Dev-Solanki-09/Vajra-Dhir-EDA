"""Vajra-Dhir Clause-Citing Mains & Safety Isolation Standards Engine."""

from .mains_clearance import (
    MilledSlot,
    compute_creepage_with_slots,
    evaluate_isolation_compliance,
)

__all__ = ["MilledSlot", "compute_creepage_with_slots", "evaluate_isolation_compliance"]
