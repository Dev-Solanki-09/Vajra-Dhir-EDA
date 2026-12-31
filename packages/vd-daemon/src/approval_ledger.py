"""Cryptographic Revision-Bound Approval Ledger & Hash-Chained Audit Log (<300 LOC)."""

from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

try:
    from .broker import broker_tx
except ImportError:
    from broker import broker_tx  # type: ignore[no-redef]


_DDL = """
CREATE TABLE IF NOT EXISTS revision_approvals (
    approval_id          TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL,
    rev_id               INTEGER NOT NULL,
    patch_id             TEXT NOT NULL,
    patch_sha256         TEXT NOT NULL,
    agent_id             TEXT NOT NULL,
    human_id             TEXT NOT NULL,
    verification_sha256  TEXT NOT NULL,
    scope                TEXT NOT NULL,
    kind                 TEXT NOT NULL,
    payload_json         TEXT NOT NULL,
    status               TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected','expired','invalidated_rev_drift')),
    created_at_utc       TEXT NOT NULL,
    expires_at_utc       TEXT NOT NULL,
    prev_entry_sha256    TEXT NOT NULL,
    entry_sha256         TEXT NOT NULL
);
"""


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt: datetime.datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_approval_tables(con: sqlite3.Connection) -> None:
    con.executescript(_DDL)
    con.commit()


def _append_jsonl_ledger(ledger_path: pathlib.Path, record: Dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger_path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, sort_keys=True) + "\n")


def _last_chain_hash(con: sqlite3.Connection) -> str:
    row = con.execute(
        "SELECT entry_sha256 FROM revision_approvals ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    return str(row[0]) if row else ("0" * 64)


def create_bound_approval(
    con: sqlite3.Connection,
    ledger_path: pathlib.Path,
    *,
    kind: str,
    payload: Dict[str, Any],
    project_id: str,
    rev_id: int,
    patch_id: str,
    agent_id: str = "hermes-core",
    human_id: str = "local-engineer",
    verification_sha256: str = "",
    scope: str = "agent_write",
    ttl_seconds: int = 3600,
    approval_id: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_approval_tables(con)
    aid = approval_id or f"apr-{uuid.uuid4().hex[:12]}"
    payload_json = json.dumps(payload, sort_keys=True)
    patch_sha = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
    now = _utc_now()
    created = _iso(now)
    expires = _iso(now + datetime.timedelta(seconds=max(60, int(ttl_seconds))))
    prev_sha = _last_chain_hash(con)
    ver_sha = verification_sha256 or hashlib.sha256(f"{project_id}:{rev_id}".encode("utf-8")).hexdigest()

    body = {
        "approval_id": aid,
        "project_id": project_id,
        "rev_id": int(rev_id),
        "patch_id": patch_id,
        "patch_sha256": patch_sha,
        "agent_id": agent_id,
        "human_id": human_id,
        "verification_sha256": ver_sha,
        "scope": scope,
        "kind": kind,
        "status": "pending",
        "created_at_utc": created,
        "expires_at_utc": expires,
        "prev_entry_sha256": prev_sha,
    }
    entry_sha = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    with broker_tx(con, actor_kind="human") as tx_con:
        tx_con.execute(
            """
            INSERT INTO revision_approvals
                (approval_id, project_id, rev_id, patch_id, patch_sha256, agent_id, human_id,
                 verification_sha256, scope, kind, payload_json, status, created_at_utc, expires_at_utc,
                 prev_entry_sha256, entry_sha256)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (
                aid, project_id, int(rev_id), patch_id, patch_sha, agent_id, human_id,
                ver_sha, scope, kind, payload_json, created, expires, prev_sha, entry_sha,
            ),
        )
    _append_jsonl_ledger(ledger_path, {**body, "entry_sha256": entry_sha})
    return {**body, "payload": payload, "entry_sha256": entry_sha}


def resolve_bound_approval(
    con: sqlite3.Connection,
    ledger_path: pathlib.Path,
    approval_id: str,
    *,
    accept: bool,
    current_rev_id: int,
    expected_patch_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_approval_tables(con)
    row = con.execute(
        "SELECT project_id, rev_id, patch_id, patch_sha256, agent_id, human_id, verification_sha256, "
        "scope, kind, payload_json, status, expires_at_utc FROM revision_approvals WHERE approval_id = ?",
        (approval_id,),
    ).fetchone()
    if not row:
        return {"ok": False, "error": "APPROVAL_NOT_FOUND"}
    project_id, rev_id, patch_id, patch_sha, agent_id, human_id, ver_sha, scope, kind, payload_json, status, exp = row
    if status != "pending":
        return {"ok": False, "error": f"APPROVAL_NOT_PENDING:{status}"}
    now_iso = _iso(_utc_now())
    if exp < now_iso:
        con.execute("UPDATE revision_approvals SET status = 'expired' WHERE approval_id = ?", (approval_id,))
        con.commit()
        return {"ok": False, "error": "APPROVAL_EXPIRED"}
    if int(current_rev_id) != int(rev_id):
        con.execute("UPDATE revision_approvals SET status = 'invalidated_rev_drift' WHERE approval_id = ?", (approval_id,))
        con.commit()
        return {"ok": False, "error": "TOCTOU_REVISION_DRIFT", "bound_rev": int(rev_id), "current_rev": int(current_rev_id)}
    if expected_patch_sha256 and expected_patch_sha256 != patch_sha:
        return {"ok": False, "error": "PATCH_SHA256_MISMATCH"}

    new_status = "accepted" if accept else "rejected"
    con.execute("UPDATE revision_approvals SET status = ? WHERE approval_id = ?", (new_status, approval_id))
    con.commit()
    prev_sha = _last_chain_hash(con)
    ev = {
        "approval_id": approval_id,
        "project_id": project_id,
        "rev_id": int(rev_id),
        "patch_id": patch_id,
        "patch_sha256": patch_sha,
        "status": new_status,
        "resolved_at_utc": now_iso,
        "prev_entry_sha256": prev_sha,
    }
    _append_jsonl_ledger(ledger_path, ev)
    return {
        "ok": True,
        "status": new_status,
        "id": approval_id,
        "kind": kind,
        "payload": json.loads(payload_json),
        "patch_sha256": patch_sha,
        "rev_id": int(rev_id),
    }


def list_approvals(con: sqlite3.Connection, limit: int = 50) -> List[Dict[str, Any]]:
    ensure_approval_tables(con)
    rows = con.execute(
        "SELECT approval_id, rev_id, patch_id, patch_sha256, kind, status, created_at_utc, expires_at_utc "
        "FROM revision_approvals ORDER BY rowid DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "approval_id": r[0],
            "rev_id": int(r[1]),
            "patch_id": r[2],
            "patch_sha256": r[3],
            "kind": r[4],
            "status": r[5],
            "created_at_utc": r[6],
            "expires_at_utc": r[7],
        }
        for r in rows
    ]
