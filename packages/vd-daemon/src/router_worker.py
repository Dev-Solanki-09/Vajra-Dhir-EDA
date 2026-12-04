"""
Prompt 12 Autorouter Worker facade re-exporting modular fail-closed routing submodules.
Implementation lives under `packages/vd-daemon/src/routing/`:
  - `route_report.py`: fail-closed IPC-2152 power width calculation & telemetry
  - `geometry_snapshot.py`: canonical S-expr copper extraction & orientation/arc/via/zone hashing
  - `copper_integrity.py`: fail-closed locked copper snapshots (`LOCK_SNAPSHOT_MISMATCH` / `COPPER_LOCK_VIOLATION`)
  - `route_transaction.py`: durable `PREPARED -> VALIDATED -> STAGED -> COMMITTED -> RECONCILED` journal
  - `route_recovery.py`: startup/crash recovery reconciliation
  - `router_engine.py`: KiCadRoutingTools orchestration & SupervisedProcessGroup supervision
"""

from __future__ import annotations

try:
    from .routing import (
        CopperLockError,
        IPC2152SizingError,
        RouteTransactionError,
        RouteTransactionManager,
        _ROUTE_LOCK,
        _ROUTE_STATE,
        _ROUTER_SUPERVISOR,
        _extract_copper_geometry,
        _extract_segments_and_vias,
        _hash_copper_zone,
        _hash_segment,
        _hash_via,
        cancel_active_route,
        compute_ipc2152_power_width_mm,
        compute_ipc2152_power_width_result,
        find_krt_engine,
        lock_trace_segment_in_hwir,
        reconcile_incomplete_transactions,
        run_autoroute,
        snapshot_locked_copper,
        strip_unlocked_segments_for_nets,
        verify_locked_copper_integrity,
    )
except ImportError:
    from routing import (
        CopperLockError,
        IPC2152SizingError,
        RouteTransactionError,
        RouteTransactionManager,
        _ROUTE_LOCK,
        _ROUTE_STATE,
        _ROUTER_SUPERVISOR,
        _extract_copper_geometry,
        _extract_segments_and_vias,
        _hash_copper_zone,
        _hash_segment,
        _hash_via,
        cancel_active_route,
        compute_ipc2152_power_width_mm,
        compute_ipc2152_power_width_result,
        find_krt_engine,
        lock_trace_segment_in_hwir,
        reconcile_incomplete_transactions,
        run_autoroute,
        snapshot_locked_copper,
        strip_unlocked_segments_for_nets,
        verify_locked_copper_integrity,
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
