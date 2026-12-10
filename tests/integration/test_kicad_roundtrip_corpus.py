#!/usr/bin/env python3
"""
Phase 2.3.2 integration test: Lossless KiCad 10 PCB & Schematic round-trip corpus test.
Tests fixtures + designs/board-1..3 + synthetic complex zone/teardrop/lock/netclass board
through kicad -> HW-IR -> new .kicad_pcb / .kicad_sch export.
"""

from __future__ import annotations

import pathlib
import sqlite3
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "vd-daemon" / "src"))

from kicad_bridge import (  # noqa: E402
    _atom_or_str_val,
    _find_child,
    _find_children,
    _find_property,
    parse_sexpr,
    sync_hwir_to_kicad_pcb,
    sync_hwir_to_kicad_sch,
    sync_kicad_pcb_to_hwir,
    sync_kicad_sch_to_hwir,
)


def _init_hwir_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for ddl in sorted((ROOT / "packages" / "hw-ir" / "schema").glob("*.sql")):
        con.executescript(ddl.read_text(encoding="utf-8"))
    con.execute(
        "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_min_c, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) VALUES ('p1','roundtrip','pcb','NDA_AIRGAPPED','L3_GATE_COPILOT','G1_SPEC_LOCK','jlcpcb_4l_7628',20.0,0,50,'{}',1,'2026-12-01T00:00:00Z','2026-12-01T00:00:00Z')"
    )
    con.execute(
        "INSERT INTO boards VALUES ('b1','p1','main','rigid_pcb','[[0,0],[80000000,0],[80000000,60000000],[0,60000000]]',1600000,4,'human',0,NULL,1,0)"
    )
    con.commit()
    return con


CORPUS_PCBS = [
    p
    for p in (
        ROOT / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_pcb",
        ROOT / "designs" / "board-1-buck-pd" / "board.kicad_pcb",
        ROOT / "designs" / "board-2-esp32s3-node" / "board.kicad_pcb",
        ROOT / "designs" / "board-3-stm32g4-motor" / "board.kicad_pcb",
    )
    if p.is_file()
]
assert CORPUS_PCBS, "At least fixtures/golden-buck-mcu/golden-buck-mcu.kicad_pcb must exist"


def test_corpus_pcb_roundtrip_preserves_entities_and_cst() -> None:
    for src_pcb in CORPUS_PCBS:
        assert src_pcb.is_file(), f"Missing corpus PCB: {src_pcb}"
        orig_tree = parse_sexpr(src_pcb.read_text(encoding="utf-8"))[0]
        orig_fps = len(_find_children(orig_tree, "footprint"))
        orig_segs = len(_find_children(orig_tree, "segment"))
        orig_vias = len(_find_children(orig_tree, "via"))
        orig_nets = len(_find_children(orig_tree, "net"))

        con = _init_hwir_db()
        try:
            imp = sync_kicad_pcb_to_hwir(con, src_pcb, actor_kind="import")
            assert imp["imported_components"] >= orig_fps
            with tempfile.TemporaryDirectory(prefix="vd_rt_pcb_") as td:
                out_pcb = pathlib.Path(td) / src_pcb.name
                sync_hwir_to_kicad_pcb(con, out_pcb)
                rt_tree = parse_sexpr(out_pcb.read_text(encoding="utf-8"))[0]
                assert len(_find_children(rt_tree, "footprint")) >= orig_fps
                assert len(_find_children(rt_tree, "segment")) >= orig_segs
                assert len(_find_children(rt_tree, "via")) >= orig_vias
                assert len(_find_children(rt_tree, "net")) >= orig_nets
        finally:
            con.close()


def test_complex_zone_teardrop_netclass_lock_passthrough_roundtrip() -> None:
    complex_pcb = """(kicad_pcb (version 20260101) (generator "kicad")
      (general (thickness 1.6) (teardrops yes))
      (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
      (setup (pad_to_mask_clearance 0.05) (net_class "PWR_HIGH" "High voltage class"))
      (net 0 "")
      (net 1 "VIN_24V")
      (net 2 "GND")
      (footprint "Package_SO:SOIC-8" (layer "F.Cu") (uuid "11111111-1111-7111-8111-111111111111")
        (at 25.125 18.75 45)
        (locked yes)
        (property "Reference" "U1")
        (property "Value" "TPS54302")
        (property "LCSC_Custom" "C2873545")
        (teardrops (best_effort yes))
      )
      (gr_poly (pts (xy 1 1) (xy 50 1) (xy 50 40) (xy 1 40)) (layer "Cmts.User") (uuid "22222222-2222-7222-8222-222222222222"))
      (segment (start 10.000005 20.123456) (end 30.5 20.123456) (width 0.45) (layer "F.Cu") (net 1) (locked yes) (uuid "33333333-3333-7333-8333-333333333333"))
      (via (at 30.5 20.123456) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net 2) (locked yes) (uuid "44444444-4444-7444-8444-444444444444"))
      (zone (net 2) (net_name "GND") (layer "B.Cu") (uuid "55555555-5555-7555-8555-555555555555")
        (priority 3)
        (clearance 0.35)
        (locked yes)
        (polygon (pts (xy 0 0) (xy 60 0) (xy 60 40) (xy 0 40)))
      )
    )
    """
    con = _init_hwir_db()
    try:
        with tempfile.TemporaryDirectory(prefix="vd_complex_rt_") as td:
            tmp = pathlib.Path(td)
            src = tmp / "in.kicad_pcb"
            dst = tmp / "out.kicad_pcb"
            src.write_text(complex_pcb, encoding="utf-8")

            imp = sync_kicad_pcb_to_hwir(con, src, actor_kind="import")
            assert imp["imported_components"] == 1
            assert imp["imported_traces"] == 1
            assert imp["imported_vias"] == 1
            assert imp["imported_zones"] == 1

            # Verify locked flags and zone imported cleanly into HW-IR tables
            assert con.execute("SELECT locked FROM components WHERE refdes='U1'").fetchone()[0] == 1
            assert con.execute("SELECT locked FROM traces LIMIT 1").fetchone()[0] == 1
            assert con.execute("SELECT locked FROM vias LIMIT 1").fetchone()[0] == 1
            z_row = con.execute("SELECT layer_name, zone_kind, priority, clearance_nm, locked FROM copper_zones LIMIT 1").fetchone()
            assert z_row == ("B.Cu", "pour", 3, 350000, 1), z_row

            # Export to a brand-new .kicad_pcb path and verify full CST passthrough
            sync_hwir_to_kicad_pcb(con, dst)
            out_txt = dst.read_text(encoding="utf-8")
            rt = parse_sexpr(out_txt)[0]

            assert _find_child(rt, "setup") is not None
            assert len(_find_children(rt, "gr_poly")) == 1
            assert len(_find_children(rt, "zone")) == 1
            fps = _find_children(rt, "footprint")
            assert len(fps) == 1
            lcsc_prop = _find_property(fps[0], "LCSC_Custom")
            assert lcsc_prop is not None and _atom_or_str_val(lcsc_prop[2]) == "C2873545"
            assert _find_child(fps[0], "teardrops") is not None
            assert _find_child(fps[0], "locked") is not None
            segs = _find_children(rt, "segment")
            assert len(segs) == 1
            assert _find_child(segs[0], "locked") is not None
            assert _atom_or_str_val(_find_child(segs[0], "start")[1]) == "10.000005"
    finally:
        con.close()


def test_schematic_roundtrip_preserves_sheets_and_symbols() -> None:
    src_sch = ROOT / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_sch"
    con = _init_hwir_db()
    try:
        res = sync_kicad_sch_to_hwir(con, src_sch, actor_kind="import")
        assert res["symbols_mapped"] > 0
        with tempfile.TemporaryDirectory(prefix="vd_sch_rt_") as td:
            out_sch = pathlib.Path(td) / "exported.kicad_sch"
            sync_hwir_to_kicad_sch(con, out_sch)
            rt = parse_sexpr(out_sch.read_text(encoding="utf-8"))[0]
            assert len(_find_children(rt, "symbol")) >= res["symbols_mapped"]
    finally:
        con.close()
