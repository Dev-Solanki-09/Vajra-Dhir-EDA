"""True Separate-Process Independent Auditor reading read-only immutable snapshots (<300 LOC)."""

from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any, Dict


_CHILD_SCRIPT = """
import json, pathlib, sqlite3, sys
db_path = pathlib.Path(sys.argv[1])
con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
out = {"isolated_process": True, "pid": int(__import__("os").getpid()), "veto": False, "veto_reasons": []}
try:
    locked_comps = [r["refdes"] for r in con.execute("SELECT refdes FROM components WHERE locked = 1 AND COALESCE(deleted, 0) = 0").fetchall()]
    locked_vias = con.execute("SELECT COUNT(*) FROM vias WHERE locked = 1 AND COALESCE(deleted, 0) = 0").fetchone()[0]
    ctx = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
    missing_ratings = []
    for r in con.execute("SELECT refdes, value_str, package_name, params_json FROM components WHERE COALESCE(deleted, 0) = 0").fetchall():
        ref = str(r["refdes"] or "")
        params = json.loads(r["params_json"] or "{}")
        if ref.startswith("C") and "v_rating_v" not in params and "V" not in str(r["value_str"] or "").upper():
            missing_ratings.append({"refdes": ref, "missing": "v_rating_v"})
        elif ref.startswith("L") and "i_sat_a" not in params:
            missing_ratings.append({"refdes": ref, "missing": "i_sat_a"})
    stale_waivers = con.execute("SELECT COUNT(*) FROM drc_waivers WHERE status = 'invalidated_geom_changed'").fetchone()[0]
    invalid_approvals = 0
    tbl = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='revision_approvals'").fetchone()
    if tbl:
        invalid_approvals = con.execute("SELECT COUNT(*) FROM revision_approvals WHERE status IN ('pending', 'accepted') AND rev_id < (SELECT rev_lamport FROM projects LIMIT 1)").fetchone()[0]
    if stale_waivers > 0:
        out["veto"] = True
        out["veto_reasons"].append(f"{stale_waivers} DRC waiver(s) invalidated by geometry change")
    if invalid_approvals > 0:
        out["veto"] = True
        out["veto_reasons"].append(f"{invalid_approvals} stale revision approval(s) still active")
    out.update({
        "locked_components": locked_comps,
        "locked_vias_count": int(locked_vias),
        "tx_actor_ctx": {"actor_kind": ctx["actor_kind"], "allow_lock_override": int(ctx["allow_lock_override"])} if ctx else None,
        "unknown_ratings": missing_ratings,
        "stale_waivers": int(stale_waivers),
        "verdict": "VETOED" if out["veto"] else ("NEEDS_EVIDENCE" if missing_ratings else "PASS"),
    })
finally:
    con.close()
print(json.dumps(out))
"""


def _snapshot_sqlite_to_file(con: sqlite3.Connection, dst: pathlib.Path) -> None:
    dst_con = sqlite3.connect(str(dst))
    try:
        con.backup(dst_con)
    finally:
        dst_con.close()


def run_isolated_independent_audit(
    con: sqlite3.Connection,
    diagnostics: Dict[str, Any],
    timeout_sec: float = 15.0,
) -> Dict[str, Any]:
    """Spawns a separate read-only child Python verifier (zero shared DB connection or self-grading)."""
    if con is None:
        return {"auditor": "hermes-dual-context-auditor", "isolated_context": False, "veto": True, "verdict": "FAILED_INTERNAL"}

    with tempfile.TemporaryDirectory(prefix="vd_ind_audit_") as tmp_dir:
        snap_db = pathlib.Path(tmp_dir) / "readonly_snapshot.sqlite"
        _snapshot_sqlite_to_file(con, snap_db)
        env = {"PYTHONUTF8": "1", "PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        proc = subprocess.run(
            [sys.executable, "-c", _CHILD_SCRIPT, str(snap_db)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"VD_INDEPENDENT_AUDITOR_FAILED: {proc.stderr.strip()[:400]}")
        child_res = json.loads(proc.stdout.strip().splitlines()[-1])

    err_cnt = int(diagnostics.get("error_count", 0))
    req_unknowns = int(diagnostics.get("required_unknown_count", 0))
    veto = bool(child_res.get("veto")) or err_cnt > 0
    if child_res.get("verdict") == "NEEDS_EVIDENCE" and err_cnt == 0 and not child_res.get("veto"):
        final_verdict = "NEEDS_EVIDENCE"
    elif veto:
        final_verdict = "NEEDS_REMEDIATION"
    elif req_unknowns > 0:
        final_verdict = "NEEDS_EVIDENCE"
    else:
        final_verdict = "PASS"

    return {
        "auditor": "hermes-dual-context-auditor",
        "isolated_context": True,
        "independent_pid": child_res.get("pid"),
        "parent_pid": os.getpid(),
        "read_only_snapshot": True,
        "error_count": err_cnt,
        "warning_count": int(diagnostics.get("warning_count", 0)),
        "required_unknown_count": req_unknowns,
        "human_locked_entities": len(child_res.get("locked_components") or []),
        "locked_vias_count": int(child_res.get("locked_vias_count", 0)),
        "veto": veto,
        "veto_reasons": child_res.get("veto_reasons") or [],
        "unknown_ratings": child_res.get("unknown_ratings") or [],
        "verdict": final_verdict,
        "findings": (diagnostics.get("diagnostics") or [])[:8],
    }
