"""M-ACT-03 (M-CRIT-02, M-CRIT-06, M-CRIT-18) atomicity, strict JSON, idempotency, and auditor tests."""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import db_tx  # noqa: E402
import independent_auditor  # noqa: E402
from board_store import init_db  # noqa: E402

_HUMAN_TOKEN = "vd-m-act-03-human-tok"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _raw_req(
    base: str,
    method: str,
    path: str,
    token: str,
    raw_body: bytes,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    headers = {"X-VD-Token": token, "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    r = urllib.request.Request(f"{base}{path}", data=raw_body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_reset_actor_ctx_rolls_back_dirty_transaction(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "dirty.vd.db")
    try:
        con.execute(
            "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) "
            "VALUES ('p1', 'proj', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G4_VIRTUAL_LAB', 'jlcpcb_4l_7628', 18.0, 40.0, '{}', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE projects SET rev_lamport = 99 WHERE id = 'p1'")
        assert con.in_transaction
        db_tx.reset_actor_ctx(con)
        row = con.execute("SELECT rev_lamport FROM projects WHERE id = 'p1'").fetchone()
        assert int(row[0]) == 1
    finally:
        con.close()


def test_independent_auditor_vetoes_stale_accepted_approval(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "auditor.vd.db")
    try:
        con.execute(
            "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) "
            "VALUES ('p1', 'proj', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G4_VIRTUAL_LAB', 'jlcpcb_4l_7628', 18.0, 40.0, '{}', 2, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS revision_approvals (
                approval_id TEXT PRIMARY KEY,
                rev_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected','expired','invalidated_rev_drift'))
            )
            """
        )
        con.execute("INSERT INTO revision_approvals (approval_id, rev_id, status) VALUES ('apr-1', 1, 'accepted')")
        con.commit()
        out = independent_auditor.run_isolated_independent_audit(
            con, {"error_count": 0, "warning_count": 0, "required_unknown_count": 0}
        )
        assert out["veto"] is True
        assert any("stale revision approval" in r for r in out["veto_reasons"])
    finally:
        con.close()


def test_live_patch_rollback_invalid_json_and_idempotency_conflict(tmp_path: pathlib.Path) -> None:
    db_dir = tmp_path / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env["VD_DB_DIR"] = str(db_dir)
    env["VD_SESSION_TOKEN"] = _HUMAN_TOKEN

    proc = subprocess.Popen(
        [sys.executable, str(_DAEMON_SRC / "daemon.py"), str(port)],
        cwd=str(_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(60):
            try:
                st, _ = _raw_req(base, "GET", "/api/v1/health", _HUMAN_TOKEN, b"")
                if st == 200:
                    break
            except Exception:
                time.sleep(0.2)
        else:
            pytest.fail("vd-daemon failed to start")

        st_b, board = _raw_req(base, "GET", "/api/v1/board", _HUMAN_TOKEN, b"")
        assert st_b == 200
        comp = next(c for c in board["components"] if not c.get("locked"))
        comp_id = comp["id"]
        orig_x = int(comp["x_nm"])
        orig_rev = int(board.get("rev_lamport") or board.get("lamport") or 0)

        # 1. Malformed non-empty JSON -> 400 INVALID_JSON
        st_bad, body_bad = _raw_req(base, "POST", "/api/v1/patch", _HUMAN_TOKEN, b"{broken-json")
        assert st_bad == 400 and body_bad.get("error") == "INVALID_JSON"

        # 2. Mid-batch KeyError (Op 1 valid move, Op 2 SET_LOCK missing 'locked') -> MUST roll back Op 1!
        patch_payload = json.dumps(
            {
                "actor_kind": "human",
                "ops": [
                    {"op": "MOVE_COMPONENT", "component_id": comp_id, "x_nm": orig_x + 5_000_000, "y_nm": int(comp["y_nm"])},
                    {"op": "SET_LOCK"},
                ],
            }
        ).encode("utf-8")
        st_p, _ = _raw_req(base, "POST", "/api/v1/patch", _HUMAN_TOKEN, patch_payload)
        assert st_p == 400

        _, board_after = _raw_req(base, "GET", "/api/v1/board", _HUMAN_TOKEN, b"")
        comp_after = next(c for c in board_after["components"] if c["id"] == comp_id)
        assert int(comp_after["x_nm"]) == orig_x
        assert int(board_after.get("rev_lamport") or board_after.get("lamport") or 0) == orig_rev

        # 3. Idempotency-Key reused with different body -> 409 IDEMPOTENCY_KEY_CONFLICT
        unlocked = next(c for c in board_after["components"] if not c.get("locked"))
        hdrs = {"Idempotency-Key": "idem-conflict-1"}
        b1 = json.dumps({"component_id": unlocked["id"], "dx_nm": 1000, "dy_nm": 0}).encode("utf-8")
        b2 = json.dumps({"component_id": unlocked["id"], "dx_nm": 9000, "dy_nm": 0}).encode("utf-8")
        st1, _ = _raw_req(base, "POST", "/api/v1/agent-simulate-move", _HUMAN_TOKEN, b1, hdrs)
        st2, body2 = _raw_req(base, "POST", "/api/v1/agent-simulate-move", _HUMAN_TOKEN, b2, hdrs)
        assert st1 == 200
        assert st2 == 409 and body2.get("error_code") == "IDEMPOTENCY_KEY_CONFLICT"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
