"""Subphase 2.1 TDD suite: SQLite 006_pads_and_gate_receipts + gate_ledger.py."""

from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_SYM_SRC = _ROOT / "packages" / "symbolic-verifier" / "src"
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
for _p in (str(_SYM_SRC), str(_DAEMON_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import db_queries  # noqa: E402
import gate_ledger  # noqa: E402


def _setup_project_db(artifact_bytes: bytes = b"board-v1") -> tuple[sqlite3.Connection, str, str]:
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys = ON;")
    db_queries.apply_hwir_migrations(con)
    sha = hashlib.sha256(artifact_bytes).hexdigest()
    pid = "01900000-0000-7000-8000-000000000001"
    con.execute(
        """
        INSERT INTO projects (
            id, name, domain, dlp_class, autonomy_level, current_gate,
            target_fab_or_pdk, spec_contract_json, rev_lamport,
            created_at_utc, updated_at_utc, current_artifact_sha256
        )
        VALUES (?, 'GateTest', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK',
                'jlcpcb_4l_7628', '{}', 1, '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z', ?)
        """,
        (pid, sha),
    )
    con.commit()
    return con, pid, sha


def test_fake_gate_insert_rejected_by_trigger() -> None:
    con = sqlite3.connect(":memory:")
    try:
        db_queries.apply_hwir_migrations(con)
        with pytest.raises(sqlite3.IntegrityError, match="GATE_PROOF_REQUIRED"):
            con.execute(
                """
                INSERT INTO projects (
                    id, name, domain, dlp_class, autonomy_level, current_gate,
                    target_fab_or_pdk, spec_contract_json, rev_lamport,
                    created_at_utc, updated_at_utc
                )
                VALUES ('p-fake', 'Fake', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G4_PLACEMENT_SOLVED',
                        'jlcpcb_4l_7628', '{}', 1, '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z')
                """
            )
    finally:
        con.close()


def test_update_gate_without_receipt_or_with_failing_receipt_rejected() -> None:
    con, pid, sha = _setup_project_db()
    try:
        # No receipt -> blocked
        with pytest.raises(sqlite3.IntegrityError, match="GATE_PROOF_REQUIRED"):
            con.execute(
                "UPDATE projects SET current_gate = 'G2_SCHEMATIC_FORMAL' WHERE id = ?",
                (pid,),
            )

        # Receipt with error_count > 0 -> blocked
        gate_ledger.record_gate_receipt(
            con,
            project_id=pid,
            gate_id="G2_SCHEMATIC_FORMAL",
            artifact_sha256=sha,
            solver_tool="kicode-erc",
            passed=True,
            error_count=1,
            report={"errors": ["unconnected"]},
        )
        with pytest.raises(sqlite3.IntegrityError, match="GATE_PROOF_REQUIRED"):
            con.execute(
                "UPDATE projects SET current_gate = 'G2_SCHEMATIC_FORMAL' WHERE id = ?",
                (pid,),
            )

        # Receipt for wrong artifact_sha256 -> blocked
        gate_ledger.record_gate_receipt(
            con,
            project_id=pid,
            gate_id="G2_SCHEMATIC_FORMAL",
            artifact_sha256="0" * 64,
            solver_tool="kicode-erc",
            passed=True,
            error_count=0,
            report={"errors": []},
        )
        with pytest.raises(sqlite3.IntegrityError, match="GATE_PROOF_REQUIRED"):
            con.execute(
                "UPDATE projects SET current_gate = 'G2_SCHEMATIC_FORMAL' WHERE id = ?",
                (pid,),
            )
    finally:
        con.close()


def test_skipping_g2_refused_both_python_and_sql() -> None:
    con, pid, sha = _setup_project_db()
    try:
        gate_ledger.record_gate_receipt(
            con,
            project_id=pid,
            gate_id="G3_PHYSICS_SANITY",
            artifact_sha256=sha,
            solver_tool="pint-sympy",
            passed=True,
            error_count=0,
            report={},
        )
        with pytest.raises(gate_ledger.GateLedgerError, match="GATE_SKIP_FORBIDDEN|PRECONDITION"):
            gate_ledger.advance_gate(con, pid, "G3_PHYSICS_SANITY", sha)

        with pytest.raises(sqlite3.IntegrityError, match="GATE_PROOF_REQUIRED"):
            con.execute(
                "UPDATE projects SET current_gate = 'G3_PHYSICS_SANITY' WHERE id = ?",
                (pid,),
            )
    finally:
        con.close()


def test_monotonic_g1_to_g8_and_one_byte_edit_resets_g4_to_g1() -> None:
    con, pid, sha_v1 = _setup_project_db(b"board-v1")
    try:
        gates = [
            ("G2_SCHEMATIC_FORMAL", "kicode-erc"),
            ("G3_PHYSICS_SANITY", "symbolic-verifier"),
            ("G4_PLACEMENT_SOLVED", "vd-placer"),
            ("G5_ROUTING_COMPLETE", "vd-router"),
            ("G6_PHYSICAL_DRC", "vd-cad-geom"),
            ("G7_SIGNAL_POWER_INTEGRITY", "pdn-solver"),
            ("G8_MANUFACTURING_CAM", "cam-pnp"),
        ]
        for gate_id, tool in gates[:3]:
            gate_ledger.record_gate_receipt(
                con,
                project_id=pid,
                gate_id=gate_id,
                artifact_sha256=sha_v1,
                solver_tool=tool,
                passed=True,
                error_count=0,
                report={"ok": True},
            )
            new_gate = gate_ledger.advance_gate(con, pid, gate_id, sha_v1)
            assert new_gate == gate_id

        cur = con.execute("SELECT current_gate FROM projects WHERE id = ?", (pid,)).fetchone()[0]
        assert cur == "G4_PLACEMENT_SOLVED"

        # 1-byte change in artifact invalidates G4 -> G1_SPEC_LOCK via SQL trigger!
        sha_v2 = hashlib.sha256(b"board-v2").hexdigest()
        gate_ledger.update_artifact_sha256(con, pid, sha_v2)
        cur_after = con.execute("SELECT current_gate FROM projects WHERE id = ?", (pid,)).fetchone()[0]
        assert cur_after == "G1_SPEC_LOCK"

        # Now progress cleanly G1 -> G8 on sha_v2
        for gate_id, tool in gates:
            gate_ledger.record_gate_receipt(
                con,
                project_id=pid,
                gate_id=gate_id,
                artifact_sha256=sha_v2,
                solver_tool=tool,
                passed=True,
                error_count=0,
                report={"sha": sha_v2},
            )
            assert gate_ledger.advance_gate(con, pid, gate_id, sha_v2) == gate_id

        assert con.execute("SELECT current_gate FROM projects WHERE id = ?", (pid,)).fetchone()[0] == "G8_MANUFACTURING_CAM"
    finally:
        con.close()


def test_adr_design_decisions_and_component_pads_and_tx_journal() -> None:
    con, pid, _sha = _setup_project_db()
    try:
        d1 = gate_ledger.record_decision(
            con,
            project_id=pid,
            title="Use 4-layer 7628 stackup",
            rationale="Required for 50 Ohm microstrip and continuous GND plane.",
            constraints={"layers": 4, "z0_ohm": 50},
        )
        d2 = gate_ledger.record_decision(
            con,
            project_id=pid,
            title="Upgrade to 6-layer HDI stackup",
            rationale="BGA 0.4mm fanout requires microvias.",
            constraints={"layers": 6},
            supersedes_decision_id=d1,
        )
        decisions = gate_ledger.list_decisions(con, pid)
        assert len(decisions) == 2
        by_id = {d["decision_id"]: d for d in decisions}
        assert by_id[d1]["superseded_by"] == d2
        assert json.loads(by_id[d2]["constraints_json"])["layers"] == 6

        rev = gate_ledger.append_tx_journal(
            con,
            project_id=pid,
            actor_kind="human",
            origin_pane_id="pcb-2d",
            forward_ops=[{"op": "move", "refdes": "U1", "x_nm": 10_000_000}],
            inverse_ops=[{"op": "move", "refdes": "U1", "x_nm": 5_000_000}],
        )
        assert rev >= 1
        pad_cols = {str(r[1]) for r in con.execute("PRAGMA table_info(component_pads)").fetchall()}
        assert {
            "id", "component_id", "pad_number", "net_id", "x_nm", "y_nm",
            "size_x_nm", "size_y_nm", "rot_mdeg", "drill_nm", "pad_type",
            "pad_shape", "layers_json",
        }.issubset(pad_cols)
    finally:
        con.close()
