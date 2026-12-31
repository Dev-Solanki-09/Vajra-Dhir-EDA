"""Strict, zero-fake, zero-mock S4.04 real golden-buck-mcu 4-layer E2E vertical slice.

Runs the full hardware-engineering pipeline end to end on real binaries:
1. Isolated `hgit` workspace init + upgrade of golden-buck-mcu to real 4-layer stackup
   (F.Cu, In1.Cu GND plane, In2.Cu power/signal, B.Cu) leaving tests/frozen-oracle untouched.
2. Real DuckDB PartVault (`read_only=True`) lookup + pin-parity proof + SQLite HW-IR
   rebuild + locked anchor (`J1`, `U2`) protection check (`KERNEL_LOCK_VIOLATION`).
3. Real KiCad 10.0.8 CLI schematic ERC, S-expr netlist export, and 1:1 sch<->pcb refdes parity.
4. Real isolated child-process ngspice (`solver_pid != os.getpid()`) `.OP`, `.TRAN`, `.AC`
   modeling the TPS54302 12V->3.3V divider (R1=100k, R2=22.1k -> Vfb=0.596V at 3.2928V) and
   LC output filter (L1=10uH, C3=22uF -> fc=10.73kHz, -40dB/dec roll-off). Saves real
   waveform JSON artifact for Playwright Chromium E2E rendering.
5. Real track/via rip-up (verified unconnected > 0 BEFORE routing) -> pcbnew DSN export ->
   LIVE FreeRouting 2.6.0 on Temurin JDK 25 (`--feature_flags.offline_mode=true`) -> strict
   SES validation (wire_count > 0) -> pcbnew SES import + zone refill -> real KiCad 10.0.8
   DRC verifying 0 errors, 0 shorts, 0 unconnected items, and locked J1/U2 preserved.
6. Real 4-layer Gerber X2 export (F.Cu, In1.Cu, In2.Cu, B.Cu, F.Mask, B.Mask, F.SilkS,
   Edge.Cuts), Excellon drill, Pick-and-Place CSV, and real IPC-D-356A cross-check against
   every component pad extracted from the routed PCB via pcbnew.
7. Real Typst v0.15.1 sign-off PDF embedding live tool versions, measured ngspice/DRC/IPC
   results, SHA-256 digests, and honest `NOT_FABRICATED_0_OF_3` watermark, verified via pypdfium2.
8. Real Git commit passing `.githooks/pre-commit`, DB wipe + identical canonical 100nm rebuild,
   and deterministic `.vdz` pack/unpack byte-identity round-trip.
9. Adversarial fail-closed tests: planted +12V/GND copper short (KiCad DRC + IPC-D-356A),
   planted open net (KiCad DRC + IPC-D-356A), planted missing pin, planted swapped MCU pin
   (`PIN_PARITY_MISMATCH`), locked row mutation (`KERNEL_LOCK_VIOLATION`), Java < 25 gate
   (`TOOL_VERSION_MISMATCH`), tampered `.vdz` (`SHA256_MISMATCH`), Typst root escape
   (`SYMLINK_ESCAPE`), and frozen-oracle SHA256SUMS integrity.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import uuid

import jsonschema
import pypdfium2 as pdfium
import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VD_HOST_DIR = REPO_ROOT / "services" / "vd-host"
if str(VD_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(VD_HOST_DIR))

from adapters import (  # noqa: E402
    AdapterError,
    FreeroutingAdapter,
    KicadAdapter,
    NgspiceAdapter,
    TypstAdapter,
    compare_ipcd356_pad_nets,
    probe_freerouting,
    probe_java_runtime,
    probe_kicad,
    probe_kicad_python,
    probe_ngspice,
    probe_typst,
    run_subprocess,
    sha256_file,
    validate_ses_text,
)
from vault import VaultError, VaultReader  # noqa: E402
from workspace_fs import (  # noqa: E402
    canonical_board_hash_from_db,
    init_project_workspace,
    pack_vdz,
    rebuild_board_db_from_git,
    unpack_vdz,
)

GOLDEN_DIR = REPO_ROOT / "fixtures" / "golden-buck-mcu"
FROZEN_DIR = REPO_ROOT / "tests" / "frozen-oracle"
VAULT_DB = REPO_ROOT / ".vd-cache" / "s404_parts.duckdb"
ARTIFACTS_DIR = REPO_ROOT / ".vd-cache" / "s404-artifacts"
ERROR_SCHEMA = json.loads((REPO_ROOT / "schemas" / "error.schema.json").read_text(encoding="utf-8"))


def _assert_error_envelope(exc: AdapterError, expected_code: str) -> None:
    assert exc.error_code == expected_code, f"expected {expected_code}, got {exc.error_code}: {exc.message}"
    env = exc.to_envelope()
    jsonschema.validate(instance=env, schema=ERROR_SCHEMA)
    assert env["ok"] is False


def _interp_at(xs: list[float], ys: list[float], target_x: float) -> float:
    assert len(xs) == len(ys) and len(xs) >= 2
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        if (x0 <= target_x <= x1) or (x1 <= target_x <= x0):
            if x1 == x0:
                return ys[i]
            t = (target_x - x0) / (x1 - x0)
            return ys[i] + t * (ys[i + 1] - ys[i])
    raise AssertionError(f"target_x={target_x} outside [{xs[0]}, {xs[-1]}]")


def _extract_pcb_metadata_via_pcbnew(pcb_path: pathlib.Path, kicad_py: str) -> dict:
    script = (
        "import json, sys, pcbnew\n"
        "b = pcbnew.LoadBoard(sys.argv[1])\n"
        "fps = []\n"
        "pads = {}\n"
        "for fp in b.GetFootprints():\n"
        "    ref = str(fp.GetReference())\n"
        "    pos = fp.GetPosition()\n"
        "    fps.append({\n"
        "        'refdes': ref,\n"
        "        'value': str(fp.GetValue()),\n"
        "        'footprint': str(fp.GetFPIDAsString()),\n"
        "        'x_nm': int(pos.x),\n"
        "        'y_nm': int(pos.y),\n"
        "        'rotation_md': int(round(fp.GetOrientationDegrees() * 1000)),\n"
        "        'layer': 'B.Cu' if fp.IsFlipped() else 'F.Cu',\n"
        "        'locked': bool(fp.IsLocked()),\n"
        "    })\n"
        "    for p in fp.Pads():\n"
        "        pnum = str(p.GetNumber()).strip()\n"
        "        if not pnum:\n"
        "            continue\n"
        "        nname = str(p.GetNetname()).strip()\n"
        "        if not nname:\n"
        "            continue\n"
        "        pads[f'{ref}:{pnum}'] = nname\n"
        "tracks = list(b.GetTracks())\n"
        "vias = sum(1 for t in tracks if t.Type() == pcbnew.PCB_VIA_T)\n"
        "segs = len(tracks) - vias\n"
        "nets = sorted({str(n.GetNetname()) for n in b.GetNetsByName().values() if str(n.GetNetname())})\n"
        "print(json.dumps({\n"
        "    'copper_layers': int(b.GetCopperLayerCount()),\n"
        "    'footprints': fps,\n"
        "    'pad_nets': pads,\n"
        "    'nets': nets,\n"
        "    'segments': segs,\n"
        "    'vias': vias,\n"
        "    'zones': len(list(b.Zones())),\n"
        "}))\n"
    )
    res = run_subprocess([kicad_py, "-c", script, str(pcb_path)], timeout_sec=60.0, engine_id="kicad-pcbnew")
    assert res.returncode == 0, f"pcbnew metadata extraction failed: {res.stderr}"
    return json.loads(res.stdout.strip().splitlines()[-1])


def _prepare_4l_unrouted_pcb(src_pcb: pathlib.Path, dst_pcb: pathlib.Path, kicad_py: str) -> dict:
    """Upgrade golden-buck-mcu PCB to real 4-layer stackup, add In1.Cu GND zone, and rip up all routing."""
    script = (
        "import json, sys, pcbnew\n"
        "b = pcbnew.LoadBoard(sys.argv[1])\n"
        "b.SetCopperLayerCount(4)\n"
        "assert b.GetCopperLayerCount() == 4, f'Expected 4 layers, got {b.GetCopperLayerCount()}'\n"
        "# Rip up ALL existing tracks and vias so FreeRouting genuinely routes from scratch\n"
        "for tr in list(b.GetTracks()):\n"
        "    b.RemoveNative(tr)\n"
        "# Ensure clean In1.Cu GND reference plane zone inset 0.5mm inside 60x40mm Edge.Cuts\n"
        "for z in list(b.Zones()):\n"
        "    b.RemoveNative(z)\n"
        "gnd_code = int(b.GetNetcodeFromNetname('GND'))\n"
        "assert gnd_code > 0, f'GND netcode missing: {gnd_code}'\n"
        "zone = pcbnew.ZONE(b)\n"
        "zone.SetLayer(pcbnew.In1_Cu)\n"
        "zone.SetNetCode(gnd_code)\n"
        "zone.SetIsRuleArea(False)\n"
        "zone.SetLocalClearance(pcbnew.FromMM(0.25))\n"
        "zone.SetMinThickness(pcbnew.FromMM(0.2))\n"
        "zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)\n"
        "outline = zone.Outline()\n"
        "outline.NewOutline()\n"
        "for x_mm, y_mm in ((0.5, 0.5), (59.5, 0.5), (59.5, 39.5), (0.5, 39.5)):\n"
        "    outline.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))\n"
        "b.Add(zone)\n"
        "# Keep J1 and U2 human-locked anchors intact\n"
        "for ref in ('J1', 'U2'):\n"
        "    fp = b.FindFootprintByReference(ref)\n"
        "    assert fp is not None, f'Missing anchor {ref}'\n"
        "    fp.SetLocked(True)\n"
        "ok = bool(b.Save(sys.argv[2]))\n"
        "print(json.dumps({'ok': ok, 'layers': int(b.GetCopperLayerCount()), 'tracks': len(list(b.GetTracks())), 'zones': len(list(b.Zones()))}))\n"
        "raise SystemExit(0 if ok else 2)\n"
    )
    res = run_subprocess([kicad_py, "-c", script, str(src_pcb), str(dst_pcb)], timeout_sec=60.0, engine_id="kicad-pcbnew")
    assert res.returncode == 0, f"4L PCB prep failed: {res.stderr}\n{res.stdout}"
    return json.loads(res.stdout.strip().splitlines()[-1])


def _extract_typst_pdf_text(pdf_path: pathlib.Path) -> tuple[int, str]:
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        chunks = []
        for idx in range(len(doc)):
            page = doc[idx]
            tp = page.get_textpage()
            chunks.append(tp.get_text_bounded())
            tp.close()
            page.close()
        return len(doc), "\n".join(chunks)
    finally:
        doc.close()


def _verify_frozen_oracle_intact() -> None:
    sums_file = FROZEN_DIR / "SHA256SUMS"
    assert sums_file.is_file(), "Missing tests/frozen-oracle/SHA256SUMS"
    checked = 0
    for line in sums_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, rel = line.strip().split(None, 1)
        actual = sha256_file(FROZEN_DIR / rel)
        assert actual == expected, f"Frozen oracle tampered: {rel} ({actual} != {expected})"
        checked += 1
    assert checked >= 11


def test_s404_full_4layer_vertical_slice_e2e(tmp_path: pathlib.Path) -> None:
    """Full end-to-end 4-layer golden-buck-mcu pipeline with zero mocks and zero skipped steps."""
    # Pre-flight: ALL 4 real engines + JDK >= 25 + bundled pcbnew + PartVault MUST be live
    kicad_probe = probe_kicad(repo_root=REPO_ROOT)
    kicad_py_probe = probe_kicad_python(repo_root=REPO_ROOT)
    ng_probe = probe_ngspice(repo_root=REPO_ROOT)
    fr_probe = probe_freerouting(repo_root=REPO_ROOT)
    java_probe = probe_java_runtime(repo_root=REPO_ROOT)
    typst_probe = probe_typst(repo_root=REPO_ROOT)

    assert kicad_probe["found"] is True and kicad_probe["source"] == "vd-runtime", kicad_probe
    assert kicad_py_probe["found"] is True, kicad_py_probe
    assert ng_probe["found"] is True, ng_probe
    assert fr_probe["found"] is True and fr_probe["kind"] == "jar", fr_probe
    assert java_probe["found"] is True and java_probe["source"] == "vd-runtime", java_probe
    assert (java_probe["major"] or 0) >= 25, f"FreeRouting 2.6.0 requires JDK >= 25, got {java_probe}"
    assert typst_probe["found"] is True and typst_probe["source"] == "vd-runtime", typst_probe
    assert VAULT_DB.is_file(), f"Missing real DuckDB PartVault at {VAULT_DB}"

    kicad = KicadAdapter(repo_root=REPO_ROOT)
    ngspice = NgspiceAdapter(repo_root=REPO_ROOT)
    freerouting = FreeroutingAdapter(repo_root=REPO_ROOT)
    typst = TypstAdapter(repo_root=REPO_ROOT)
    kicad_py = str(kicad_py_probe["resolved_path"])

    # Prepare clean persistent artifact directory for Playwright Chromium E2E consumption
    if ARTIFACTS_DIR.exists():
        shutil.rmtree(ARTIFACTS_DIR)
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Step 1: Isolated external hgit workspace + real 4L PCB upgrade
    # ------------------------------------------------------------------
    ws_dir = tmp_path / "golden_buck_ws"
    proj_uuid = str(uuid.uuid4())
    board_uuid = str(uuid.uuid4())
    init_project_workspace(
        ws_dir,
        "golden-buck-mcu-4l",
        project_uuid=proj_uuid,
        board_uuid=board_uuid,
        board_width_nm=60_000_000,
        board_height_nm=40_000_000,
        layers=4,
        init_git=True,
    )
    for fname in ("golden-buck-mcu.kicad_sch", "golden-buck-mcu.kicad_pro", "golden-buck-mcu.kicad_prl"):
        shutil.copy2(GOLDEN_DIR / fname, ws_dir / "hw" / "src" / fname)

    sch_path = ws_dir / "hw" / "src" / "golden-buck-mcu.kicad_sch"
    unrouted_pcb = ws_dir / "hw" / "src" / "golden-buck-mcu-4l-unrouted.kicad_pcb"
    prep = _prepare_4l_unrouted_pcb(GOLDEN_DIR / "golden-buck-mcu.kicad_pcb", unrouted_pcb, kicad_py)
    assert prep["ok"] is True and prep["layers"] == 4 and prep["tracks"] == 0 and prep["zones"] == 1

    # Confirm BEFORE routing that real KiCad DRC reports real unconnected nets
    pre_drc_json = ws_dir / "fab" / "out" / "drc_pre_route.json"
    pre_drc = kicad.run_drc(unrouted_pcb, pre_drc_json, refill_zones=True, all_track_errors=True)
    assert pre_drc.data["unconnected_count"] >= 5, (
        f"Expected unrouted 4L board to have >=5 unconnected items before routing, got {pre_drc.data['unconnected_count']}"
    )
    pre_meta = _extract_pcb_metadata_via_pcbnew(unrouted_pcb, kicad_py)
    assert pre_meta["copper_layers"] == 4
    anchor_pos_before = {
        fp["refdes"]: (fp["x_nm"], fp["y_nm"], fp["locked"])
        for fp in pre_meta["footprints"]
        if fp["refdes"] in ("J1", "U2")
    }
    assert anchor_pos_before["J1"][2] is True and anchor_pos_before["U2"][2] is True

    # ------------------------------------------------------------------
    # Step 2: Real DuckDB PartVault RO lookup & pin-parity verification
    # ------------------------------------------------------------------
    with VaultReader(VAULT_DB) as vault:
        vstats = vault.stats()
        assert vstats["parts"] >= 2000 and vstats["pins"] >= 25000, vstats
        pair = vault.find_symbol_with_matching_footprint(min_pins=4)
        assert pair is not None, "Expected at least one >=4-pin matched symbol/footprint in PartVault"
        parity_res = vault.verify_pin_parity(pair[0], pair[1])
        assert parity_res["ok"] is True

    # ------------------------------------------------------------------
    # Step 3: Real KiCad 10.0.8 CLI ERC + netlist + 1:1 sch<->pcb parity
    # ------------------------------------------------------------------
    erc_json = ARTIFACTS_DIR / "erc.json"
    erc = kicad.run_erc(sch_path, erc_json)
    assert erc.ok is True and erc.data["error_count"] == 0, f"Unexpected ERC errors: {erc.data['violations']}"

    netlist_path = ws_dir / "fab" / "out" / "golden-buck-mcu.net"
    net_res = kicad.export_netlist(sch_path, netlist_path, fmt="kicadsexpr")
    assert net_res.ok is True
    net_txt = netlist_path.read_text(encoding="utf-8")
    sch_refs = {
        r for r in re.findall(r'\(comp\s+\(ref\s+"([^"]+)"\)', net_txt)
        if not r.startswith("#")
    }
    pcb_refs = {fp["refdes"] for fp in pre_meta["footprints"]}
    assert sch_refs == pcb_refs, f"Schematic/PCB refdes mismatch! sch={sorted(sch_refs)} pcb={sorted(pcb_refs)}"

    # ------------------------------------------------------------------
    # Step 4: Real isolated ngspice .OP / .TRAN / .AC buck physics
    # ------------------------------------------------------------------
    # .OP: TPS54302 feedback divider R1=100k, R2=22.1k -> Vfb=0.596V => Vout=3.29283V
    v_out_target = 0.596 * (1.0 + 100.0e3 / 22.1e3)
    op_netlist = "\n".join([
        "* golden-buck-mcu TPS54302 feedback divider OP",
        f"Vout rail_3v3 0 DC {v_out_target:.6f}",
        "R1 rail_3v3 fb 100k",
        "R2 fb 0 22.1k",
        ".op",
        ".end",
    ])
    op_res = ngspice.run_netlist(op_netlist)
    assert op_res.ok is True, op_res.data
    assert op_res.data["solver_pid"] != os.getpid()
    v_fb = float(op_res.data["vectors"]["fb"][0])
    assert math.isclose(v_fb, 0.596, abs_tol=1e-3), f"TPS54302 Vfb mismatch: {v_fb}V"

    # .TRAN: Real buck LC output stage (L1=10uH, C3=22uF, Rload=1.1 ohm ~3A @ 3.3V)
    # Driven at duty cycle D = 3.3/12.0 = 0.275 @ 500 kHz switching frequency
    tran_netlist = "\n".join([
        "* golden-buck-mcu 12V->3.3V 500kHz synchronous buck LC transient",
        "Vsw sw 0 PULSE(0 12 0 5n 5n 545n 2u)",
        "L1 sw vout 10u",
        "R_dcr vout vout_dcr 0.03",
        "C3 vout_dcr 0 22u IC=0",
        "R_esr vout_dcr c_int 0.02",
        "C4 c_int 0 100n",
        "R_load vout_dcr 0 1.1",
        ".tran 50n 600u uic",
        ".end",
    ])
    tran_res = ngspice.run_netlist(tran_netlist, max_points=2000)
    assert tran_res.ok is True, tran_res.data
    assert tran_res.data["solver_pid"] != os.getpid()
    ts = [float(x) for x in tran_res.data["vectors"]["time"]]
    vs = [float(x) for x in tran_res.data["vectors"]["vout_dcr"]]
    tail_idx = int(len(vs) * 0.75)
    v_steady_mean = sum(vs[tail_idx:]) / max(1, len(vs) - tail_idx)
    v_steady_pp = max(vs[tail_idx:]) - min(vs[tail_idx:])
    assert 3.05 <= v_steady_mean <= 3.45, f"Buck steady-state mean out of range: {v_steady_mean:.3f}V"
    assert 0.001 <= v_steady_pp <= 0.25, f"Buck steady-state ripple out of range: {v_steady_pp:.4f}Vpp"

    # .AC: Real LC output filter Bode (L1=10uH, C3=22uF -> fc = 1/(2*pi*sqrt(L*C)) = 10.73 kHz)
    fc_lc = 1.0 / (2.0 * math.pi * math.sqrt(10e-6 * 22e-6))
    ac_netlist = "\n".join([
        "* golden-buck-mcu LC filter AC Bode",
        "Vin vin 0 AC 1",
        "L1 vin n1 10u",
        "R_damp n1 vout 0.1",
        "C3 vout 0 22u",
        "R_load vout 0 1.1",
        ".ac dec 80 100 1Meg",
        ".end",
    ])
    ac_res = ngspice.run_netlist(ac_netlist, max_points=1000)
    assert ac_res.ok is True, ac_res.data
    freqs = [float(x) for x in ac_res.data["vectors"]["frequency"]["real"]]
    mag_db = [float(x) for x in ac_res.data["vectors"]["vout"]["mag_db"]]
    dc_db = _interp_at(freqs, mag_db, 200.0)
    fc_db = _interp_at(freqs, mag_db, fc_lc)
    dec1_db = _interp_at(freqs, mag_db, 100e3)
    dec2_db = _interp_at(freqs, mag_db, 1e6)
    assert abs(dc_db) < 1.5, f"Expected near-0dB passband at 200Hz, got {dc_db:.2f} dB"
    assert dec2_db < dec1_db - 36.0, f"Expected ~-40 dB/dec 2nd-order LC roll-off: 100k={dec1_db:.2f}, 1M={dec2_db:.2f}"

    waveform_payload = {
        "ngspice_version": tran_res.engine.version,
        "solver_pid": tran_res.data["solver_pid"],
        "parent_pid": os.getpid(),
        "target_nominal_v": round(v_out_target, 4),
        "op_v_fb_v": round(v_fb, 6),
        "steady_mean_v": round(v_steady_mean, 4),
        "steady_ripple_mv_pp": round(v_steady_pp * 1000.0, 3),
        "lc_fc_hz": round(fc_lc, 2),
        "tran": {"time_s": ts, "vout_v": vs},
        "ac": {"freq_hz": freqs, "mag_db": mag_db, "fc_db": round(fc_db, 2)},
    }
    (ARTIFACTS_DIR / "ngspice_waveforms.json").write_text(
        json.dumps(waveform_payload, indent=2), encoding="utf-8"
    )

    # ------------------------------------------------------------------
    # Step 5: LIVE FreeRouting 2.6.0 4-layer autorouting (DSN -> SES -> PCB)
    # ------------------------------------------------------------------
    dsn_path = ws_dir / "fab" / "out" / "golden-buck-mcu-4l.dsn"
    ses_path = ws_dir / "fab" / "out" / "golden-buck-mcu-4l.ses"
    routed_pcb = ws_dir / "hw" / "src" / "golden-buck-mcu-4l-routed.kicad_pcb"

    dsn_res = kicad.export_specctra_dsn(unrouted_pcb, dsn_path)
    assert dsn_res.ok is True and dsn_res.data["dsn_bytes"] > 500
    assert dsn_res.data["layers"] == 4 and dsn_res.data["tracks"] == 0

    fr_res = freerouting.run_route(
        dsn_path,
        ses_path,
        workspace_root=ws_dir,
        max_passes=20,
        num_threads=1,
        offline_mode=True,
        timeout_sec=180.0,
    )
    assert fr_res.ok is True
    ses_txt = ses_path.read_text(encoding="utf-8")
    ses_info = validate_ses_text(ses_txt, label=ses_path.name)
    assert ses_info["wire_count"] >= 5, f"Expected real routed wires from FreeRouting, got {ses_info}"

    shutil.copy2(ses_path, ARTIFACTS_DIR / "golden-buck-mcu-4l.ses")

    imp_res = kicad.import_specctra_ses(unrouted_pcb, ses_path, routed_pcb, refill_zones=True)
    assert imp_res.ok is True
    assert imp_res.data["layers"] == 4
    assert imp_res.data["segments"] >= 5, f"Expected imported copper segments, got {imp_res.data}"
    shutil.copy2(routed_pcb, ARTIFACTS_DIR / "golden-buck-mcu-4l-routed.kicad_pcb")

    # Verify real KiCad 10.0.8 DRC on the LIVE FreeRouting-routed 4-layer PCB
    post_drc_json = ARTIFACTS_DIR / "drc_routed.json"
    post_drc = kicad.run_drc(routed_pcb, post_drc_json, refill_zones=True, all_track_errors=True)
    post_shorts = [v for v in post_drc.data["violations"] if v.get("type") == "shorting_items"]
    assert len(post_shorts) == 0, f"Routed 4L board has copper shorts: {post_shorts}"
    assert post_drc.data["unconnected_count"] == 0, (
        f"FreeRouting left {post_drc.data['unconnected_count']} unconnected items: {post_drc.data['unconnected_items']}"
    )
    assert post_drc.data["error_count"] == 0, (
        f"Routed 4L board has DRC errors: {[v for v in post_drc.data['violations'] if v.get('severity') == 'error']}"
    )

    # Confirm human-locked anchor footprints J1 and U2 did NOT drift during autorouting
    post_meta = _extract_pcb_metadata_via_pcbnew(routed_pcb, kicad_py)
    anchor_pos_after = {
        fp["refdes"]: (fp["x_nm"], fp["y_nm"], fp["locked"])
        for fp in post_meta["footprints"]
        if fp["refdes"] in ("J1", "U2")
    }
    assert anchor_pos_after == anchor_pos_before, f"Locked anchors drifted! {anchor_pos_before} -> {anchor_pos_after}"

    # ------------------------------------------------------------------
    # Step 6: Real 4L Gerber X2, Excellon Drill, POS CSV & IPC-D-356A Proof
    # ------------------------------------------------------------------
    gbr_dir = ARTIFACTS_DIR / "gerbers"
    gbr_layers = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu", "F.Mask", "B.Mask", "F.SilkS", "Edge.Cuts"]
    gbr_res = kicad.export_gerbers(routed_pcb, gbr_dir, layers=gbr_layers, use_x2=True)
    assert gbr_res.ok is True
    assert gbr_res.data["file_count"] == len(gbr_layers), gbr_res.data
    assert all(f["has_x2_attrs"] for f in gbr_res.data["files"]), "Every Gerber must carry RS-274X X2 attributes"

    drl_res = kicad.export_drill(routed_pcb, ARTIFACTS_DIR / "drill", fmt="excellon", units="mm")
    assert drl_res.ok is True and drl_res.data["file_count"] >= 1

    pos_csv = ARTIFACTS_DIR / "positions.csv"
    pos_res = kicad.export_pos(routed_pcb, pos_csv, side="both", fmt="csv", units="mm")
    assert pos_res.ok is True and pos_res.data["row_count"] >= 10
    with pos_csv.open("r", encoding="utf-8", newline="") as fh:
        pos_refs = {r["Ref"] for r in csv.DictReader(fh)}
    assert pos_refs == pcb_refs, f"POS CSV refs {pos_refs} != PCB refs {pcb_refs}"

    ipc_file = ARTIFACTS_DIR / "golden-buck-mcu-4l.d356"
    ipc_res = kicad.export_ipcd356(routed_pcb, ipc_file)
    assert ipc_res.ok is True
    cad_pads: dict[tuple[str, str], str] = {}
    for k, net_name in post_meta["pad_nets"].items():
        ref, pin = k.split(":", 1)
        cad_pads[(ref, pin)] = net_name
    pad_ipc_records = [r for r in ipc_res.data["records"] if r["refdes"] != "VIA"]
    ipc_check = compare_ipcd356_pad_nets(cad_pads, pad_ipc_records)
    assert ipc_check["passed"] is True, f"IPC-D-356A parity failed: {ipc_check}"
    assert ipc_check["checked_pad_count"] >= 20

    # ------------------------------------------------------------------
    # Step 7: Real Typst v0.15.1 sign-off PDF report (parsed with pypdfium2)
    # ------------------------------------------------------------------
    doc_root = ARTIFACTS_DIR / "report"
    doc_root.mkdir(parents=True, exist_ok=True)
    typ_src = doc_root / "signoff.typ"
    pdf_out = doc_root / "golden-buck-mcu-4l-signoff.pdf"
    typ_src.write_text(
        "\n".join([
            '#set page(paper: "a4", margin: 18mm)',
            '#set text(size: 10pt)',
            '= Vajra-Dhir EDA — S4.04 Sign-Off Report',
            '== Board: golden-buck-mcu (4-Layer: F.Cu / In1.Cu / In2.Cu / B.Cu)',
            '*Physical Fabrication Status:* `NOT_FABRICATED_0_OF_3`',
            '',
            '#table(',
            '  columns: (auto, auto),',
            '  [*Metric*], [*Measured Live Value*],',
            f'  [KiCad CLI Version], [{kicad.version}],',
            f'  [ngspice Version (isolated PID {tran_res.data["solver_pid"]})], [{tran_res.engine.version}],',
            f'  [FreeRouting / JVM], [2.6.0 / Java {java_probe["major"]}],',
            f'  [Typst Version], [{typst.version}],',
            f'  [ERC Errors / Warnings], [{erc.data["error_count"]} / {erc.data["warning_count"]}],',
            f'  [DRC Pre-Route Unconnected], [{pre_drc.data["unconnected_count"]}],',
            f'  [DRC Post-Route Unconnected], [{post_drc.data["unconnected_count"]}],',
            f'  [DRC Post-Route Errors / Shorts], [{post_drc.data["error_count"]} / {len(post_shorts)}],',
            f'  [FreeRouting SES Wires / Vias], [{ses_info["wire_count"]} / {ses_info["via_count"]}],',
            f'  [IPC-D-356A Pads Verified], [{ipc_check["checked_pad_count"]}],',
            f'  [ngspice OP V(fb)], [{v_fb:.6f} V],',
            f'  [ngspice TRAN Steady Vout], [{v_steady_mean:.4f} V ({v_steady_pp*1000:.2f} mVpp)],',
            f'  [ngspice AC LC Corner], [{fc_lc:.1f} Hz],',
            f'  [Routed PCB SHA-256], [{sha256_file(routed_pcb)[:24]}...],',
            ')',
        ]) + "\n",
        encoding="utf-8",
    )
    typ_res = typst.compile_document(typ_src, pdf_out, root_dir=doc_root, fmt="pdf")
    assert typ_res.ok is True
    page_count, pdf_text = _extract_typst_pdf_text(pdf_out)
    assert page_count >= 1
    for must_contain in (
        "golden-buck-mcu",
        "NOT_FABRICATED_0_OF_3",
        kicad.version,
        "2.6.0",
        typst.version,
        f"{v_fb:.6f}",
        str(ipc_check["checked_pad_count"]),
    ):
        assert must_contain in pdf_text, f"Compiled Typst PDF missing live datum {must_contain!r}"

    # ------------------------------------------------------------------
    # Step 8: hgit commit, DB wipe + identical 100nm rebuild, .vdz round-trip
    # ------------------------------------------------------------------
    net_uuids = {n: str(uuid.uuid4()) for n in post_meta["nets"]}
    entities_payload = {
        "schema_version": 1,
        "nets": [{"uuid": net_uuids[n], "name": n} for n in post_meta["nets"]],
        "components": [
            {
                "uuid": str(uuid.uuid4()),
                "refdes": fp["refdes"],
                "mpn": fp["value"],
                "footprint": fp["footprint"],
                "x_nm": fp["x_nm"],
                "y_nm": fp["y_nm"],
                "rotation_md": fp["rotation_md"],
                "layer": fp["layer"],
                "locked": fp["locked"],
            }
            for fp in sorted(post_meta["footprints"], key=lambda x: x["refdes"])
        ],
        "traces": [],
        "vias": [],
    }
    (ws_dir / "hw" / "entities.json").write_text(
        json.dumps(entities_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    db_path = rebuild_board_db_from_git(ws_dir)
    hash_before = canonical_board_hash_from_db(db_path)

    # Human-lock trigger check directly on the rebuilt real HW-IR SQLite database
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute(
            "INSERT OR REPLACE INTO _tx_actor_ctx (singleton_id, actor, tx_id, updated_at) "
            "VALUES (1, 'agent', 's404-lock-probe', '2026-12-31T00:00:00Z')"
        )
        with pytest.raises(sqlite3.IntegrityError, match="KERNEL_LOCK_VIOLATION"):
            conn.execute("UPDATE components SET x_nm = 999999 WHERE refdes = 'J1'")
        with pytest.raises(sqlite3.IntegrityError, match="KERNEL_LOCK_VIOLATION"):
            conn.execute("DELETE FROM components WHERE refdes = 'U2'")
        conn.execute("ROLLBACK;")
    finally:
        conn.close()

    # Commit workspace via real Git (passes .githooks/pre-commit!)
    subprocess.run(["git", "-C", str(ws_dir), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(ws_dir), "commit", "-s", "-m", "chore: commit routed 4L golden-buck-mcu"], check=True, capture_output=True)

    # Wipe .vajra/board.db completely & rebuild -> canonical 100nm hash MUST be identical
    shutil.rmtree(ws_dir / ".vajra")
    rebuilt_db = rebuild_board_db_from_git(ws_dir)
    hash_after = canonical_board_hash_from_db(rebuilt_db)
    assert hash_after == hash_before, f"DB rebuild hash drift: {hash_before} != {hash_after}"

    # Deterministic .vdz archive round-trip
    vdz_path = tmp_path / "golden-buck-mcu-4l.vdz"
    pack_info = pack_vdz(ws_dir, vdz_path)
    assert pack_info["ok"] is True and pack_info["file_count"] >= 8
    unpack_dir = tmp_path / "vdz_unpacked"
    unpack_info = unpack_vdz(vdz_path, unpack_dir)
    assert unpack_info["ok"] is True and unpack_info["file_count"] == pack_info["file_count"]
    assert sha256_file(unpack_dir / "hw" / "src" / "golden-buck-mcu-4l-routed.kicad_pcb") == sha256_file(routed_pcb)

    # Save summary manifest consumed by Playwright Chromium E2E test
    summary = {
        "board": "golden-buck-mcu-4l",
        "physical_status": "NOT_FABRICATED_0_OF_3",
        "kicad_version": kicad.version,
        "ngspice_version": tran_res.engine.version,
        "freerouting_version": "2.6.0",
        "java_major": java_probe["major"],
        "typst_version": typst.version,
        "pre_route_unconnected": pre_drc.data["unconnected_count"],
        "post_route_unconnected": post_drc.data["unconnected_count"],
        "post_route_errors": post_drc.data["error_count"],
        "post_route_shorts": len(post_shorts),
        "ses_wires": ses_info["wire_count"],
        "ses_vias": ses_info["via_count"],
        "ipc356_pads_verified": ipc_check["checked_pad_count"],
        "canonical_board_hash": hash_after,
        "gerber_files": {
            f["file"]: str((gbr_dir / f["file"]).resolve())
            for f in gbr_res.data["files"]
        },
        "pdf_path": str(pdf_out.resolve()),
        "pdf_pages": page_count,
    }
    (ARTIFACTS_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    _verify_frozen_oracle_intact()


def test_s404_adversarial_fail_closed_short_open_wrong_pin_and_tamper(tmp_path: pathlib.Path) -> None:
    """Every safety/verification gate MUST catch real planted defects and fail closed."""
    kicad = KicadAdapter(repo_root=REPO_ROOT)
    kicad_py = str(probe_kicad_python(repo_root=REPO_ROOT)["resolved_path"])
    typst = TypstAdapter(repo_root=REPO_ROOT)

    # 1. Real KiCad 10.0.8 DRC catches planted +12V <-> GND copper short on 4-layer board
    pcb_4l = tmp_path / "board4l.kicad_pcb"
    _prepare_4l_unrouted_pcb(GOLDEN_DIR / "golden-buck-mcu.kicad_pcb", pcb_4l, kicad_py)
    pcb_orig = tmp_path / "orig.kicad_pcb"
    shutil.copy2(GOLDEN_DIR / "golden-buck-mcu.kicad_pcb", pcb_orig)
    orig_txt = pcb_orig.read_text(encoding="utf-8")
    fcu_segs = re.findall(
        r'\(segment\s+\(start\s+([0-9.-]+)\s+([0-9.-]+)\)\s+\(end\s+[0-9.-]+\s+[0-9.-]+\)'
        r'\s+\(width\s+[0-9.-]+\)\s+\(layer\s+"F\.Cu"\)\s+\(net\s+(\d+)\)',
        orig_txt,
    )
    gnd_pt = next(s for s in fcu_segs if s[2] == "1")
    v12_pt = next(s for s in fcu_segs if s[2] == "2")
    short_seg = (
        '\t(segment\n'
        f'\t\t(start {gnd_pt[0]} {gnd_pt[1]})\n'
        f'\t\t(end {v12_pt[0]} {v12_pt[1]})\n'
        '\t\t(width 0.500)\n'
        '\t\t(layer "F.Cu")\n'
        '\t\t(net "GND")\n'
        f'\t\t(uuid "{uuid.uuid4()}")\n'
        '\t)\n'
    )
    short_pcb = tmp_path / "short.kicad_pcb"
    idx = orig_txt.rfind(")")
    short_pcb.write_text(orig_txt[:idx] + short_seg + orig_txt[idx:], encoding="utf-8")
    short_drc = kicad.run_drc(short_pcb, tmp_path / "short_drc.json", refill_zones=True, all_track_errors=True)
    assert short_drc.ok is False
    assert any(v.get("type") == "shorting_items" for v in short_drc.data["violations"])

    # 2. IPC-D-356A parity catches planted short, planted open, and planted missing pin
    base_pads = {("U1", "1"): "GND", ("U1", "2"): "+12V", ("U1", "3"): "+3.3V", ("C1", "1"): "+12V"}
    ipc_short = [
        {"refdes": "U1", "pin": "1", "net": "GND"},
        {"refdes": "U1", "pin": "2", "net": "GND"},  # shorted to GND!
        {"refdes": "U1", "pin": "3", "net": "+3.3V"},
        {"refdes": "C1", "pin": "1", "net": "+12V"},
    ]
    r_short = compare_ipcd356_pad_nets(base_pads, ipc_short)
    assert r_short["passed"] is False and ["+12V", "GND"] in r_short["shorts"]

    ipc_open = [
        {"refdes": "U1", "pin": "1", "net": "GND"},
        {"refdes": "U1", "pin": "2", "net": "+12V"},
        {"refdes": "U1", "pin": "3", "net": "+3.3V"},
        {"refdes": "C1", "pin": "1", "net": "+12V_SPLIT"},  # split net = open!
    ]
    r_open = compare_ipcd356_pad_nets(base_pads, ipc_open)
    assert r_open["passed"] is False and "+12V" in r_open["opens"]

    ipc_missing = [
        {"refdes": "U1", "pin": "1", "net": "GND"},
        {"refdes": "U1", "pin": "2", "net": "+12V"},
        {"refdes": "U1", "pin": "3", "net": "+3.3V"},
    ]
    r_miss = compare_ipcd356_pad_nets(base_pads, ipc_missing)
    assert r_miss["passed"] is False and ["C1", "1"] in r_miss["missing_pins"]

    # 3. Planted wrong-pin / swapped pin name in real DuckDB PartVault -> PIN_PARITY_MISMATCH
    with VaultReader(VAULT_DB) as vault:
        pair = vault.find_symbol_with_matching_footprint(min_pins=4)
        assert pair is not None
        pins = vault.get_symbol_pins(pair[0])
        swapped = {str(p["pin_number"]): str(p["pin_name"]) for p in pins}
        p_keys = sorted(swapped.keys())
        swapped[p_keys[0]] = "WRONG_SWAPPED_PIN_NAME"
        with pytest.raises(VaultError, match="PIN_PARITY_MISMATCH"):
            vault.verify_pin_parity(pair[0], pair[1], expected_pin_names=swapped)

    # 4. Real KiCad DRC catches planted open net (unrouted board)
    open_drc = kicad.run_drc(pcb_4l, tmp_path / "open_drc.json", refill_zones=True)
    assert open_drc.ok is False and open_drc.data["unconnected_count"] >= 5

    # 5. Host Java < 25 explicitly rejected with TOOL_VERSION_MISMATCH
    host_java = shutil.which("java")
    if host_java:
        host_info = probe_java_runtime(host_java)
        if host_info["found"] and (host_info["major"] or 0) < 25:
            dsn = tmp_path / "t.dsn"
            dsn.write_text("(pcb t (structure (boundary (rect pcb 0 0 10 10))) (network (net GND)))", encoding="utf-8")
            fr = FreeroutingAdapter(repo_root=REPO_ROOT, java_bin=host_java)
            with pytest.raises(AdapterError) as exc_info:
                fr.run_route(dsn, tmp_path / "t.ses", workspace_root=tmp_path)
            _assert_error_envelope(exc_info.value, "TOOL_VERSION_MISMATCH")

    # 6. Typst root escape rejected with SYMLINK_ESCAPE
    doc_root = tmp_path / "doc_root"
    doc_root.mkdir()
    typ_in = doc_root / "a.typ"
    typ_in.write_text("= test\n", encoding="utf-8")
    with pytest.raises(AdapterError) as exc_info:
        typst.compile_document(typ_in, tmp_path / "outside.pdf", root_dir=doc_root)
    _assert_error_envelope(exc_info.value, "SYMLINK_ESCAPE")

    # 7. Tampered .vdz archive rejected with SHA256_MISMATCH
    ws_dir = tmp_path / "tamper_ws"
    init_project_workspace(
        ws_dir,
        "tamper-check",
        project_uuid=str(uuid.uuid4()),
        board_uuid=str(uuid.uuid4()),
        init_git=False,
    )
    good_vdz = tmp_path / "good.vdz"
    pack_vdz(ws_dir, good_vdz)
    import zipfile

    tampered_vdz = tmp_path / "tampered.vdz"
    with zipfile.ZipFile(good_vdz, "r") as src, zipfile.ZipFile(tampered_vdz, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "board.toml":
                data = data.replace(b"tamper-check", b"TAMPERED-CHK")
            dst.writestr(item, data)
    with pytest.raises(ValueError, match="SHA256_MISMATCH"):
        unpack_vdz(tampered_vdz, tmp_path / "tamper_out")

    # Verify frozen oracle files remain 100% untouched
    _verify_frozen_oracle_intact()


def test_s404_live_ses_exact_coords_and_summary_cross_check() -> None:
    """Strictly cross-check the live FreeRouting 2.6.0 SES file against summary.json and exact integer nm bounds."""
    ses_file = ARTIFACTS_DIR / "golden-buck-mcu-4l.ses"
    summary_file = ARTIFACTS_DIR / "summary.json"
    assert ses_file.is_file(), "Live FreeRouting SES missing — run test_s404_full_4layer_vertical_slice_e2e first"
    assert summary_file.is_file(), "summary.json missing — run test_s404_full_4layer_vertical_slice_e2e first"

    ses_txt = ses_file.read_text(encoding="utf-8")
    ses_info = validate_ses_text(ses_txt, label=ses_file.name)
    summary = json.loads(summary_file.read_text(encoding="utf-8"))

    assert ses_info["wire_count"] == summary["ses_wires"] and ses_info["wire_count"] >= 5
    assert ses_info["via_count"] == summary["ses_vias"]
    assert "(resolution um 10)" in ses_txt
    assert len(hashlib.sha256(ses_txt.encode("utf-8")).hexdigest()) == 64

    # Verify every emitted path coordinate parses as a valid integer within the 60x40 mm board envelope (plus margin)
    paths = re.findall(r"\(\s*path\s+([A-Za-z0-9_.]+)\s+(\d+)\s+([^)]+)\)", ses_txt)
    assert len(paths) == ses_info["wire_count"]
    for _layer, width_raw, coords_raw in paths:
        width_nm = int(width_raw) * 100  # resolution um 10 => 1 unit = 100 nm
        assert 50_000 <= width_nm <= 5_000_000, f"Unexpected trace width {width_nm} nm"
        nums = [int(tok) for tok in coords_raw.strip().split()]
        assert len(nums) >= 4 and len(nums) % 2 == 0
        for x_raw, y_raw in zip(nums[0::2], nums[1::2], strict=True):
            x_nm = x_raw * 100
            y_nm = y_raw * 100
            assert -5_000_000 <= x_nm <= 65_000_000, f"x_nm out of board envelope: {x_nm}"
            assert -45_000_000 <= y_nm <= 5_000_000, f"y_nm out of board envelope: {y_nm}"
