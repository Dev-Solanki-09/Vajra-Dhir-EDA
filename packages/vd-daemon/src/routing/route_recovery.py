"""Startup and pre-route crash recovery reconciliation for incomplete route transactions."""

from __future__ import annotations
import logging

import hashlib
import json
import pathlib
import sqlite3
from typing import Any

try:
    from ..kicad_routes import _ACTIVE_STATE, _STATE_LOCK
except ImportError:
    from kicad_routes import _ACTIVE_STATE, _STATE_LOCK  # type: ignore[no-redef]

from .route_transaction import (
    _persist_tx_record,
    cleanup_tx_artifacts,
    ensure_route_tx_table,
    sidecar_path_for_pcb,
)


def _file_sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reconcile_incomplete_transactions(
    con: sqlite3.Connection,
    pcb_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """
    Reconciles any incomplete `route_transactions` (in SQLite and/or sidecar JSON):
      - `PREPARED` / `VALIDATED` / `STAGED`: rolls live `.kicad_pcb` back deterministically
        to `orig_pcb_backup_path` (`orig_pcb_sha256`) unless HW-IR patch already committed,
        and marks `ROLLED_BACK`.
      - `COMMITTED`: ensures live `.kicad_pcb` matches `cand_pcb_sha256`, completes
        idempotent downstream artifact graph invalidation, and marks `RECONCILED`.
    """
    ensure_route_tx_table(con)
    records_by_id: dict[str, dict[str, Any]] = {}

    rows = con.execute(
        """
        SELECT tx_uuid, pcb_path, expected_rev, orig_pcb_sha256, cand_pcb_sha256,
               orig_pcb_backup_path, cand_pcb_staged_path, sidecar_path, patch_id,
               state, error_detail, created_at_utc, updated_at_utc
        FROM route_transactions
        WHERE state NOT IN ('RECONCILED', 'ROLLED_BACK')
        ORDER BY created_at_utc ASC
        """
    ).fetchall()
    for r in rows:
        rec: dict[str, Any] = {
            "tx_uuid": str(r[0]),
            "pcb_path": str(r[1]),
            "expected_rev": int(r[2]),
            "orig_pcb_sha256": str(r[3]),
            "cand_pcb_sha256": str(r[4]),
            "orig_pcb_backup_path": str(r[5]),
            "cand_pcb_staged_path": str(r[6]),
            "sidecar_path": str(r[7]),
            "patch_id": str(r[8]),
            "state": str(r[9]),
            "error_detail": str(r[10]),
            "created_at_utc": str(r[11]),
            "updated_at_utc": str(r[12]),
        }
        records_by_id[str(rec["tx_uuid"])] = rec

    if pcb_path is not None:
        sidecar = sidecar_path_for_pcb(pcb_path)
        if sidecar.is_file():
            try:
                sc = json.loads(sidecar.read_text(encoding="utf-8"))
                if isinstance(sc, dict) and sc.get("state") not in ("RECONCILED", "ROLLED_BACK"):
                    records_by_id[str(sc["tx_uuid"])] = sc
            except Exception:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 79)

    actions: list[dict[str, Any]] = []
    for tx_uuid, rec in records_by_id.items():
        target_pcb = pathlib.Path(rec["pcb_path"])
        bak_path = pathlib.Path(rec["orig_pcb_backup_path"]) if rec.get("orig_pcb_backup_path") else None
        cand_path = pathlib.Path(rec["cand_pcb_staged_path"]) if rec.get("cand_pcb_staged_path") else None
        patch_id = str(rec.get("patch_id") or "")
        patch_exists = bool(
            patch_id
            and con.execute("SELECT 1 FROM hardware_patches WHERE patch_id = ?", (patch_id,)).fetchone()
        )
        state = str(rec.get("state") or "PREPARED")

        if state == "COMMITTED" or (state == "STAGED" and patch_exists):
            # Forward-complete reconciliation so PCB + HW-IR + downstream invalidation align
            if cand_path and cand_path.is_file() and rec.get("cand_pcb_sha256"):
                if (not target_pcb.is_file()) or (_file_sha256(target_pcb) != rec["cand_pcb_sha256"]):
                    target_pcb.write_bytes(cand_path.read_bytes())
            try:
                from ..artifact_graph import invalidate_downstream_on_change
            except ImportError:
                from artifact_graph import invalidate_downstream_on_change  # type: ignore[no-redef]
            if rec.get("cand_pcb_sha256"):
                invalidate_downstream_on_change(con, upstream_key="pcb", new_sha256=rec["cand_pcb_sha256"])
                with _STATE_LOCK:
                    _ACTIVE_STATE["last_pcb_sha256"] = rec["cand_pcb_sha256"]
            rec["state"] = "RECONCILED"
            rec["error_detail"] = "RECOVERED_FORWARD_FROM_" + state
            _persist_tx_record(con, rec)
            cleanup_tx_artifacts(rec)
            actions.append({"tx_uuid": tx_uuid, "resolution": "RECONCILED", "from_state": state})
        else:
            # Rollback live PCB deterministically to original backup
            if bak_path and bak_path.is_file():
                if (not target_pcb.is_file()) or (_file_sha256(target_pcb) != rec["orig_pcb_sha256"]):
                    target_pcb.write_bytes(bak_path.read_bytes())
            with _STATE_LOCK:
                if rec.get("orig_pcb_sha256"):
                    _ACTIVE_STATE["last_pcb_sha256"] = rec["orig_pcb_sha256"]
            rec["state"] = "ROLLED_BACK"
            rec["error_detail"] = "ROLLED_BACK_FROM_" + state
            _persist_tx_record(con, rec)
            cleanup_tx_artifacts(rec)
            actions.append({"tx_uuid": tx_uuid, "resolution": "ROLLED_BACK", "from_state": state})

    return {"reconciled_count": len(actions), "actions": actions}
