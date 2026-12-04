"""Modular fail-closed autorouting package (IPC-2152 sizing, canonical copper locks, crash-safe transactions)."""

from __future__ import annotations

from .copper_integrity import (
    CopperLockError,
    lock_trace_segment_in_hwir,
    snapshot_locked_copper,
    verify_locked_copper_integrity,
)
from .geometry_snapshot import (
    _extract_copper_geometry,
    _extract_segments_and_vias,
    _hash_copper_zone,
    _hash_segment,
    _hash_via,
)
from .route_recovery import reconcile_incomplete_transactions
from .route_report import (
    IPC2152SizingError,
    compute_ipc2152_power_width_mm,
    compute_ipc2152_power_width_result,
)
from .route_transaction import (
    RouteTransactionError,
    RouteTransactionManager,
)
from .router_engine import (
    _ROUTE_LOCK,
    _ROUTE_STATE,
    _ROUTER_SUPERVISOR,
    cancel_active_route,
    find_krt_engine,
    run_autoroute,
    strip_unlocked_segments_for_nets,
)

__all__ = [
    "CopperLockError",
    "IPC2152SizingError",
    "RouteTransactionError",
    "RouteTransactionManager",
    "_ROUTE_LOCK",
    "_ROUTE_STATE",
    "_ROUTER_SUPERVISOR",
    "_extract_copper_geometry",
    "_extract_segments_and_vias",
    "_hash_copper_zone",
    "_hash_segment",
    "_hash_via",
    "cancel_active_route",
    "compute_ipc2152_power_width_mm",
    "compute_ipc2152_power_width_result",
    "find_krt_engine",
    "lock_trace_segment_in_hwir",
    "reconcile_incomplete_transactions",
    "run_autoroute",
    "snapshot_locked_copper",
    "strip_unlocked_segments_for_nets",
    "verify_locked_copper_integrity",
]
