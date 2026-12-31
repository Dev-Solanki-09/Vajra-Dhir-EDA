"""Single-writer HW-IR SQLite WAL broker, durable MCP handle store, ADR, worktrees & magic verifier."""

from __future__ import annotations
import logging

import contextlib
import datetime
import json
import os
import pathlib
import secrets
import sqlite3
import sys
import threading
import uuid
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    from .kicad.cst_store import EchoSuppressionRing, sha256_text
    from .security.safe_io import atomic_write_text
except ImportError:
    from kicad.cst_store import EchoSuppressionRing, sha256_text  # type: ignore[no-redef]
    from security.safe_io import atomic_write_text  # type: ignore[no-redef]

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_LOCK_PATH = _REPO_ROOT / ".vd-cache" / "hwir.lock"
DEFAULT_HISTORY_DIR = _REPO_ROOT / ".vd-history"
DEFAULT_WORKTREES_ROOT = _REPO_ROOT / ".vd-worktrees"

DB_LOCK = threading.RLock()
_LOCK_TLS = threading.local()
_ECHO_RING = EchoSuppressionRing(window_sec=5.0)

VALID_HANDLE_STATUSES = ("working", "input_required", "completed", "failed", "cancelled")

_MCP_HANDLES_DDL = """
CREATE TABLE IF NOT EXISTS mcp_task_handles (
    task_id              TEXT PRIMARY KEY,
    principal_id         TEXT NOT NULL,
    status               TEXT NOT NULL CHECK(status IN ('working','input_required','completed','failed','cancelled')),
    input_requests_json  TEXT NOT NULL DEFAULT '[]',
    result_or_error_json TEXT,
    ttl_ms               INTEGER NOT NULL,
    expires_at_utc       TEXT NOT NULL,
    rev_id               INTEGER NOT NULL,
    cancel_requested     INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_mcp_task_principal ON mcp_task_handles(principal_id, status);

CREATE TABLE IF NOT EXISTS mcp_elicitation_handles (
    handle_id            TEXT PRIMARY KEY,
    task_id              TEXT,
    principal_id         TEXT NOT NULL,
    status               TEXT NOT NULL CHECK(status IN ('working','input_required','completed','failed','cancelled')),
    input_requests_json  TEXT NOT NULL DEFAULT '[]',
    result_or_error_json TEXT,
    ttl_ms               INTEGER NOT NULL,
    expires_at_utc       TEXT NOT NULL,
    rev_id               INTEGER NOT NULL,
    cancel_requested     INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_mcp_elicit_principal ON mcp_elicitation_handles(principal_id, status);
"""


class BrokerLockError(Exception):
    """Raised when a mutation hits a human-locked row (`locked = 1`, HTTP 423)."""

    status_code = 423
    error_code = "KERNEL_LOCK_VIOLATION"

    def __init__(self, message: str = "KERNEL_LOCK_VIOLATION") -> None:
        super().__init__(message)


class RevisionConflictError(Exception):
    """Raised on optimistic `--base-rev` mismatch (HTTP 409)."""

    status_code = 409
    error_code = "REVISION_CONFLICT"

    def __init__(self, message: str = "REVISION_CONFLICT") -> None:
        super().__init__(message)


class HandleNotFoundError(LookupError):
    """Raised identically for unknown handle IDs and cross-principal lookups."""

    def __init__(self, message: str = "Handle not found") -> None:
        super().__init__(message)


def _new_uuidv7() -> str:
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    ts_ms = int(os.times().elapsed * 1000) & ((1 << 48) - 1)
    rb = bytearray(os.urandom(10))
    rb[0] = (rb[0] & 0x0F) | 0x70
    rb[2] = (rb[2] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=ts_ms.to_bytes(6, "big") + bytes(rb)))


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _iso_utc(dt: datetime.datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


@contextlib.contextmanager
def _advisory_file_lock(lock_path: pathlib.Path) -> Iterator[None]:
    depth = int(getattr(_LOCK_TLS, "depth", 0))
    if depth > 0:
        _LOCK_TLS.depth = depth + 1
        try:
            yield
        finally:
            _LOCK_TLS.depth = depth
        return

    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if sys.platform == "win32":
            if os.fstat(fd).st_size < 1:
                os.write(fd, b"\0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX)
        _LOCK_TLS.depth = 1
        try:
            yield
        finally:
            _LOCK_TLS.depth = 0
            if sys.platform == "win32":
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _apply_wal_pragmas(con: sqlite3.Connection) -> None:
    for stmt in (
        "PRAGMA cache_size = -16000;",
        "PRAGMA mmap_size = 67108864;",
        "PRAGMA wal_autocheckpoint = 1000;",
    ):
        try:
            con.execute(stmt)
        except sqlite3.Error:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 159)


def _has_actor_ctx_table(con: sqlite3.Connection) -> bool:
    try:
        row = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='_tx_actor_ctx'"
        ).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def reset_actor_ctx(con: Optional[sqlite3.Connection]) -> None:
    if con is None:
        return
    try:
        if con.in_transaction:
            con.rollback()
        if _has_actor_ctx_table(con):
            con.execute(
                "UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1"
            )
            if con.in_transaction:
                con.commit()
    except sqlite3.Error:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 185)


@contextlib.contextmanager
def broker_tx(
    con: sqlite3.Connection,
    *,
    actor_kind: str = "readonly_untrusted",
    allow_lock_override: int = 0,
    lock_path: Optional[pathlib.Path] = None,
) -> Iterator[sqlite3.Connection]:
    """Acquire `.vd-cache/hwir.lock` + RLock, apply WAL pragmas, set `_tx_actor_ctx`, and run BEGIN IMMEDIATE."""
    resolved_lock = pathlib.Path(lock_path) if lock_path is not None else DEFAULT_LOCK_PATH
    with DB_LOCK, _advisory_file_lock(resolved_lock):
        prev_iso = con.isolation_level
        started_tx = False
        has_ctx = _has_actor_ctx_table(con)
        try:
            con.isolation_level = None
            if not con.in_transaction:
                _apply_wal_pragmas(con)
                con.execute("BEGIN IMMEDIATE")
                started_tx = True
            if has_ctx:
                con.execute(
                    "UPDATE _tx_actor_ctx SET actor_kind = ?, allow_lock_override = ? WHERE singleton = 1",
                    (actor_kind, 1 if allow_lock_override else 0),
                )
            yield con
            if started_tx and con.in_transaction:
                con.commit()
        except Exception:
            try:
                if started_tx and con.in_transaction:
                    con.rollback()
            except sqlite3.Error:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 221)
            raise
        finally:
            if started_tx:
                reset_actor_ctx(con)
            try:
                con.isolation_level = prev_iso
            except sqlite3.Error:
                logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 229)


def _current_entities(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = con.execute(
        "SELECT id, refdes, value_str, COALESCE(mpn, ''), COALESCE(package_name, ''), "
        "x_nm, y_nm, rot_mdeg, side, locked, COALESCE(unit_cost_usd, 0.05) "
        "FROM components WHERE COALESCE(deleted, 0) = 0 ORDER BY refdes, id"
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "refdes": str(r[1]),
            "value": str(r[2]),
            "mpn": str(r[3]),
            "package": str(r[4]),
            "x_nm": int(r[5]),
            "y_nm": int(r[6]),
            "rot_mdeg": int(r[7] or 0),
            "side": str(r[8] or "top"),
            "locked": bool(r[9]),
            "unit_cost_usd": float(r[10] if r[10] is not None else 0.05),
        }
        for r in rows
    ]


def _ensure_net(cur: sqlite3.Cursor, board_id: str, net_name: str, actor_kind: str, voltage_v: float = 0.0, role: str = "generic") -> str:
    r = cur.execute("SELECT id FROM nets WHERE board_id = ? AND name = ? LIMIT 1", (board_id, net_name)).fetchone()
    if r:
        return str(r[0])
    nc = cur.execute("SELECT id FROM net_classes WHERE board_id = ? LIMIT 1", (board_id,)).fetchone()
    nc_id = str(nc[0]) if nc else _new_uuidv7()
    if not nc:
        cur.execute(
            "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v, provenance) "
            "VALUES (?, ?, 'SIGNAL', 200000, 150000, 200000, 300000, 600000, 5.0, 'human')",
            (nc_id, board_id),
        )
    nid = _new_uuidv7()
    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"
    cur.execute(
        "INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport) "
        "VALUES (?, ?, ?, ?, ?, ?, 0, ?, 0, 1)",
        (nid, board_id, net_name, nc_id, role, voltage_v, prov),
    )
    return nid


def _apply_tx_op(cur: sqlite3.Cursor, board_id: str, op: Dict[str, Any], actor_kind: str, pre_count: int, changed_entities: List[str], deleted_refdes: List[str]) -> Tuple[bool, bool, Dict[str, str]]:
    tag = str(op.get("op") or "")
    key = str(op.get("component_id") or op.get("refdes") or "")
    row = None
    if key:
        row = cur.execute(
            "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str FROM components WHERE (id = ? OR refdes = ?) AND COALESCE(deleted, 0) = 0 LIMIT 1",
            (key, key),
        ).fetchone()
    geom = False
    elec = False
    pin_updates: Dict[str, str] = {}
    prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "human"

    if tag == "ADD_COMPONENT":
        ref = str(op.get("refdes") or f"U{pre_count + len(changed_entities) + 1}")
        cid = str(op.get("component_id") or _new_uuidv7())
        val = str(op.get("value") or "10k")
        mpn = str(op.get("mpn") or val)
        pkg = str(op.get("package") or "0603")
        fp = str(op.get("footprint") or "Resistor_SMD:R_0603_1608Metric")
        grp = str(op.get("functional_group") or "general")
        nx, ny = int(op.get("x_nm", 20_000_000)), int(op.get("y_nm", 20_000_000))
        nrot = int(op.get("rot_mdeg", 0)) % 360_000
        nside = str(op.get("side", "top"))
        cw, ch = int(op.get("courtyard_w_nm", 2_400_000)), int(op.get("courtyard_h_nm", 1_600_000))
        cost = float(op.get("unit_cost_usd", 0.05))
        cur.execute(
            "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, "
            "x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked, rev_lamport) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'Device:Generic', ?, ?, ?, ?, ?, ?, ?, 0.0, ?, '{}', ?, 0, 1)",
            (cid, board_id, ref, val, mpn, pkg, fp, grp, nx, ny, nrot, nside, cw, ch, cost, prov),
        )
        changed_entities.append(ref)
        geom = elec = True
    elif tag == "DELETE_COMPONENT" and row is not None:
        cid, ref, *_ = row
        cur.execute("DELETE FROM components WHERE id = ?", (cid,))
        deleted_refdes.append(str(ref))
        changed_entities.append(str(ref))
        geom = elec = True
    elif tag == "MOVE_COMPONENT" and row is not None:
        cid, ref, ox, oy, orot, oside, _ = row
        nx, ny = int(op.get("x_nm", ox)), int(op.get("y_nm", oy))
        nrot = int(op.get("rot_mdeg", orot or 0)) % 360_000
        nside = str(op.get("side", oside or "top"))
        cur.execute("UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ? WHERE id = ?", (nx, ny, nrot, nside, cid))
        changed_entities.append(str(ref))
        geom = True
    elif tag == "ROTATE_COMPONENT" and row is not None:
        cid, ref, _, _, orot, _, _ = row
        nrot = int(op.get("rot_mdeg", (int(orot or 0) + int(op.get("delta_mdeg", 90_000))) % 360_000)) % 360_000
        cur.execute("UPDATE components SET rot_mdeg = ? WHERE id = ?", (nrot, cid))
        changed_entities.append(str(ref))
        geom = True
    elif tag == "FLIP_SIDE" and row is not None:
        cid, ref, _, _, _, oside, _ = row
        nside = "bottom" if str(op.get("side") or "").lower() in ("bottom", "b.cu") or (not op.get("side") and str(oside) == "top") else "top"
        cur.execute("UPDATE components SET side = ? WHERE id = ?", (nside, cid))
        changed_entities.append(str(ref))
        geom = True
    elif tag in ("SET_VALUE", "SWAP_COMPONENT") and row is not None:
        cid, ref, *_ = row
        nval = str(op.get("value") or op.get("new_value") or "")
        nmpn = str(op.get("mpn") or nval)
        cur.execute("UPDATE components SET value_str = ?, mpn = ? WHERE id = ?", (nval, nmpn, cid))
        changed_entities.append(str(ref))
        elec = True
    elif tag in ("SET_NET", "ADD_WIRE"):
        net_name = str(op.get("net") or op.get("net_name") or "NET_1")
        nid = _ensure_net(cur, board_id, net_name, actor_kind, float(op.get("voltage_v", 0.0)), str(op.get("role", "generic")))
        for b in list(op.get("bindings") or [{"refdes": op.get("refdes"), "pin": op.get("pin")}]):
            b_ref, b_pin = str(b.get("refdes") or ""), str(b.get("pin") or "1")
            if not b_ref:
                continue
            crow = cur.execute("SELECT id FROM components WHERE refdes = ? LIMIT 1", (b_ref,)).fetchone()
            if crow:
                prow = cur.execute("SELECT id FROM component_pins WHERE component_id = ? AND pin_number = ? LIMIT 1", (crow[0], b_pin)).fetchone()
                pid_pin = str(prow[0]) if prow else _new_uuidv7()
                if not prow:
                    cur.execute("INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES (?, ?, ?, ?, 'passive')", (pid_pin, crow[0], b_pin, b_pin))
                cur.execute("INSERT OR REPLACE INTO pin_net_bindings (id, pin_id, net_id, provenance, locked, rev_lamport) VALUES (?, ?, ?, ?, 0, 1)", (_new_uuidv7(), pid_pin, nid, prov))
                changed_entities.append(b_ref)
        elec = True
    elif tag == "ADD_TRACE":
        net_name = str(op.get("net") or "NET_1")
        nid = _ensure_net(cur, board_id, net_name, actor_kind)
        tid = str(op.get("trace_id") or _new_uuidv7())
        cur.execute(
            "INSERT INTO traces (id, board_id, net_id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, provenance, locked, rev_lamport) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1)",
            (tid, board_id, nid, str(op.get("layer") or "F.Cu"), int(op.get("x1_nm", 0)), int(op.get("y1_nm", 0)), int(op.get("x2_nm", 1_000_000)), int(op.get("y2_nm", 0)), int(op.get("width_nm", 250_000)), prov),
        )
        changed_entities.append(net_name)
        geom = True
    elif tag == "ADD_VIA":
        net_name = str(op.get("net") or "NET_1")
        nid = _ensure_net(cur, board_id, net_name, actor_kind)
        vid = str(op.get("via_id") or _new_uuidv7())
        cur.execute(
            "INSERT INTO vias (id, board_id, net_id, x_nm, y_nm, drill_nm, diameter_nm, start_layer, end_layer, via_kind, provenance, locked, rev_lamport) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'through', ?, 0, 1)",
            (vid, board_id, nid, int(op.get("x_nm", 0)), int(op.get("y_nm", 0)), int(op.get("drill_nm", 300_000)), int(op.get("diameter_nm", 600_000)), str(op.get("start_layer") or "F.Cu"), str(op.get("end_layer") or "B.Cu"), prov),
        )
        changed_entities.append(net_name)
        geom = True
    elif tag == "REASSIGN_PIN":
        sig, pin, ref = str(op.get("signal") or "GPIO_LED"), str(op.get("pin") or "PB3"), str(op.get("refdes") or "U1")
        pin_updates[sig] = pin
        changed_entities.append(ref)
        elec = True
    elif tag == "SET_LOCK" and row is not None:
        cid, ref, *_ = row
        cur.execute("UPDATE components SET locked = ? WHERE id = ?", (1 if op.get("locked") else 0, cid))
        changed_entities.append(str(ref))
    return geom, elec, pin_updates


def commit_tx(
    con: sqlite3.Connection,
    req: Dict[str, Any],
    *,
    history_dir: Optional[pathlib.Path] = None,
    proj_dir: Optional[pathlib.Path] = None,
    echo_ring: Optional[EchoSuppressionRing] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Execute a serialized HW-IR transaction enforcing `--base-rev` (409) & `locked=1` (423)."""
    origin_pane_id = str(req.get("origin_pane_id") or "workstation")
    principal = str(req.get("_auth_principal") or "agent").strip().lower()
    raw_actor_kind = req.get("actor_kind")
    if principal == "agent" and str(raw_actor_kind or "").strip().lower() == "human":
        return 403, {"applied": False, "error_code": "ACTOR_SPOOF_REJECTED", "message": "Agent principal cannot claim actor_kind='human'"}
    actor_kind = "agent" if principal == "agent" else str(raw_actor_kind or "human")
    summary = str(req.get("summary") or f"TX from {origin_pane_id}")
    ops = list(req.get("ops") or [])

    agent_role = req.get("agent_role")
    if agent_role is not None and str(agent_role).strip():
        try:
            from .acp_orchestrator import check_agent_role_capability
        except ImportError:
            from acp_orchestrator import check_agent_role_capability  # type: ignore[no-redef]
        denial = check_agent_role_capability(str(agent_role), verb="hw_patch", ops=ops)
        if denial is not None:
            return 403, denial

    resolved_proj = pathlib.Path(proj_dir).resolve() if proj_dir is not None else _REPO_ROOT
    resolved_hist = pathlib.Path(history_dir) if history_dir is not None else DEFAULT_HISTORY_DIR
    ring = echo_ring if echo_ring is not None else _ECHO_RING

    pre_row = con.execute("SELECT id, name, rev_lamport FROM projects LIMIT 1").fetchone()
    proj_id = str(pre_row[0]) if pre_row else _new_uuidv7()
    proj_name = str(pre_row[1]) if pre_row else "untitled"
    pre_rev = int(pre_row[2]) if pre_row else 1

    base_rev = req.get("base_rev")
    if base_rev is not None and int(base_rev) != pre_rev:
        return 409, {
            "applied": False,
            "error_code": "REVISION_CONFLICT",
            "message": f"Stale base_rev={int(base_rev)} (current rev_id={pre_rev})",
            "expected_rev": pre_rev,
            "got_rev": int(base_rev),
            "rev_id": pre_rev,
        }

    changed_entities: List[str] = []
    deleted_refdes: List[str] = []
    pre_entities = _current_entities(con)

    try:
        with broker_tx(con, actor_kind=actor_kind, allow_lock_override=0, lock_path=lock_path) as tx_con:
            cur = tx_con.cursor()
            board_row = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
            board_id = str(board_row[0]) if board_row else _new_uuidv7()
            for op in ops:
                _apply_tx_op(cur, board_id, op, actor_kind, len(pre_entities), changed_entities, deleted_refdes)
            cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
            new_rev = int(cur.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0])
    except sqlite3.IntegrityError as exc:
        msg = str(exc)
        if "KERNEL_LOCK_VIOLATION" in msg:
            return 423, {
                "applied": False,
                "error_code": "KERNEL_LOCK_VIOLATION",
                "message": msg,
                "rev_id": pre_rev,
                "violet_ghost": {"ops": ops, "origin_pane_id": origin_pane_id, "reason": msg},
            }
        return 400, {"applied": False, "error_code": "DB_INTEGRITY_ERROR", "message": msg, "rev_id": pre_rev}
    except Exception as exc:
        return 400, {"applied": False, "error_code": "INVALID_TX_OP", "message": str(exc), "rev_id": pre_rev}

    post_entities = _current_entities(con)
    fwd_payload = json.dumps({"proj_dir": str(resolved_proj), "ops": ops, "post_entities": post_entities})
    inv_payload = json.dumps({"proj_dir": str(resolved_proj), "pre_entities": pre_entities})
    with broker_tx(con, actor_kind="human", allow_lock_override=1, lock_path=lock_path) as patch_con:
        patch_con.execute(
            "INSERT INTO hardware_patches (patch_id, project_id, actor_kind, actor_id, lamport_ts, forward_ops_json, inverse_ops_json, undone, applied_at_utc, summary) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), ?)",
            (_new_uuidv7(), proj_id, actor_kind if actor_kind in ("human", "agent", "compiler", "import") else "human", origin_pane_id, new_rev, fwd_payload, inv_payload, summary),
        )

    patch_record = {
        "rev_id": new_rev,
        "project_id": proj_id,
        "actor": actor_kind,
        "origin_pane_id": origin_pane_id,
        "summary": summary,
        "ops": ops,
        "changed_entities": sorted(set(changed_entities)),
        "deleted_refdes": sorted(set(deleted_refdes)),
        "recorded_at_utc": _iso_utc(_utc_now()),
    }
    patch_text = json.dumps(patch_record, indent=2, sort_keys=True) + "\n"
    ring.record_write(sha256_text(patch_text))
    atomic_write_text(resolved_hist / f"rev_{new_rev}.patch.json", patch_text)

    changed_set = set(changed_entities)
    changed_deltas = [e for e in post_entities if e["refdes"] in changed_set]
    return 200, {
        "applied": True,
        "type": "STATE_DELTA",
        "project_name": proj_name,
        "rev_id": new_rev,
        "actor": actor_kind,
        "origin_pane_id": origin_pane_id,
        "summary": summary,
        "changed_entities": sorted(changed_set),
        "changed_deltas": changed_deltas,
        "deleted_refdes": sorted(set(deleted_refdes)),
        "entities": post_entities if len(post_entities) <= 15 and not changed_deltas else changed_deltas,
    }


def undo_or_redo_tx(
    con: sqlite3.Connection,
    redo: bool = False,
    origin_pane_id: str = "global-hotkey",
    *,
    proj_dir: Optional[pathlib.Path] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Tuple[int, Dict[str, Any]]:
    row = con.execute(
        f"SELECT seq_id, forward_ops_json, inverse_ops_json FROM hardware_patches "
        f"WHERE undone = {1 if redo else 0} ORDER BY seq_id {'ASC' if redo else 'DESC'} LIMIT 1"
    ).fetchone()
    if not row:
        return 400, {"applied": False, "error": f"Nothing to {'redo' if redo else 'undo'}"}
    seq_id, fwd_raw, inv_raw = int(row[0]), str(row[1]), str(row[2])
    payload = json.loads(fwd_raw if redo else inv_raw)
    if not isinstance(payload, dict):
        return 400, {"applied": False, "error": "Legacy patch format cannot be replayed via tx/undo"}
    entities_target = list(payload.get("post_entities" if redo else "pre_entities") or [])
    with broker_tx(con, actor_kind="human", allow_lock_override=1, lock_path=lock_path) as tx_con:
        cur = tx_con.cursor()
        board_row = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
        board_id = str(board_row[0]) if board_row else _new_uuidv7()
        target_ids = {e["id"] for e in entities_target}
        for r in cur.execute("SELECT id FROM components").fetchall():
            if str(r[0]) not in target_ids:
                cur.execute("DELETE FROM components WHERE id = ?", (r[0],))
        for e in entities_target:
            existing = cur.execute("SELECT id FROM components WHERE id = ?", (e["id"],)).fetchone()
            if existing:
                cur.execute(
                    "UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ?, value_str = ?, mpn = ?, locked = ? WHERE id = ?",
                    (e["x_nm"], e["y_nm"], e["rot_mdeg"], e["side"], e["value"], e["mpn"], 1 if e["locked"] else 0, e["id"]),
                )
            else:
                cur.execute(
                    "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, "
                    "x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd, params_json, provenance, locked, rev_lamport) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'Device:Generic', 'general', ?, ?, ?, ?, 2400000, 1600000, 0.0, 0.05, '{}', 'human', ?, 1)",
                    (e["id"], board_id, e["refdes"], e["value"], e["mpn"], e.get("package", "0603"), "Resistor_SMD:R_0603_1608Metric", e["x_nm"], e["y_nm"], e["rot_mdeg"], e["side"], 1 if e["locked"] else 0),
                )
        cur.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")
        cur.execute("UPDATE hardware_patches SET undone = ? WHERE seq_id = ?", (0 if redo else 1, seq_id))
        new_rev = int(cur.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0])

    return 200, {
        "applied": True,
        "type": "STATE_DELTA",
        "rev_id": new_rev,
        "origin_pane_id": origin_pane_id,
        "action": "redo" if redo else "undo",
        "entities": _current_entities(con),
    }


def decision_add(
    con: sqlite3.Connection,
    *,
    project_id: str,
    title: str,
    rationale: str,
    constraints: Optional[Dict[str, Any]] = None,
    superseded_by: Optional[str] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Record an Architecture/Design Decision Record in `design_decisions`."""
    did = _new_uuidv7()
    created = _iso_utc(_utc_now())
    cjson = json.dumps(constraints or {}, sort_keys=True)
    with broker_tx(con, actor_kind="human", allow_lock_override=0, lock_path=lock_path) as tx_con:
        tx_con.execute(
            """
            CREATE TABLE IF NOT EXISTS design_decisions (
                decision_id      TEXT PRIMARY KEY,
                project_id       TEXT NOT NULL,
                title            TEXT NOT NULL,
                rationale        TEXT NOT NULL,
                constraints_json TEXT NOT NULL DEFAULT '{}',
                superseded_by    TEXT,
                created_at_utc   TEXT NOT NULL
            )
            """
        )
        tx_con.execute(
            "INSERT INTO design_decisions (decision_id, project_id, title, rationale, constraints_json, superseded_by, created_at_utc) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (did, project_id, title, rationale, cjson, superseded_by, created),
        )
    return {
        "decision_id": did,
        "project_id": project_id,
        "title": title,
        "rationale": rationale,
        "constraints": constraints or {},
        "superseded_by": superseded_by,
        "created_at_utc": created,
    }


def decision_list(con: sqlite3.Connection, *, project_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """List Architecture/Design Decision Records from `design_decisions`."""
    try:
        if project_id:
            rows = con.execute(
                "SELECT decision_id, project_id, title, rationale, constraints_json, superseded_by, created_at_utc "
                "FROM design_decisions WHERE project_id = ? ORDER BY rowid ASC",
                (project_id,),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT decision_id, project_id, title, rationale, constraints_json, superseded_by, created_at_utc "
                "FROM design_decisions ORDER BY rowid ASC"
            ).fetchall()
    except sqlite3.Error:
        return []
    return [
        {
            "decision_id": str(r[0]),
            "project_id": str(r[1]),
            "title": str(r[2]),
            "rationale": str(r[3]),
            "constraints": json.loads(str(r[4] or "{}")),
            "superseded_by": str(r[5]) if r[5] is not None else None,
            "created_at_utc": str(r[6]),
        }
        for r in rows
    ]


def _branch_db_path(worktrees_root: pathlib.Path, branch_id: str) -> pathlib.Path:
    safe_id = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in branch_id.strip()) or "branch-0"
    return pathlib.Path(worktrees_root) / safe_id / "board.vd.db"


def branch_create(
    con: sqlite3.Connection,
    *,
    branch_id: str,
    worktrees_root: Optional[pathlib.Path] = None,
    main_db: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Create an isolated WAL snapshot under `.vd-worktrees/<branch_id>/board.vd.db`."""
    root = pathlib.Path(worktrees_root) if worktrees_root is not None else DEFAULT_WORKTREES_ROOT
    wt_db = _branch_db_path(root, branch_id)
    wt_db.parent.mkdir(parents=True, exist_ok=True)
    dst = sqlite3.connect(str(wt_db))
    try:
        con.backup(dst)
    finally:
        dst.close()
    return {"branch_id": branch_id, "dir": wt_db.parent, "db_path": wt_db}


def branch_compare(
    con: sqlite3.Connection,
    *,
    branch_id: str,
    worktrees_root: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Compare a speculative worktree DB against main without mutating main."""
    root = pathlib.Path(worktrees_root) if worktrees_root is not None else DEFAULT_WORKTREES_ROOT
    wt_db = _branch_db_path(root, branch_id)
    if not wt_db.is_file():
        raise FileNotFoundError(f"Worktree branch '{branch_id}' not found at {wt_db}")
    wt_con = sqlite3.connect(str(wt_db))
    try:
        main_map = {
            str(r[0]): (str(r[1]), int(r[2]), int(r[3]), int(r[4]), str(r[5]), str(r[6]), int(r[7]))
            for r in con.execute(
                "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str, locked FROM components WHERE COALESCE(deleted, 0) = 0"
            ).fetchall()
        }
        wt_rows = wt_con.execute(
            "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str FROM components WHERE COALESCE(deleted, 0) = 0"
        ).fetchall()
    finally:
        wt_con.close()

    diffs: List[Dict[str, Any]] = []
    lock_conflicts: List[Dict[str, Any]] = []
    for cid, ref, x_nm, y_nm, rot_mdeg, side, val in wt_rows:
        cid_s = str(cid)
        m = main_map.get(cid_s)
        if m is None:
            diffs.append({"component_id": cid_s, "refdes": str(ref), "kind": "ADDED"})
            continue
        _, mx, my, mrot, mside, mval, mlocked = m
        if (int(x_nm), int(y_nm), int(rot_mdeg), str(side), str(val)) != (mx, my, mrot, mside, mval):
            entry = {"component_id": cid_s, "refdes": str(ref), "kind": "MODIFIED", "locked": bool(mlocked)}
            diffs.append(entry)
            if mlocked == 1:
                lock_conflicts.append(entry)
    return {
        "branch_id": branch_id,
        "changed_count": len(diffs),
        "diffs": diffs,
        "lock_conflicts": lock_conflicts,
    }


def branch_merge(
    con: sqlite3.Connection,
    *,
    branch_id: str,
    worktrees_root: Optional[pathlib.Path] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Merge unlocked worktree deltas into main under `broker_tx`, turning locked edits into Violet Ghosts."""
    root = pathlib.Path(worktrees_root) if worktrees_root is not None else DEFAULT_WORKTREES_ROOT
    wt_db = _branch_db_path(root, branch_id)
    if not wt_db.is_file():
        raise FileNotFoundError(f"Worktree branch '{branch_id}' not found at {wt_db}")
    wt_con = sqlite3.connect(str(wt_db))
    merged_count = 0
    violet_ghosts: List[Dict[str, Any]] = []
    try:
        wt_rows = wt_con.execute(
            "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str FROM components WHERE COALESCE(deleted, 0) = 0"
        ).fetchall()
    finally:
        wt_con.close()

    with broker_tx(con, actor_kind="agent", allow_lock_override=0, lock_path=lock_path) as tx_con:
        main_rows = {
            str(r[0]): (str(r[1]), int(r[2]), int(r[3]), int(r[4]), str(r[5]), str(r[6]), int(r[7]))
            for r in tx_con.execute(
                "SELECT id, refdes, x_nm, y_nm, rot_mdeg, side, value_str, locked FROM components WHERE COALESCE(deleted, 0) = 0"
            ).fetchall()
        }
        for cid, ref, x_nm, y_nm, rot_mdeg, side, val in wt_rows:
            cid_s = str(cid)
            m_row = main_rows.get(cid_s)
            if m_row is None:
                continue
            _, mx, my, mrot, mside, mval, mlocked = m_row
            if (int(x_nm), int(y_nm), int(rot_mdeg), str(side), str(val)) == (mx, my, mrot, mside, mval):
                continue
            if mlocked == 1:
                violet_ghosts.append(
                    {
                        "component_id": cid_s,
                        "refdes": str(ref),
                        "branch_id": branch_id,
                        "proposed": {"x_nm": int(x_nm), "y_nm": int(y_nm), "rot_mdeg": int(rot_mdeg)},
                        "locked_main": {"x_nm": mx, "y_nm": my, "rot_mdeg": mrot},
                        "status": "VIOLET_GHOST_CONFLICT",
                    }
                )
                continue
            tx_con.execute(
                "UPDATE components SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ?, value_str = ? WHERE id = ?",
                (int(x_nm), int(y_nm), int(rot_mdeg), str(side), str(val), cid_s),
            )
            merged_count += 1
        if merged_count:
            tx_con.execute("UPDATE projects SET rev_lamport = rev_lamport + 1")

    return {
        "branch_id": branch_id,
        "merged_count": merged_count,
        "violet_ghosts": violet_ghosts,
        "ok": len(violet_ghosts) == 0,
    }


def verify_artifact_magic(path: pathlib.Path, kind: str) -> Tuple[bool, str]:
    """Validate >= 16 bytes and genuine file magic header for hardware export artifacts."""
    target = pathlib.Path(path)
    if not target.is_file():
        return False, f"Artifact missing: {target}"
    raw = target.read_bytes()
    if len(raw) < 16:
        return False, f"Artifact too small ({len(raw)} bytes < 16)"

    k = kind.strip().lower()
    head_txt = raw[:4096].decode("utf-8", errors="ignore")
    stripped = head_txt.lstrip()

    if k == "gerber":
        ok = any(tok in head_txt for tok in ("%FSLA", "%MOMM", "%MOIN", "G04", "%ADD"))
        return (ok, "OK" if ok else "Missing Gerber RS-274X header")
    if k == "excellon":
        ok = ("M48" in head_txt) and any(tok in head_txt for tok in ("METRIC", "INCH", "T1", "T01", "M30"))
        return (ok, "OK" if ok else "Missing Excellon M48 header")
    if k == "step":
        ok = stripped.startswith("ISO-10303-21;") and "HEADER;" in head_txt
        return (ok, "OK" if ok else "Missing ISO-10303-21 STEP header")
    if k == "kicad_pcb":
        ok = stripped.startswith("(kicad_pcb")
        return (ok, "OK" if ok else "Missing (kicad_pcb S-expression header")
    if k == "kicad_sch":
        ok = stripped.startswith("(kicad_sch")
        return (ok, "OK" if ok else "Missing (kicad_sch S-expression header")
    if k == "pdf":
        ok = raw.startswith(b"%PDF-")
        return (ok, "OK" if ok else "Missing %PDF- header")
    if k == "ipc2581":
        ok = "<IPC-2581" in head_txt
        return (ok, "OK" if ok else "Missing <IPC-2581 XML root element")
    if k == "gds":
        ok = raw[:4] == b"\x00\x06\x00\x02"
        return (ok, "OK" if ok else "Missing GDSII HEADER record (0x0006 0x0002)")
    return False, f"Unsupported artifact kind: {kind}"


def ensure_mcp_handle_tables(con: sqlite3.Connection) -> None:
    con.executescript(_MCP_HANDLES_DDL)
    if con.in_transaction:
        con.commit()


def _expires_utc(ttl_ms: int) -> str:
    dt = _utc_now() + datetime.timedelta(milliseconds=max(1000, int(ttl_ms)))
    return _iso_utc(dt)


def _row_to_task_dict(row: Tuple[Any, ...]) -> Dict[str, Any]:
    return {
        "task_id": str(row[0]),
        "principal_id": str(row[1]),
        "status": str(row[2]),
        "input_requests": json.loads(str(row[3] or "[]")),
        "result_or_error": json.loads(str(row[4])) if row[4] is not None else None,
        "ttl_ms": int(row[5]),
        "expires_at_utc": str(row[6]),
        "rev_id": int(row[7]),
        "cancel_requested": int(row[8]),
    }


def _row_to_elicit_dict(row: Tuple[Any, ...]) -> Dict[str, Any]:
    return {
        "handle_id": str(row[0]),
        "task_id": str(row[1]) if row[1] is not None else None,
        "principal_id": str(row[2]),
        "status": str(row[3]),
        "input_requests": json.loads(str(row[4] or "[]")),
        "result_or_error": json.loads(str(row[5])) if row[5] is not None else None,
        "ttl_ms": int(row[6]),
        "expires_at_utc": str(row[7]),
        "rev_id": int(row[8]),
        "cancel_requested": int(row[9]),
    }


def create_task_handle(
    con: sqlite3.Connection,
    principal_id: str,
    rev_id: int,
    ttl_ms: int,
    input_requests: Optional[List[Dict[str, Any]]] = None,
    *,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    ensure_mcp_handle_tables(con)
    task_id = secrets.token_urlsafe(24)
    exp = _expires_utc(ttl_ms)
    req_json = json.dumps(input_requests or [])
    with broker_tx(con, actor_kind="agent", lock_path=lock_path) as tx_con:
        tx_con.execute(
            "INSERT INTO mcp_task_handles (task_id, principal_id, status, input_requests_json, result_or_error_json, ttl_ms, expires_at_utc, rev_id, cancel_requested) "
            "VALUES (?, ?, 'working', ?, NULL, ?, ?, ?, 0)",
            (task_id, principal_id, req_json, int(ttl_ms), exp, int(rev_id)),
        )
    return get_task_handle(con, task_id, principal_id)


def get_task_handle(con: sqlite3.Connection, task_id: str, principal_id: str) -> Dict[str, Any]:
    ensure_mcp_handle_tables(con)
    row = con.execute(
        "SELECT task_id, principal_id, status, input_requests_json, result_or_error_json, ttl_ms, expires_at_utc, rev_id, cancel_requested "
        "FROM mcp_task_handles WHERE task_id = ? AND principal_id = ?",
        (task_id, principal_id),
    ).fetchone()
    if row is None:
        raise HandleNotFoundError("Handle not found")
    return _row_to_task_dict(tuple(row))


def update_task_handle(
    con: sqlite3.Connection,
    task_id: str,
    principal_id: str,
    *,
    status: Optional[str] = None,
    input_requests: Optional[List[Dict[str, Any]]] = None,
    result_or_error: Optional[Any] = None,
    cancel_requested: Optional[int] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    cur = get_task_handle(con, task_id, principal_id)
    new_status = status if status is not None else cur["status"]
    new_reqs = json.dumps(input_requests if input_requests is not None else cur["input_requests"])
    new_res = json.dumps(result_or_error) if result_or_error is not None else (
        json.dumps(cur["result_or_error"]) if cur["result_or_error"] is not None else None
    )
    new_cancel = int(cancel_requested) if cancel_requested is not None else int(cur["cancel_requested"])
    with broker_tx(con, actor_kind="agent", lock_path=lock_path) as tx_con:
        res = tx_con.execute(
            "UPDATE mcp_task_handles SET status = ?, input_requests_json = ?, result_or_error_json = ?, cancel_requested = ? "
            "WHERE task_id = ? AND principal_id = ?",
            (new_status, new_reqs, new_res, new_cancel, task_id, principal_id),
        )
        if res.rowcount == 0:
            raise HandleNotFoundError("Handle not found")
    return get_task_handle(con, task_id, principal_id)


def request_task_cancel(
    con: sqlite3.Connection,
    task_id: str,
    principal_id: str,
    *,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    return update_task_handle(con, task_id, principal_id, status="cancelled", cancel_requested=1, lock_path=lock_path)


def create_elicitation_handle(
    con: sqlite3.Connection,
    principal_id: str,
    rev_id: int,
    ttl_ms: int,
    *,
    task_id: Optional[str] = None,
    input_requests: Optional[List[Dict[str, Any]]] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    ensure_mcp_handle_tables(con)
    handle_id = secrets.token_urlsafe(24)
    exp = _expires_utc(ttl_ms)
    req_json = json.dumps(input_requests or [])
    with broker_tx(con, actor_kind="agent", lock_path=lock_path) as tx_con:
        tx_con.execute(
            "INSERT INTO mcp_elicitation_handles (handle_id, task_id, principal_id, status, input_requests_json, result_or_error_json, ttl_ms, expires_at_utc, rev_id, cancel_requested) "
            "VALUES (?, ?, ?, 'input_required', ?, NULL, ?, ?, ?, 0)",
            (handle_id, task_id, principal_id, req_json, int(ttl_ms), exp, int(rev_id)),
        )
    row = con.execute(
        "SELECT handle_id, task_id, principal_id, status, input_requests_json, result_or_error_json, ttl_ms, expires_at_utc, rev_id, cancel_requested "
        "FROM mcp_elicitation_handles WHERE handle_id = ? AND principal_id = ?",
        (handle_id, principal_id),
    ).fetchone()
    if row is None:
        raise HandleNotFoundError("Handle not found")
    return _row_to_elicit_dict(tuple(row))


def resolve_elicitation_handle(
    con: sqlite3.Connection,
    handle_id: str,
    principal_id: str,
    *,
    status: str = "completed",
    result_or_error: Optional[Any] = None,
    lock_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    ensure_mcp_handle_tables(con)
    res_json = json.dumps(result_or_error) if result_or_error is not None else None
    with broker_tx(con, actor_kind="human", lock_path=lock_path) as tx_con:
        upd = tx_con.execute(
            "UPDATE mcp_elicitation_handles SET status = ?, result_or_error_json = ? WHERE handle_id = ? AND principal_id = ?",
            (status, res_json, handle_id, principal_id),
        )
        if upd.rowcount == 0:
            raise HandleNotFoundError("Handle not found")
    row = con.execute(
        "SELECT handle_id, task_id, principal_id, status, input_requests_json, result_or_error_json, ttl_ms, expires_at_utc, rev_id, cancel_requested "
        "FROM mcp_elicitation_handles WHERE handle_id = ? AND principal_id = ?",
        (handle_id, principal_id),
    ).fetchone()
    if row is None:
        raise HandleNotFoundError("Handle not found")
    return _row_to_elicit_dict(tuple(row))
