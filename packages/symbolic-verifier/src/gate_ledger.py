"""Cryptographic Gate Receipt Ledger, Monotonic Progression, ADR Decisions & TX Journal."""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
import time
import uuid
from typing import Any


class GateLedgerError(RuntimeError):
    """Raised on illegal gate jumps, missing receipts, or stale artifact hashes."""


GATE_SEQUENCE: tuple[str, ...] = (
    "G0_INIT",
    "G1_SPEC_LOCK",
    "G2_SCHEMATIC_FORMAL",
    "G3_PHYSICS_SANITY",
    "G4_PLACEMENT_SOLVED",
    "G5_ROUTING_COMPLETE",
    "G6_PHYSICAL_DRC",
    "G7_SIGNAL_POWER_INTEGRITY",
    "G8_MANUFACTURING_CAM",
    "G9_BENCH_HIL",
)
_GATE_ORDER: dict[str, int] = {g: idx for idx, g in enumerate(GATE_SEQUENCE)}


def _now_v7() -> str:
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rb = bytearray(os.urandom(10))
    rb[0] = (rb[0] & 0x0F) | 0x70
    rb[2] = (rb[2] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=ts_ms.to_bytes(6, "big") + bytes(rb)))


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def gate_rank(gate_id: str) -> int:
    if gate_id in _GATE_ORDER:
        return _GATE_ORDER[gate_id]
    raise GateLedgerError(f"UNKNOWN_GATE_ID: {gate_id!r}")


def record_gate_receipt(
    con: sqlite3.Connection,
    *,
    project_id: str,
    gate_id: str,
    artifact_sha256: str,
    solver_tool: str,
    passed: bool,
    error_count: int,
    report: dict[str, Any] | list[Any] | str,
) -> str:
    """Persist an immutable gate verification receipt bound to an artifact SHA-256."""
    gate_rank(gate_id)
    rid = _now_v7()
    report_str = report if isinstance(report, str) else json.dumps(report, sort_keys=True)
    con.execute(
        """
        INSERT INTO gate_receipts (
            receipt_id, project_id, gate_id, artifact_sha256,
            solver_tool, passed, error_count, report_json, signed_at_utc
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rid,
            project_id,
            gate_id,
            artifact_sha256,
            solver_tool,
            1 if passed else 0,
            int(error_count),
            report_str,
            _utc_now(),
        ),
    )
    con.commit()
    return rid


def update_artifact_sha256(
    con: sqlite3.Connection,
    project_id: str,
    new_sha256: str,
) -> str:
    """Update project artifact SHA-256; SQL trigger automatically resets >= G2 to G1_SPEC_LOCK."""
    con.execute(
        "UPDATE projects SET current_artifact_sha256 = ?, updated_at_utc = ? WHERE id = ?",
        (new_sha256, _utc_now(), project_id),
    )
    con.commit()
    row = con.execute("SELECT current_gate FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise GateLedgerError(f"PROJECT_NOT_FOUND: {project_id}")
    return str(row[0])


def advance_gate(
    con: sqlite3.Connection,
    project_id: str,
    target_gate: str,
    artifact_sha256: str,
) -> str:
    """Advance project gate monotonically after verifying a passing receipt for artifact_sha256."""
    target_rank = gate_rank(target_gate)
    row = con.execute(
        "SELECT current_gate, current_artifact_sha256 FROM projects WHERE id = ?",
        (project_id,),
    ).fetchone()
    if row is None:
        raise GateLedgerError(f"PROJECT_NOT_FOUND: {project_id}")
    current_gate = str(row[0])
    current_sha = str(row[1] or "")
    current_rank = gate_rank(current_gate)

    if target_rank > current_rank + 1:
        expected_next = GATE_SEQUENCE[current_rank + 1]
        raise GateLedgerError(
            f"GATE_SKIP_FORBIDDEN: cannot jump from {current_gate} to {target_gate}; "
            f"precondition {expected_next} required"
        )
    if target_rank >= 2:
        if current_rank >= 2 and current_sha and current_sha != artifact_sha256:
            raise GateLedgerError(
                f"STALE_ARTIFACT_HASH: project {project_id} is at {current_gate} on "
                f"{current_sha[:12]}, cannot advance to {target_gate} on {artifact_sha256[:12]}"
            )
        if current_sha != artifact_sha256:
            con.execute(
                "UPDATE projects SET current_artifact_sha256 = ?, updated_at_utc = ? WHERE id = ?",
                (artifact_sha256, _utc_now(), project_id),
            )
        receipt = con.execute(
            """
            SELECT receipt_id FROM gate_receipts
            WHERE project_id = ? AND gate_id = ? AND artifact_sha256 = ?
              AND passed = 1 AND error_count = 0
            ORDER BY signed_at_utc DESC LIMIT 1
            """,
            (project_id, target_gate, artifact_sha256),
        ).fetchone()
        if receipt is None:
            raise GateLedgerError(
                f"GATE_PROOF_REQUIRED: no passing receipt for {target_gate} @ {artifact_sha256[:12]}"
            )

    con.execute(
        "UPDATE projects SET current_gate = ?, updated_at_utc = ? WHERE id = ?",
        (target_gate, _utc_now(), project_id),
    )
    con.commit()
    return target_gate


def record_decision(
    con: sqlite3.Connection,
    *,
    project_id: str,
    title: str,
    rationale: str,
    constraints: dict[str, Any] | None = None,
    supersedes_decision_id: str | None = None,
) -> str:
    """Persist an Architecture Decision Record (ADR) into design_decisions."""
    did = _now_v7()
    con.execute(
        """
        INSERT INTO design_decisions (
            decision_id, project_id, title, rationale, constraints_json, superseded_by, created_at_utc
        )
        VALUES (?, ?, ?, ?, ?, NULL, ?)
        """,
        (did, project_id, title, rationale, json.dumps(constraints or {}, sort_keys=True), _utc_now()),
    )
    if supersedes_decision_id:
        con.execute(
            "UPDATE design_decisions SET superseded_by = ? WHERE decision_id = ? AND project_id = ?",
            (did, supersedes_decision_id, project_id),
        )
    con.commit()
    return did


def list_decisions(con: sqlite3.Connection, project_id: str) -> list[dict[str, Any]]:
    rows = con.execute(
        """
        SELECT decision_id, project_id, title, rationale, constraints_json, superseded_by, created_at_utc
        FROM design_decisions WHERE project_id = ? ORDER BY created_at_utc ASC, decision_id ASC
        """,
        (project_id,),
    ).fetchall()
    return [
        {
            "decision_id": str(r[0]),
            "project_id": str(r[1]),
            "title": str(r[2]),
            "rationale": str(r[3]),
            "constraints_json": str(r[4]),
            "superseded_by": str(r[5]) if r[5] is not None else None,
            "created_at_utc": str(r[6]),
        }
        for r in rows
    ]


def append_tx_journal(
    con: sqlite3.Connection,
    *,
    project_id: str,
    actor_kind: str,
    origin_pane_id: str,
    forward_ops: list[dict[str, Any]],
    inverse_ops: list[dict[str, Any]],
) -> int:
    """Append a reversible forward/inverse operation record to tx_journal."""
    cur = con.execute(
        """
        INSERT INTO tx_journal (
            project_id, actor_kind, origin_pane_id, forward_ops_json, inverse_ops_json, created_at_utc
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            project_id,
            actor_kind,
            origin_pane_id,
            json.dumps(forward_ops, separators=(",", ":")),
            json.dumps(inverse_ops, separators=(",", ":")),
            _utc_now(),
        ),
    )
    con.commit()
    return int(cur.lastrowid or 0)
