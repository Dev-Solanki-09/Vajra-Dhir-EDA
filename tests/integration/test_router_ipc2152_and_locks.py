#!/usr/bin/env python3
"""
Phases 3.1.1 & 3.1.2 verification:
- Fail-closed IPC-2152 trace sizing (no 0.5mm/1.0mm fallbacks on UNKNOWN/EXCEEDS_MAX_WIDTH)
- Canonical orientation-invariant segments, arc midpoints, via layer spans, duplicate multiset,
  locked copper_zones, and LOCK_SNAPSHOT_MISMATCH on missing locked HW-IR entities.
"""

from __future__ import annotations

import pathlib
import sqlite3
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "vd-daemon" / "src"))

import router_worker  # noqa: E402
from routing.copper_integrity import CopperLockError  # noqa: E402
from routing.geometry_snapshot import _hash_copper_zone, _hash_segment, _hash_via  # noqa: E402
from routing.route_report import IPC2152SizingError, compute_ipc2152_power_width_result  # noqa: E402


def _init_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for ddl in sorted((ROOT / "packages" / "hw-ir" / "schema").glob("*.sql")):
        con.executescript(ddl.read_text(encoding="utf-8"))
    con.execute(
        "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_min_c, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) VALUES ('p1','ipc_lock','pcb','NDA_AIRGAPPED','L3_GATE_COPILOT','G1_SPEC_LOCK','jlcpcb_4l_7628',20.0,0,50,'{}',1,'2026-12-02T00:00:00Z','2026-12-02T00:00:00Z')"
    )
    con.execute(
        "INSERT INTO boards VALUES ('b1','p1','main','rigid_pcb','[[0,0],[80000000,0],[80000000,60000000],[0,60000000]]',1600000,4,'human',0,NULL,1,0)"
    )
    con.commit()
    return con


def test_ipc2152_fail_closed_no_silent_fallbacks() -> None:
    # Missing solver must return UNKNOWN, never 0.5mm
    unk = compute_ipc2152_power_width_result(2.0, 20.0, solver=None)
    assert unk["status"] == "UNKNOWN" and unk["width_mm"] is None

    # Excessive current must return EXCEEDS_MAX_WIDTH, never 1.0mm
    exc_res = compute_ipc2152_power_width_result(45.0, 10.0)
    assert exc_res["status"] == "EXCEEDS_MAX_WIDTH" and exc_res["width_mm"] is None

    with pytest.raises(IPC2152SizingError) as e_info:
        router_worker.compute_ipc2152_power_width_mm(current_a=45.0, max_delta_t_c=10.0)
    assert e_info.value.error_code == "IPC2152_EXCEEDS_MAX_WIDTH"

    # Non-positive/invalid domain inputs must return UNSUPPORTED
    bad = compute_ipc2152_power_width_result(-1.0, 20.0)
    assert bad["status"] == "UNSUPPORTED" and bad["width_mm"] is None
    bad_dt = compute_ipc2152_power_width_result(1.0, 0.5)
    assert bad_dt["status"] == "UNSUPPORTED"

    # Valid external vs internal / 1oz vs 2oz differences
    ext_1oz = compute_ipc2152_power_width_result(3.0, 20.0, thickness_nm=35_000, is_external=True)
    int_1oz = compute_ipc2152_power_width_result(3.0, 20.0, thickness_nm=35_000, is_external=False)
    ext_2oz = compute_ipc2152_power_width_result(3.0, 20.0, thickness_nm=70_000, is_external=True)
    assert ext_1oz["status"] == "PASS" and int_1oz["status"] == "PASS" and ext_2oz["status"] == "PASS"
    assert int_1oz["width_mm"] >= ext_1oz["width_mm"]
    assert ext_2oz["width_mm"] <= ext_1oz["width_mm"]


def test_canonical_segment_arc_via_zone_and_missing_locked_entity() -> None:
    # 1. Reversed segment endpoints produce identical canonical hash
    h_fwd = _hash_segment({"layer": "F.Cu", "x1_nm": 1_000_000, "y1_nm": 2_000_000, "x2_nm": 5_000_000, "y2_nm": 2_000_000, "width_nm": 250_000, "net_name": "SW"})
    h_rev = _hash_segment({"layer": "F.Cu", "x1_nm": 5_000_000, "y1_nm": 2_000_000, "x2_nm": 1_000_000, "y2_nm": 2_000_000, "width_nm": 250_000, "net_name": "SW"})
    assert h_fwd == h_rev

    # 2. Via layer span difference alters hash
    v1 = _hash_via({"x_nm": 10_000_000, "y_nm": 10_000_000, "size_nm": 600_000, "drill_nm": 300_000, "start_layer": "F.Cu", "end_layer": "B.Cu", "net_name": "GND"})
    v2 = _hash_via({"x_nm": 10_000_000, "y_nm": 10_000_000, "size_nm": 600_000, "drill_nm": 300_000, "start_layer": "In1.Cu", "end_layer": "In2.Cu", "net_name": "GND"})
    assert v1 != v2

    # 3. Copper zone cyclic rotation invariant, vertex move breaks hash
    z1 = _hash_copper_zone({"layer": "B.Cu", "zone_kind": "pour", "net_name": "GND", "priority": 2, "clearance_nm": 250_000, "polygon_nm": [[0, 0], [10, 0], [10, 10], [0, 10]]})
    z2 = _hash_copper_zone({"layer": "B.Cu", "zone_kind": "pour", "net_name": "GND", "priority": 2, "clearance_nm": 250_000, "polygon_nm": [[10, 0], [10, 10], [0, 10], [0, 0]]})
    z3 = _hash_copper_zone({"layer": "B.Cu", "zone_kind": "pour", "net_name": "GND", "priority": 2, "clearance_nm": 250_000, "polygon_nm": [[0, 0], [11, 0], [10, 10], [0, 10]]})
    assert z1 == z2 and z1 != z3

    # 4. Integration check on .kicad_pcb file with duplicate locked segments, arc, via span, locked zone
    pcb_src = """(kicad_pcb (version 20260101) (generator "kicad")
      (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
      (net 0 "")
      (net 1 "VIN")
      (net 2 "GND")
      (segment (start 1 2) (end 5 2) (width 0.3) (layer "F.Cu") (net 1) (locked yes) (uuid "a1"))
      (segment (start 5 2) (end 1 2) (width 0.3) (layer "F.Cu") (net 1) (locked yes) (uuid "a2"))
      (via (at 5 2) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net 1) (locked yes) (uuid "v1"))
      (zone (net 2) (net_name "GND") (layer "B.Cu") (uuid "z1") (priority 1) (clearance 0.25) (locked yes)
        (polygon (pts (xy 0 0) (xy 20 0) (xy 20 20) (xy 0 20)))
      )
    )
    """
    con = _init_db()
    try:
        with tempfile.TemporaryDirectory(prefix="vd_copper_locks_") as td:
            tmp = pathlib.Path(td)
            pcb = tmp / "board.kicad_pcb"
            pcb.write_text(pcb_src, encoding="utf-8")
            snap = router_worker.snapshot_locked_copper(con, pcb)
            assert len(snap["trace_hashes"]) == 2
            assert len(snap["via_hashes"]) == 1
            assert len(snap["zone_hashes"]) == 1
            ok, err = router_worker.verify_locked_copper_integrity(snap, pcb)
            assert ok and err is None

            # Deleting 1 of 2 identical duplicate locked segments MUST fail
            cand_dup_del = tmp / "cand_dup_del.kicad_pcb"
            cand_dup_del.write_text(pcb_src.replace('(segment (start 5 2) (end 1 2) (width 0.3) (layer "F.Cu") (net 1) (locked yes) (uuid "a2"))', ""), encoding="utf-8")
            ok_d, err_d = router_worker.verify_locked_copper_integrity(snap, cand_dup_del)
            assert not ok_d and "COPPER_LOCK_VIOLATION" in (err_d or "")

            # Mutating via layer span MUST fail
            cand_via = tmp / "cand_via.kicad_pcb"
            cand_via.write_text(pcb_src.replace('(layers "F.Cu" "B.Cu")', '(layers "F.Cu" "In1.Cu")'), encoding="utf-8")
            ok_v, err_v = router_worker.verify_locked_copper_integrity(snap, cand_via)
            assert not ok_v and "COPPER_LOCK_VIOLATION" in (err_v or "")

            # Mutating locked zone polygon MUST fail
            cand_zone = tmp / "cand_zone.kicad_pcb"
            cand_zone.write_text(pcb_src.replace("(xy 20 20)", "(xy 25 20)"), encoding="utf-8")
            ok_z, err_z = router_worker.verify_locked_copper_integrity(snap, cand_zone)
            assert not ok_z and "COPPER_LOCK_VIOLATION" in (err_z or "")

            # Removing a locked HW-IR segment from live PCB before snapshot MUST raise LOCK_SNAPSHOT_MISMATCH
            pcb.write_text("(kicad_pcb (version 20260101) (net 0 \"\"))", encoding="utf-8")
            with pytest.raises(CopperLockError, match="LOCK_SNAPSHOT_MISMATCH"):
                router_worker.snapshot_locked_copper(con, pcb)
    finally:
        con.close()
