"""Backend adapter for cli_anything.vajra calling real board_store and broker primitives."""

from __future__ import annotations

import json
import pathlib
from typing import Any, Dict, List, Optional

from cli_anything.vd_common.human_bridge import commit_tx_via_daemon, verify_human_session_token
from cli_anything.vd_common.vd_context_packer import pack_board_summary
from cli_anything.vd_common.vd_harness_guard import VdGuardContext, ensure_backend_paths

ensure_backend_paths("packages/vd-daemon/src")

import board_store  # noqa: E402
import broker  # noqa: E402


def _open_con(db_path: pathlib.Path):
    return board_store.init_db(pathlib.Path(db_path))


def _snap_rev(snap: Dict[str, Any], default: int = 0) -> int:
    proj = snap.get("project")
    if isinstance(proj, dict) and proj.get("rev_lamport") is not None:
        return int(proj["rev_lamport"])
    if snap.get("rev_id") is not None:
        return int(snap["rev_id"])
    return default


def init_board_db(db_path: pathlib.Path, *, seed: bool = True) -> Dict[str, Any]:
    target = pathlib.Path(db_path)
    con = _open_con(target)
    try:
        proj_id = board_store.seed_reference_board(con) if seed else ""
        snap = board_store.load_snapshot(con) if seed else {"project": {"rev_lamport": 0}, "components": [], "nets": []}
        return {
            "db_path": str(target),
            "project_id": proj_id,
            "seeded": bool(seed),
            "rev_id": _snap_rev(snap, 1 if seed else 0),
        }
    finally:
        con.close()


def get_board_summary(
    db_path: pathlib.Path,
    *,
    base_rev: Optional[int] = None,
    dry_run: bool = False,
    max_tokens: int = 450,
) -> Dict[str, Any]:
    target = pathlib.Path(db_path)
    with VdGuardContext(db_path=target, base_rev=base_rev, dry_run=dry_run, command_hint="cli-anything-vajra summary"):
        con = _open_con(target)
        try:
            snap = board_store.load_snapshot(con)
            board_state = {
                "board": snap.get("board", {}).get("name") or target.stem,
                "rev_id": _snap_rev(snap, 0),
                "components": [
                    {
                        "ref": c.get("refdes") or c.get("ref"),
                        "x_nm": c.get("x_nm", 0),
                        "y_nm": c.get("y_nm", 0),
                        "subsystem": c.get("functional_group", "general"),
                    }
                    for c in snap.get("components", [])
                ],
                "nets": [
                    {
                        "name": n.get("name"),
                        "voltage_mv": int(float(n["nominal_voltage_v"]) * 1000)
                        if n.get("nominal_voltage_v") is not None
                        else n.get("voltage_mv"),
                    }
                    for n in snap.get("nets", [])
                ],
            }
            return pack_board_summary(board_state, max_tokens=max_tokens)
        finally:
            con.close()


def commit_board_ops(
    db_path: pathlib.Path,
    *,
    ops: List[Dict[str, Any]],
    summary: str = "cli-anything-vajra patch",
    base_rev: Optional[int] = None,
    dry_run: bool = False,
    actor: Optional[str] = None,
    human_token: Optional[str] = None,
) -> Dict[str, Any]:
    target = pathlib.Path(db_path)
    # Security (3.2b): reject unauthenticated --actor human / env escalation; clamp to agent unless verified daemon human token matches
    _ = actor
    is_verified_human = verify_human_session_token(human_token)
    resolved_actor = "human" if is_verified_human else "agent"

    with VdGuardContext(db_path=target, base_rev=base_rev, dry_run=dry_run, command_hint="cli-anything-vajra commit") as guard:
        if dry_run:
            return {"applied": True, "dry_run": True, "rev_id": guard.current_rev, "ops_count": len(ops), "actor": resolved_actor}

        req: Dict[str, Any] = {
            "origin_pane_id": "cli-anything-vajra",
            "actor_kind": resolved_actor,
            "summary": summary,
            "ops": ops,
        }
        if base_rev is not None:
            req["base_rev"] = int(base_rev)

        # Single-writer anti-split-brain: route through live loopback daemon if reachable
        daemon_res = commit_tx_via_daemon(req, human_token=human_token)
        if not daemon_res.get("offline_standalone", True):
            body = dict(daemon_res.get("body") or {})
            body["http_status"] = int(daemon_res.get("http_status", 200))
            body["via_daemon"] = True
            body["offline_standalone"] = False
            return body

        # Offline standalone fallback: local single-writer broker only (never split-brain propagator)
        con = _open_con(target)
        try:
            local_req = dict(req)
            local_req["_auth_principal"] = resolved_actor
            status_code, result = broker.commit_tx(con, local_req, proj_dir=target.parent)
            result["http_status"] = status_code
            result["via_daemon"] = False
            result["offline_standalone"] = True
            return result
        finally:
            con.close()


def undo_redo_board(db_path: pathlib.Path, *, redo: bool = False) -> Dict[str, Any]:
    target = pathlib.Path(db_path)
    with VdGuardContext(db_path=target, command_hint="cli-anything-vajra undo"):
        con = _open_con(target)
        try:
            status_code, res = broker.undo_or_redo_tx(con, redo=redo, origin_pane_id="cli-anything-vajra")
            res["http_status"] = status_code
            return res
        finally:
            con.close()


def add_decision(
    db_path: pathlib.Path,
    *,
    title: str,
    rationale: str,
    constraints_json: str = "{}",
) -> Dict[str, Any]:
    target = pathlib.Path(db_path)
    with VdGuardContext(db_path=target, command_hint="cli-anything-vajra decision add"):
        con = _open_con(target)
        try:
            row = con.execute("SELECT id FROM projects LIMIT 1").fetchone()
            project_id = str(row[0]) if row else "default-project"
            constraints = json.loads(constraints_json) if constraints_json else {}
            return broker.decision_add(
                con,
                project_id=project_id,
                title=title,
                rationale=rationale,
                constraints=constraints,
            )
        finally:
            con.close()


def list_decisions(db_path: pathlib.Path) -> Dict[str, Any]:
    target = pathlib.Path(db_path)
    with VdGuardContext(db_path=target, command_hint="cli-anything-vajra decision list"):
        con = _open_con(target)
        try:
            items = broker.decision_list(con)
            return {"decisions": items, "count": len(items)}
        finally:
            con.close()
