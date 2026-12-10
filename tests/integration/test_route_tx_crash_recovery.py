#!/usr/bin/env python3
"""
Phase 3.1.3 crash-recovery verification:
Injects simulated crashes after PREPARED, VALIDATED, STAGED, and COMMITTED phases
of RouteTransactionManager, then verifies reconcile_incomplete_transactions() brings
live PCB SHA-256, HW-IR rev_lamport/patches, and route_transactions journal into a consistent state.
"""

from __future__ import annotations

import hashlib
import pathlib
import sqlite3
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "vd-daemon" / "src"))

from routing.route_recovery import reconcile_incomplete_transactions  # noqa: E402
from routing.route_transaction import RouteTransactionError, RouteTransactionManager  # noqa: E402


class _SimulatedCrash(RuntimeError):
    pass


def _init_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for ddl in sorted((ROOT / "packages" / "hw-ir" / "schema").glob("*.sql")):
        con.executescript(ddl.read_text(encoding="utf-8"))
    con.execute(
        "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_min_c, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) VALUES ('p1','tx_test','pcb','NDA_AIRGAPPED','L3_GATE_COPILOT','G1_SPEC_LOCK','jlcpcb_4l_7628',20.0,0,50,'{}',1,'2026-12-02T00:00:00Z','2026-12-02T00:00:00Z')"
    )
    con.execute(
        "INSERT INTO boards VALUES ('b1','p1','main','rigid_pcb','[[0,0],[60000000,0],[60000000,40000000],[0,40000000]]',1600000,4,'human',0,NULL,1,0)"
    )
    con.commit()
    return con


ORIG_PCB = '(kicad_pcb (version 20260101) (generator "test") (net 0 "") (net 1 "VIN"))\n'
CAND_PCB = '(kicad_pcb (version 20260101) (generator "test") (net 0 "") (net 1 "VIN") (segment (start 1 1) (end 5 1) (width 0.3) (layer "F.Cu") (net 1) (uuid "seg1")))\n'


@pytest.mark.parametrize("crash_after", ["PREPARED", "VALIDATED", "STAGED", "COMMITTED"])
def test_route_tx_crash_recovery_reconciles_consistently(crash_after: str) -> None:
    con = _init_db()
    try:
        with tempfile.TemporaryDirectory(prefix=f"vd_tx_{crash_after}_") as td:
            pcb_path = pathlib.Path(td) / "board.kicad_pcb"
            pcb_path.write_bytes(ORIG_PCB.encode("utf-8"))
            orig_sha = hashlib.sha256(ORIG_PCB.encode("utf-8")).hexdigest()
            cand_sha = hashlib.sha256(CAND_PCB.encode("utf-8")).hexdigest()

            def _fault_hook(stage: str, _rec: dict) -> None:
                if stage == crash_after:
                    raise _SimulatedCrash(f"Simulated crash at {stage}")

            mgr = RouteTransactionManager(con, pcb_path, fault_hook=_fault_hook)
            with pytest.raises(_SimulatedCrash):
                rec = mgr.prepare()
                rec = mgr.validate(rec, CAND_PCB)
                rec, _ = mgr.stage(rec, CAND_PCB)
                rec, _ = mgr.commit_hwir(rec, orig_pcb_text=ORIG_PCB, routed_new_segs_count=1, total_len_mm=4.0)
                mgr.reconcile(rec)

            res = reconcile_incomplete_transactions(con, pcb_path)
            assert res["reconciled_count"] == 1
            live_sha = hashlib.sha256(pcb_path.read_bytes()).hexdigest()
            patch_cnt = con.execute("SELECT COUNT(*) FROM hardware_patches").fetchone()[0]
            tx_state = con.execute("SELECT state FROM route_transactions LIMIT 1").fetchone()[0]

            if crash_after in ("PREPARED", "VALIDATED", "STAGED"):
                assert live_sha == orig_sha
                assert patch_cnt == 0
                assert tx_state == "ROLLED_BACK"
            else:
                assert live_sha == cand_sha
                assert patch_cnt == 1
                assert tx_state == "RECONCILED"
    finally:
        con.close()


def test_route_tx_rejects_concurrent_pcb_modification() -> None:
    con = _init_db()
    try:
        with tempfile.TemporaryDirectory(prefix="vd_tx_race_") as td:
            pcb_path = pathlib.Path(td) / "board.kicad_pcb"
            pcb_path.write_bytes(ORIG_PCB.encode("utf-8"))
            mgr = RouteTransactionManager(con, pcb_path)
            rec = mgr.prepare()
            # Simulate human/external modification mid-routing
            pcb_path.write_bytes((ORIG_PCB + "; external edit\n").encode("utf-8"))
            with pytest.raises(RouteTransactionError, match="Live PCB changed"):
                mgr.validate(rec, CAND_PCB)
    finally:
        con.close()
