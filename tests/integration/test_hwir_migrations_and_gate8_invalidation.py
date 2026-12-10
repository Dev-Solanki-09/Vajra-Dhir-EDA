import hashlib
import pathlib
import shutil
import sqlite3
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import approval_ledger  # noqa: E402
import artifact_graph  # noqa: E402
import db_queries  # noqa: E402
import fab_pack_engine  # noqa: E402


def test_hwir_migrations_idempotent_and_checksum_enforced(tmp_path: pathlib.Path) -> None:
    schema_copy = tmp_path / "schema"
    shutil.copytree(_ROOT / "packages" / "hw-ir" / "schema", schema_copy)

    con = sqlite3.connect(":memory:")
    try:
        res1 = db_queries.apply_hwir_migrations(con, schema_dir=schema_copy)
        assert res1["applied"] == ["001", "002", "003", "0004", "005", "006"]
        assert res1["skipped"] == []

        tables = {
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"projects", "boards", "drc_waivers", "pec_net_constraints", "schema_migrations"}.issubset(tables)

        # Replay must be idempotent
        res2 = db_queries.apply_hwir_migrations(con, schema_dir=schema_copy)
        assert res2["applied"] == []
        assert res2["skipped"] == ["001", "002", "003", "0004", "005", "006"]

        # Tampering with an already-applied migration must fail closed
        (schema_copy / "003_pec_ir.sql").write_text("-- tampered\n", encoding="utf-8")
        with pytest.raises(db_queries.InternalSchemaError, match="SCHEMA_MIGRATION_CHECKSUM_MISMATCH"):
            db_queries.apply_hwir_migrations(con, schema_dir=schema_copy)
    finally:
        con.close()


def test_gate8_signoff_rejects_stale_upstream_and_rev_drift(tmp_path: pathlib.Path) -> None:
    pcb_file = tmp_path / "board.kicad_pcb"
    pcb_text_v1 = '(kicad_pcb (version 20240108) (generator "test"))\n'
    pcb_file.write_text(pcb_text_v1, encoding="utf-8")
    pcb_sha_v1 = hashlib.sha256(pcb_text_v1.encode("utf-8")).hexdigest()

    con = sqlite3.connect(":memory:")
    saved_state = dict(fab_pack_engine._LAST_BUNDLE_LOCK_STATE)
    try:
        db_queries.apply_hwir_migrations(con)
        con.execute(
            """
            INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate,
                target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc)
            VALUES ('proj-1', 'Test', 'pcb', 'PRIVATE_CLOUD_OK', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK',
                'jlcpcb_4l_7628', '{}', 5, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """
        )
        con.commit()

        fab_pack_engine._LAST_BUNDLE_LOCK_STATE.clear()
        fab_pack_engine._LAST_BUNDLE_LOCK_STATE.update(
            {
                "manifest_sha256": "m" * 64,
                "pcb_sha256": pcb_sha_v1,
                "pcb_path": str(pcb_file),
                "release_dir": str(tmp_path),
                "preflight_technical_pass": True,
            }
        )
        artifact_graph.record_artifact(
            con,
            artifact_id="fab_bundle:test",
            project_id="proj-1",
            artifact_kind="gerber",
            artifact_sha256="m" * 64,
            upstream_sha256_map={"pcb": pcb_sha_v1},
        )

        # Clean fresh signoff passes when human confirms and hashes match
        status, body = fab_pack_engine.authorize_gate8_signoff(
            {"actor": "alice@example.com", "actor_role": "human", "human_confirmed": True},
            con=con,
        )
        assert status == 200
        assert body["release_authorized"] is True

        # Modifying PCB on disk invalidates downstream artifacts and blocks Gate 8
        pcb_file.write_text(pcb_text_v1 + "(segment)\n", encoding="utf-8")
        status2, body2 = fab_pack_engine.authorize_gate8_signoff(
            {"actor": "alice@example.com", "actor_role": "human", "human_confirmed": True},
            con=con,
        )
        assert status2 == 403
        assert body2["error_code"] == "APPROVAL_STALE"
        assert body2["release_authorized"] is False

        # Restore disk PCB to isolate DB STALE_INVALIDATED enforcement
        pcb_file.write_text(pcb_text_v1, encoding="utf-8")
        status3, body3 = fab_pack_engine.authorize_gate8_signoff(
            {"actor": "alice@example.com", "actor_role": "human", "human_confirmed": True},
            con=con,
        )
        assert status3 == 403
        assert body3["error_code"] == "APPROVAL_STALE"
        assert "fab_bundle:test" in body3["stale_artifacts"]

        # Refresh artifact, bind revision approval at rev 5, then advance project rev_lamport to 6
        artifact_graph.record_artifact(
            con,
            artifact_id="fab_bundle:test",
            project_id="proj-1",
            artifact_kind="gerber",
            artifact_sha256="m" * 64,
            upstream_sha256_map={"pcb": pcb_sha_v1},
        )
        ledger = tmp_path / "approvals.jsonl"
        apr = approval_ledger.create_bound_approval(
            con,
            ledger,
            kind="gate8_release",
            payload={"manifest_sha256": "m" * 64},
            project_id="proj-1",
            rev_id=5,
            patch_id="patch-5",
            approval_id="apr-rev5",
        )
        assert apr["status"] == "pending"
        res_ok = approval_ledger.resolve_bound_approval(
            con, ledger, "apr-rev5", accept=True, current_rev_id=5
        )
        assert res_ok["ok"] is True

        con.execute("UPDATE projects SET rev_lamport = 6 WHERE id = 'proj-1'")
        con.commit()
        status4, body4 = fab_pack_engine.authorize_gate8_signoff(
            {
                "actor": "alice@example.com",
                "actor_role": "human",
                "human_confirmed": True,
                "approval_id": "apr-rev5",
            },
            con=con,
        )
        assert status4 == 403
        assert body4["error_code"] == "APPROVAL_STALE"
        apr_status = con.execute(
            "SELECT status FROM revision_approvals WHERE approval_id = 'apr-rev5'"
        ).fetchone()[0]
        assert apr_status == "invalidated_rev_drift"
    finally:
        fab_pack_engine._LAST_BUNDLE_LOCK_STATE.clear()
        fab_pack_engine._LAST_BUNDLE_LOCK_STATE.update(saved_state)
        con.close()
