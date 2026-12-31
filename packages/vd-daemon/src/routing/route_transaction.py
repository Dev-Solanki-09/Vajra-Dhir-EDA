"""Crash-safe Prepare -> Validate -> Stage -> Commit -> Reconcile transaction coordinator."""

from __future__ import annotations
import logging

import datetime
import hashlib
import json
import os
import pathlib
import sqlite3
from typing import Any, Callable, Optional

try:
    from ..kicad_bridge import (
        new_uuidv7,
        sync_kicad_pcb_to_hwir,
        write_text_atomic,
    )
    from ..kicad_routes import _ACTIVE_STATE, _BRIDGE, _STATE_LOCK
except ImportError:
    from kicad_bridge import (  # type: ignore[no-redef]
        new_uuidv7,
        sync_kicad_pcb_to_hwir,
        write_text_atomic,
    )
    from kicad_routes import _ACTIVE_STATE, _BRIDGE, _STATE_LOCK  # type: ignore[no-redef]


TX_STATES = ("PREPARED", "VALIDATED", "STAGED", "COMMITTED", "RECONCILED", "ROLLED_BACK")


class RouteTransactionError(RuntimeError):
    """Raised on concurrency conflict or transaction protocol violation."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


def _utc_now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sidecar_path_for_pcb(pcb_path: pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(pcb_path).resolve()
    return p.with_name(f".{p.name}.route_tx.json")


def _atomic_write_json(path: pathlib.Path, obj: dict[str, Any]) -> None:
    tmp = path.with_name(f".tmp.{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(path))


def ensure_route_tx_table(con: sqlite3.Connection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS route_transactions (
            tx_uuid              TEXT PRIMARY KEY,
            pcb_path             TEXT NOT NULL,
            expected_rev         INTEGER NOT NULL,
            orig_pcb_sha256      TEXT NOT NULL,
            cand_pcb_sha256      TEXT NOT NULL DEFAULT '',
            orig_pcb_backup_path TEXT NOT NULL,
            cand_pcb_staged_path TEXT NOT NULL DEFAULT '',
            sidecar_path         TEXT NOT NULL,
            patch_id             TEXT NOT NULL DEFAULT '',
            state                TEXT NOT NULL CHECK(state IN ('PREPARED','VALIDATED','STAGED','COMMITTED','RECONCILED','ROLLED_BACK')),
            error_detail         TEXT NOT NULL DEFAULT '',
            created_at_utc       TEXT NOT NULL,
            updated_at_utc       TEXT NOT NULL
        )
        """
    )
    con.commit()


def _persist_tx_record(con: sqlite3.Connection, rec: dict[str, Any]) -> None:
    ensure_route_tx_table(con)
    rec["updated_at_utc"] = _utc_now()
    sidecar = pathlib.Path(rec["sidecar_path"])
    _atomic_write_json(sidecar, rec)
    con.execute(
        """
        INSERT INTO route_transactions (
            tx_uuid, pcb_path, expected_rev, orig_pcb_sha256, cand_pcb_sha256,
            orig_pcb_backup_path, cand_pcb_staged_path, sidecar_path, patch_id,
            state, error_detail, created_at_utc, updated_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(tx_uuid) DO UPDATE SET
            cand_pcb_sha256 = excluded.cand_pcb_sha256,
            cand_pcb_staged_path = excluded.cand_pcb_staged_path,
            patch_id = excluded.patch_id,
            state = excluded.state,
            error_detail = excluded.error_detail,
            updated_at_utc = excluded.updated_at_utc
        """,
        (
            rec["tx_uuid"],
            rec["pcb_path"],
            int(rec["expected_rev"]),
            rec["orig_pcb_sha256"],
            rec.get("cand_pcb_sha256", ""),
            rec["orig_pcb_backup_path"],
            rec.get("cand_pcb_staged_path", ""),
            rec["sidecar_path"],
            rec.get("patch_id", ""),
            rec["state"],
            rec.get("error_detail", ""),
            rec["created_at_utc"],
            rec["updated_at_utc"],
        ),
    )
    con.commit()


class RouteTransactionManager:
    """
    Coordinates durable 5-phase candidate promotion:
      1. PREPARED  - backup original PCB + lock expected rev + record journal
      2. VALIDATED - record validated candidate SHA-256 & staged copy
      3. STAGED    - atomically write candidate PCB onto live path
      4. COMMITTED - sync HW-IR + write hardware_patches undo record atomically
      5. RECONCILED- invalidate downstream artifact graph + update memory rev + cleanup
    """

    def __init__(
        self,
        con: sqlite3.Connection,
        pcb_path: pathlib.Path,
        *,
        fault_hook: Optional[Callable[[str, dict[str, Any]], None]] = None,
    ) -> None:
        self.con = con
        self.pcb_path = pathlib.Path(pcb_path).resolve()
        self.fault_hook = fault_hook
        ensure_route_tx_table(self.con)

    def _maybe_fault(self, stage: str, rec: dict[str, Any]) -> None:
        if self.fault_hook is not None:
            self.fault_hook(stage, dict(rec))

    def prepare(self) -> dict[str, Any]:
        orig_bytes = self.pcb_path.read_bytes()
        orig_sha = _sha256_bytes(orig_bytes)
        tx_uuid = new_uuidv7()
        row = self.con.execute("SELECT COALESCE(MAX(rev_lamport), 1) FROM projects").fetchone()
        expected_rev = int(row[0]) if row and row[0] is not None else 1

        bak_path = self.pcb_path.with_name(f".{self.pcb_path.name}.{tx_uuid[:8]}.route_bak")
        bak_path.write_bytes(orig_bytes)
        sidecar = sidecar_path_for_pcb(self.pcb_path)
        rec: dict[str, Any] = {
            "tx_uuid": tx_uuid,
            "pcb_path": str(self.pcb_path),
            "expected_rev": expected_rev,
            "orig_pcb_sha256": orig_sha,
            "cand_pcb_sha256": "",
            "orig_pcb_backup_path": str(bak_path),
            "cand_pcb_staged_path": "",
            "sidecar_path": str(sidecar),
            "patch_id": new_uuidv7(),
            "state": "PREPARED",
            "error_detail": "",
            "created_at_utc": _utc_now(),
            "updated_at_utc": _utc_now(),
        }
        _persist_tx_record(self.con, rec)
        self._maybe_fault("PREPARED", rec)
        return rec

    def validate(self, rec: dict[str, Any], cand_pcb_text: str) -> dict[str, Any]:
        live_sha = _sha256_bytes(self.pcb_path.read_bytes())
        if live_sha != rec["orig_pcb_sha256"]:
            rec["state"] = "ROLLED_BACK"
            rec["error_detail"] = "CONCURRENT_PCB_MODIFICATION_BEFORE_STAGE"
            _persist_tx_record(self.con, rec)
            raise RouteTransactionError(
                "CONCURRENT_MODIFICATION",
                f"Live PCB changed during routing (expected {rec['orig_pcb_sha256'][:12]}, got {live_sha[:12]})",
            )
        cur_row = self.con.execute("SELECT COALESCE(MAX(rev_lamport), 1) FROM projects").fetchone()
        cur_rev = int(cur_row[0]) if cur_row and cur_row[0] is not None else 1
        if cur_rev != int(rec["expected_rev"]):
            rec["state"] = "ROLLED_BACK"
            rec["error_detail"] = "HWIR_REV_CONFLICT"
            _persist_tx_record(self.con, rec)
            raise RouteTransactionError(
                "CONCURRENT_MODIFICATION",
                f"HW-IR revision changed during routing (expected {rec['expected_rev']}, got {cur_rev})",
            )

        staged_path = self.pcb_path.with_name(f".{self.pcb_path.name}.{rec['tx_uuid'][:8]}.route_cand")
        cand_bytes = cand_pcb_text.encode("utf-8")
        staged_path.write_bytes(cand_bytes)
        rec["cand_pcb_staged_path"] = str(staged_path)
        rec["cand_pcb_sha256"] = _sha256_bytes(cand_bytes)
        rec["state"] = "VALIDATED"
        _persist_tx_record(self.con, rec)
        self._maybe_fault("VALIDATED", rec)
        return rec

    def stage(self, rec: dict[str, Any], cand_pcb_text: str) -> tuple[dict[str, Any], str]:
        rec["state"] = "STAGED"
        _persist_tx_record(self.con, rec)
        pcb_sha = write_text_atomic(self.pcb_path, cand_pcb_text, echo_ring=_BRIDGE.echo_ring)
        rec["cand_pcb_sha256"] = pcb_sha
        _persist_tx_record(self.con, rec)
        self._maybe_fault("STAGED", rec)
        return rec, pcb_sha

    def commit_hwir(
        self,
        rec: dict[str, Any],
        *,
        orig_pcb_text: str,
        routed_new_segs_count: int,
        total_len_mm: float,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        sync_res = sync_kicad_pcb_to_hwir(
            self.con, self.pcb_path, actor_kind="agent", echo_ring=_BRIDGE.echo_ring
        )
        cur = self.con.cursor()
        proj_row = cur.execute("SELECT id, rev_lamport FROM projects LIMIT 1").fetchone()
        if proj_row:
            proj_id, lamport = proj_row
            patch_id = rec.get("patch_id") or new_uuidv7()
            now_iso = _utc_now()
            fwd_ops = [
                {
                    "op": "AUTOROUTE_PASS",
                    "added_segments": routed_new_segs_count,
                    "sha256": rec["cand_pcb_sha256"],
                    "tx_uuid": rec["tx_uuid"],
                }
            ]
            inv_ops = [
                {
                    "op": "RESTORE_PCB_SNAPSHOT",
                    "pcb_path": str(self.pcb_path),
                    "pcb_text": orig_pcb_text,
                }
            ]
            patch_cols = {str(r[1]) for r in cur.execute("PRAGMA table_info(hardware_patches)").fetchall()}
            if "summary" in patch_cols:
                cur.execute(
                    """
                    INSERT INTO hardware_patches (
                        patch_id, project_id, actor_kind, actor_id, lamport_ts, summary,
                        forward_ops_json, inverse_ops_json, undone, applied_at_utc
                    )
                    VALUES (?, ?, 'agent', 'kicad-routing-tools', ?, ?, ?, ?, 0, ?)
                    ON CONFLICT(patch_id) DO NOTHING
                    """,
                    (
                        patch_id,
                        proj_id,
                        int(lamport) + 1,
                        f"Autorouted {routed_new_segs_count} segments ({total_len_mm:.1f}mm) via KiCadRoutingTools",
                        json.dumps(fwd_ops),
                        json.dumps(inv_ops),
                        now_iso,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO hardware_patches (
                        patch_id, project_id, actor_kind, actor_id, lamport_ts,
                        forward_ops_json, inverse_ops_json, undone, applied_at_utc
                    )
                    VALUES (?, ?, 'agent', 'kicad-routing-tools', ?, ?, ?, 0, ?)
                    ON CONFLICT(patch_id) DO NOTHING
                    """,
                    (
                        patch_id,
                        proj_id,
                        int(lamport) + 1,
                        json.dumps(fwd_ops),
                        json.dumps(inv_ops),
                        now_iso,
                    ),
                )
            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1 WHERE id = ?", (proj_id,))
            self.con.commit()

        rec["state"] = "COMMITTED"
        _persist_tx_record(self.con, rec)
        self._maybe_fault("COMMITTED", rec)
        return rec, sync_res

    def reconcile(self, rec: dict[str, Any]) -> tuple[dict[str, Any], int]:
        try:
            from ..artifact_graph import invalidate_downstream_on_change
        except ImportError:
            from artifact_graph import invalidate_downstream_on_change  # type: ignore[no-redef]

        invalidate_downstream_on_change(self.con, upstream_key="pcb", new_sha256=rec["cand_pcb_sha256"])
        with _STATE_LOCK:
            _ACTIVE_STATE["last_pcb_sha256"] = rec["cand_pcb_sha256"]
            _ACTIVE_STATE["revision"] += 1
            rev = int(_ACTIVE_STATE["revision"])

        rec["state"] = "RECONCILED"
        _persist_tx_record(self.con, rec)
        cleanup_tx_artifacts(rec)
        return rec, rev


def cleanup_tx_artifacts(rec: dict[str, Any]) -> None:
    for key in ("orig_pcb_backup_path", "cand_pcb_staged_path", "sidecar_path"):
        raw = str(rec.get(key) or "").strip()
        if raw:
            try:
                pathlib.Path(raw).unlink(missing_ok=True)
            except OSError:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 321)
