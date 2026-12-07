"""M-ACT-07 (M-CRIT-09, M-CRIT-11) unified SQLite schema, durable control plane, and SQLite undo tests."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import board_store  # noqa: E402
import db_queries  # noqa: E402
import fab_pack_engine  # noqa: E402
import sync_propagator  # noqa: E402


def test_unified_schema_migrations_and_fk_indexes(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "unified.vd.db"
    con = board_store.init_db(db_path)
    try:
        res = db_queries.apply_hwir_migrations(con)
        assert res["checksums"]
        cols = {r[1] for r in con.execute("PRAGMA table_info(schema_migrations)").fetchall()}
        assert {"version", "filename", "sha256", "applied_at_utc"}.issubset(cols)

        idxs = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        assert "idx_boards_project_id" in idxs
        assert "idx_nets_net_class_id" in idxs

        board_cols = {r[1] for r in con.execute("PRAGMA table_info(boards)").fetchall()}
        assert "outline_polygon_nm" in board_cols
        assert "deleted" in board_cols
    finally:
        con.close()


def test_fab_bundle_survives_ram_wipe_and_checks_gate_preconditions(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "durable_fab.vd.db"
    con = board_store.init_db(db_path)
    try:
        pid = board_store.seed_reference_board(con)
        pcb = _ROOT / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_pcb"
        fake_art = {"cas_artifact": {"artifact_path": str(pcb), "sha256": "0" * 64}}
        monkeypatch.setattr(fab_pack_engine._BRIDGE, "export_gerbers_and_drill", lambda p: fake_art)
        monkeypatch.setattr(fab_pack_engine._BRIDGE, "export_step", lambda p, subst_models=False: fake_art)
        xml_file = tmp_path / "ipc.xml"
        xml_file.write_text("<IPC-2581><Content/></IPC-2581>", encoding="utf-8")
        monkeypatch.setattr(fab_pack_engine._BRIDGE, "export_ipc2581", lambda p: {"cas_artifact": {"artifact_path": str(xml_file), "sha256": "0" * 64}})
        monkeypatch.setattr(fab_pack_engine, "_generate_pcbdraw_svgs", lambda p, s, d: {"top_svg": "", "bottom_svg": ""})
        fab_pack_engine.build_fab_bundle(pcb, con=con)

        # Wipe in-memory cache to simulate daemon restart
        monkeypatch.setattr(fab_pack_engine, "_LAST_BUNDLE_LOCK_STATE", {})
        st, body = fab_pack_engine.authorize_gate8_signoff(
            {"actor": "dev", "actor_role": "engineer", "human_confirmed": True},
            con=con,
            principal="human",
        )
        assert st == 200 and body.get("release_authorized") is True

        # Now mark G3 failed in project_runtime_state -> Gate 8 must fail closed 409
        con.execute(
            "INSERT OR REPLACE INTO project_runtime_state (project_id, dlp_tier, agent_mode, current_gate, gate_verdicts_json, updated_at_utc) "
            "VALUES (?, 'NDA_AIRGAPPED', 'COPILOT', 'G3_PHYSICS_SANITY', ?, '2026-01-01T00:00:00Z')",
            (pid, json.dumps({"G2": "PASS", "G3": "FAIL"})),
        )
        con.commit()
        st2, body2 = fab_pack_engine.authorize_gate8_signoff(
            {"actor": "dev", "actor_role": "engineer", "human_confirmed": True},
            con=con,
            principal="human",
        )
        assert st2 == 409 and body2.get("error_code") == "GATE_PRECONDITION_FAILED"
    finally:
        con.close()


def test_single_sqlite_undo_redo_survives_without_ram_stack(tmp_path: pathlib.Path) -> None:
    assert not hasattr(sync_propagator, "_UNDO_STACK")
    db_path = tmp_path / "undo.vd.db"
    con = board_store.init_db(db_path)
    try:
        board_store.seed_reference_board(con)
        row = con.execute("SELECT id, x_nm, y_nm FROM components WHERE locked = 0 LIMIT 1").fetchone()
        assert row is not None
        cid, orig_x, orig_y = str(row[0]), int(row[1]), int(row[2])

        st, _ = sync_propagator.commit_tx(
            con,
            {
                "_auth_principal": "human",
                "actor_kind": "human",
                "ops": [{"op": "MOVE_COMPONENT", "component_id": cid, "x_nm": orig_x + 2_000_000, "y_nm": orig_y}],
            },
        )
        assert st == 200
        st_u, _ = sync_propagator.undo_or_redo_tx(con, redo=False)
        assert st_u == 200
        x_after_undo = int(con.execute("SELECT x_nm FROM components WHERE id = ?", (cid,)).fetchone()[0])
        assert x_after_undo == orig_x

        st_r, _ = sync_propagator.undo_or_redo_tx(con, redo=True)
        assert st_r == 200
        x_after_redo = int(con.execute("SELECT x_nm FROM components WHERE id = ?", (cid,)).fetchone()[0])
        assert x_after_redo == orig_x + 2_000_000
    finally:
        con.close()


def test_agent_proposals_and_runtime_state_survive_ram_wipe(tmp_path: pathlib.Path) -> None:
    import acp_orchestrator
    import agent_routes

    db_path = tmp_path / "durable_agent.vd.db"
    con = board_store.init_db(db_path)
    try:
        board_store.seed_reference_board(con)
        acp_orchestrator.set_dlp_policy(tier="PRIVATE_CLOUD_OK", mode="AUTONOMOUS", con=con)
        # Simulate RAM wipe
        acp_orchestrator._DLP_TIER = "NDA_AIRGAPPED"
        acp_orchestrator._AGENT_MODE = "COPILOT"
        pol = acp_orchestrator.get_dlp_policy(con=con)
        assert pol["tier"] == "PRIVATE_CLOUD_OK"
        assert pol["mode"] == "AUTONOMOUS"

        prop = {
            "proposal_id": "prop-durable-1",
            "status": "pending",
            "summary": "Durable test proposal",
            "ops": [],
        }
        agent_routes._store_proposal(prop, con=con)
        agent_routes._PROPOSAL_STORE.clear()
        loaded = agent_routes._load_proposal_db(con, "prop-durable-1")
        assert loaded is not None and loaded["summary"] == "Durable test proposal"
        agent_routes._update_proposal_status_db(con, "prop-durable-1", "rejected")
        loaded2 = agent_routes._load_proposal_db(con, "prop-durable-1")
        assert loaded2 is not None and loaded2["status"] == "rejected"
    finally:
        con.close()
