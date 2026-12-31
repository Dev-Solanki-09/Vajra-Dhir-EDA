"""Core tests for cli_anything.vajra backend integration (board_store + broker)."""

from __future__ import annotations

import json
import pathlib
from click.testing import CliRunner


def test_vajra_summary_decision_commit_and_undo(tmp_path: pathlib.Path) -> None:
    from cli_anything.vajra.core.board_session import init_board_db
    from cli_anything.vajra.vajra_cli import cli

    db_path = tmp_path / "board.vd.db"
    init_info = init_board_db(db_path, seed=True)
    assert init_info["rev_id"] >= 1

    runner = CliRunner()
    res_sum = runner.invoke(cli, ["summary", "--db", str(db_path), "--json"])
    assert res_sum.exit_code == 0, res_sum.output
    sum_data = json.loads(res_sum.output)
    assert sum_data["kind"] == "board_summary"
    assert sum_data["component_count"] >= 1

    res_dec = runner.invoke(
        cli,
        ["decision", "add", "--db", str(db_path), "--title", "Keep 4L stackup", "--rationale", "USB 90 ohm", "--json"],
    )
    assert res_dec.exit_code == 0, res_dec.output
    dec_data = json.loads(res_dec.output)
    assert dec_data["title"] == "Keep 4L stackup"

    res_list = runner.invoke(cli, ["decision", "list", "--db", str(db_path), "--json"])
    assert res_list.exit_code == 0
    assert len(json.loads(res_list.output)["decisions"]) == 1

    # Mismatched --base-rev exits 2 with StructuredRecoveryHint
    bad_commit = runner.invoke(
        cli,
        ["commit", "--db", str(db_path), "--base-rev", "999", "--ops-json", "[]", "--json"],
    )
    assert bad_commit.exit_code == 2
    assert json.loads(bad_commit.output)["error_code"] == "REVISION_CONFLICT"

    # Human-locked entity cannot be mutated when agent commits (default actor=agent -> KERNEL_LOCK_VIOLATION 423)
    import sqlite3
    import broker as vd_broker

    con = sqlite3.connect(str(db_path))
    row = con.execute("SELECT refdes FROM components WHERE deleted = 0 LIMIT 1").fetchone()
    assert row is not None
    refdes = str(row[0])
    with vd_broker.broker_tx(con, actor_kind="human", allow_lock_override=1):
        con.execute("UPDATE components SET locked = 1 WHERE refdes = ?", (refdes,))
    rev_now = int(con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0])
    con.close()

    locked_ops = json.dumps([{"op": "MOVE_COMPONENT", "refdes": refdes, "x_nm": 12_000_000, "y_nm": 3_000_000}])
    lock_res = runner.invoke(
        cli,
        ["commit", "--db", str(db_path), "--base-rev", str(rev_now), "--ops-json", locked_ops, "--json"],
    )
    assert lock_res.exit_code != 0
    lock_payload = json.loads(lock_res.output)
    assert lock_payload["http_status"] == 423
    assert "KERNEL_LOCK_VIOLATION" in json.dumps(lock_payload)

    # Regression test (3.2b): unauthenticated --actor human or VD_ACTOR_PRINCIPAL=human MUST clamp to agent -> 423
    spoof_res = runner.invoke(
        cli,
        ["commit", "--db", str(db_path), "--base-rev", str(rev_now), "--actor", "human", "--ops-json", locked_ops, "--json"],
        env={"VD_ACTOR_PRINCIPAL": "human", "VD_SESSION_TOKEN": "real-daemon-human-secret"},
    )
    assert spoof_res.exit_code != 0
    spoof_payload = json.loads(spoof_res.output)
    assert spoof_payload["http_status"] == 423
    assert "KERNEL_LOCK_VIOLATION" in json.dumps(spoof_payload)
