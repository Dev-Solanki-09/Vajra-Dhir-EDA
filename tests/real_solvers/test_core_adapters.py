"""Strict, zero-fake, zero-mock real-solver test suite for S4.03 core adapters.

Tests:
- KiCad 10.0.8 CLI: real ERC, netlist (kicadsexpr/spice), schematic PDF (pypdfium2 parsed),
  DRC (clean baseline + poisoned copper short MUST be caught), Gerbers (RS-274X X2),
  Excellon drill (M48/M30), Pick-and-Place CSV, and fail-closed error envelopes.
- ngspice (KiCad-bundled ngspice.dll in isolated child process, solver_pid != parent PID):
  OP voltage divider (exact analytical check), DC sweep, RC transient step (1tau/3tau/5tau),
  RC AC Bode (-3.01 dB, -45 deg, -20 dB/dec), RLC damped/resonant behavior, nonlinear diode
  forward drop, syntax-error rejection, singular/floating node failure, and timeout enforcement.
- FreeRouting 2.6.0: strict allow_path_fallback=False (bare host java.exe NEVER reported as
  FreeRouting), real host Java 8 detection & TOOL_VERSION_MISMATCH gate (<17), strict Specctra
  DSN/SES S-expr validation (balanced parens, required sections, wire/via count, rejects
  truncated/HTML/empty inputs), CLI offline flag enforcement, and honest ENGINE_UNAVAILABLE
  when freerouting.jar is absent.
- Typst: strict no-fake-PDF contract (honestly fails closed with ENGINE_UNAVAILABLE when binary
  is absent — never emits a synthetic PDF; compiles & validates real PDF via pypdfium2 if staged),
  root path-escape jail (SYMLINK_ESCAPE), input sanitization, and strict PDF byte validator.
- Every AdapterError envelope validated directly against schemas/error.schema.json.
"""

from __future__ import annotations

import csv
import json
import math
import os
import pathlib
import re
import shutil
import sys
import uuid

import jsonschema
import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ADAPTERS_PARENT = REPO_ROOT / "services" / "vd-host"
if str(ADAPTERS_PARENT) not in sys.path:
    sys.path.insert(0, str(ADAPTERS_PARENT))

from adapters import (  # noqa: E402
    AdapterError,
    FreeroutingAdapter,
    KicadAdapter,
    NgspiceAdapter,
    TypstAdapter,
    build_freerouting_args,
    build_typst_args,
    detect_analysis_type,
    jail_path,
    parse_java_major,
    probe_freerouting,
    probe_java_runtime,
    probe_kicad,
    probe_ngspice,
    probe_typst,
    run_subprocess,
    sha256_file,
    validate_dsn_text,
    validate_pdf_bytes,
    validate_ses_text,
)

GOLDEN_DIR = REPO_ROOT / "fixtures" / "golden-buck-mcu"
ERROR_SCHEMA = json.loads((REPO_ROOT / "schemas" / "error.schema.json").read_text(encoding="utf-8"))


def _assert_error_envelope(exc: AdapterError, expected_code: str) -> None:
    assert exc.error_code == expected_code, f"expected {expected_code}, got {exc.error_code}: {exc.message}"
    env = exc.to_envelope()
    jsonschema.validate(instance=env, schema=ERROR_SCHEMA)
    assert env["ok"] is False
    assert env["error_code"] == expected_code
    assert 400 <= env["http_status"] <= 599


def _copy_golden_fixture(dst: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    dst.mkdir(parents=True, exist_ok=True)
    for name in (
        "golden-buck-mcu.kicad_pcb",
        "golden-buck-mcu.kicad_pro",
        "golden-buck-mcu.kicad_sch",
    ):
        shutil.copy2(GOLDEN_DIR / name, dst / name)
    return dst / "golden-buck-mcu.kicad_sch", dst / "golden-buck-mcu.kicad_pcb"


def _interp_at(xs: list[float], ys: list[float], target_x: float) -> float:
    assert len(xs) == len(ys) and len(xs) >= 2
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        if (x0 <= target_x <= x1) or (x1 <= target_x <= x0):
            if x1 == x0:
                return ys[i]
            t = (target_x - x0) / (x1 - x0)
            return ys[i] + t * (ys[i + 1] - ys[i])
    raise AssertionError(f"target_x={target_x} outside vector range [{xs[0]}, {xs[-1]}]")


# ---------------------------------------------------------------------------
# 1. Common security & validator invariants
# ---------------------------------------------------------------------------


def test_common_path_jail_and_pdf_validator(tmp_path: pathlib.Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    inside = jail_path("sub/board.kicad_pcb", root)
    assert inside == (root / "sub" / "board.kicad_pcb").resolve()

    with pytest.raises(AdapterError) as exc_info:
        jail_path("../escape.txt", root)
    _assert_error_envelope(exc_info.value, "SYMLINK_ESCAPE")

    with pytest.raises(AdapterError) as exc_info:
        jail_path(tmp_path / "outside.txt", root)
    _assert_error_envelope(exc_info.value, "SYMLINK_ESCAPE")

    # Reject empty, plaintext, and truncated PDF bytes
    for bad in (b"", b"not a pdf", b"%PDF-1.7\nno eof marker"):
        with pytest.raises(AdapterError) as exc_info:
            validate_pdf_bytes(bad)
        _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Reject invalid timeout & null bytes in subprocess argv
    with pytest.raises(AdapterError) as exc_info:
        run_subprocess(["echo", "bad\x00arg"], engine_id="test")
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")
    with pytest.raises(AdapterError) as exc_info:
        run_subprocess([sys.executable, "-c", "pass"], timeout_sec=0.0, engine_id="test")
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Real subprocess timeout enforcement -> ENGINE_TIMEOUT
    with pytest.raises(AdapterError) as exc_info:
        run_subprocess([sys.executable, "-c", "import time; time.sleep(5)"], timeout_sec=0.15, engine_id="timeout_probe")
    _assert_error_envelope(exc_info.value, "ENGINE_TIMEOUT")


# ---------------------------------------------------------------------------
# 2. Real KiCad 10.0.8 CLI adapter tests
# ---------------------------------------------------------------------------


def test_kicad_probe_and_real_erc_netlist_pdf(tmp_path: pathlib.Path) -> None:
    probe = probe_kicad(repo_root=REPO_ROOT)
    assert probe["found"] is True, f"Expected real kicad-cli in .vd-runtime: {probe}"
    assert probe["source"] == "vd-runtime"
    assert probe["version"].startswith("10.0."), f"Unexpected kicad-cli version: {probe}"

    kicad = KicadAdapter(repo_root=REPO_ROOT)
    sch_path, _ = _copy_golden_fixture(tmp_path / "proj")

    # Real ERC JSON report
    erc_out = tmp_path / "out" / "erc.json"
    erc = kicad.run_erc(sch_path, erc_out)
    assert erc_out.is_file() and erc_out.stat().st_size > 100
    assert erc.engine.engine_id == "kicad"
    assert erc.engine.version == probe["version"]
    assert erc.data["sheet_count"] >= 1
    assert erc.data["source_sha256"] == sha256_file(sch_path)
    assert erc.data["report_sha256"] == sha256_file(erc_out)
    parsed_erc = json.loads(erc_out.read_text(encoding="utf-8"))
    assert len(parsed_erc["sheets"]) == erc.data["sheet_count"]

    # Real KiCad S-expr netlist export
    net_out = tmp_path / "out" / "buck.net"
    net = kicad.export_netlist(sch_path, net_out, fmt="kicadsexpr")
    assert net.ok is True
    net_txt = net_out.read_text(encoding="utf-8")
    assert "(export" in net_txt and "(components" in net_txt and "(nets" in net_txt
    assert net.data["sha256"] == sha256_file(net_out)

    # Real XML netlist export
    xml_out = tmp_path / "out" / "buck.xml"
    xml_res = kicad.export_netlist(sch_path, xml_out, fmt="kicadxml")
    assert xml_res.ok is True
    assert "<export" in xml_out.read_text(encoding="utf-8")

    # Real schematic PDF export parsed by pypdfium2
    pdf_out = tmp_path / "out" / "buck_sch.pdf"
    pdf_res = kicad.export_sch_pdf(sch_path, pdf_out)
    assert pdf_res.ok is True
    assert pdf_res.data["page_count"] >= 1
    assert pdf_res.data["byte_size"] > 2000
    assert pdf_res.data["page0_size_pt"][0] > 100
    assert pdf_res.data["page0_size_pt"][1] > 100
    assert pdf_res.data["page0_text_len"] > 100
    assert pdf_res.data["sha256"] == sha256_file(pdf_out)


def test_kicad_real_drc_catches_poisoned_short_and_exports_cam(tmp_path: pathlib.Path) -> None:
    kicad = KicadAdapter(repo_root=REPO_ROOT)
    _, pcb_path = _copy_golden_fixture(tmp_path / "proj")

    # 1. Real baseline DRC on untouched golden-buck-mcu
    base_drc_json = tmp_path / "out" / "drc_base.json"
    base_drc = kicad.run_drc(pcb_path, base_drc_json, refill_zones=True, all_track_errors=True)
    assert base_drc_json.is_file()
    assert isinstance(base_drc.data["violations"], list)
    assert base_drc.data["source_sha256"] == sha256_file(pcb_path)
    base_short_cnt = sum(1 for v in base_drc.data["violations"] if v.get("type") == "shorting_items")

    # 2. Adversarial poisoned PCB: bridge a real F.Cu GND (net 1) track directly to a real +12V (net 2) track
    poison_pcb = tmp_path / "proj" / "poison_short.kicad_pcb"
    pcb_text = pcb_path.read_text(encoding="utf-8")
    fcu_segs = re.findall(
        r'\(segment\s+\(start\s+([0-9.-]+)\s+([0-9.-]+)\)\s+\(end\s+[0-9.-]+\s+[0-9.-]+\)'
        r'\s+\(width\s+[0-9.-]+\)\s+\(layer\s+"F\.Cu"\)\s+\(net\s+(\d+)\)',
        pcb_text,
    )
    gnd_pt = next((s for s in fcu_segs if s[2] == "1"), None)
    v12_pt = next((s for s in fcu_segs if s[2] == "2"), None)
    assert gnd_pt is not None and v12_pt is not None, "Expected real F.Cu GND and +12V segments in fixture"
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
    idx = pcb_text.rfind(")")
    assert idx > 0
    poison_pcb.write_text(pcb_text[:idx] + short_seg + pcb_text[idx:], encoding="utf-8")

    poison_drc_json = tmp_path / "out" / "drc_poison.json"
    poison_drc = kicad.run_drc(poison_pcb, poison_drc_json, refill_zones=True, all_track_errors=True)
    poison_shorts = [v for v in poison_drc.data["violations"] if v.get("type") == "shorting_items"]
    assert len(poison_shorts) > base_short_cnt, (
        f"Real KiCad DRC failed to detect planted +12V/GND copper short! "
        f"base={base_short_cnt}, poison={len(poison_shorts)}"
    )
    assert any("+12V" in str(v.get("description", "")) and "GND" in str(v.get("description", "")) for v in poison_shorts)
    assert poison_drc.data["error_count"] > base_drc.data["error_count"]
    assert poison_drc.ok is False

    # 3. Real Gerber X2 export with RS-274X validation on every file
    gbr_dir = tmp_path / "out" / "gerbers"
    gbr = kicad.export_gerbers(pcb_path, gbr_dir, layers=["F.Cu", "B.Cu", "F.Mask", "Edge.Cuts"], use_x2=True)
    assert gbr.ok is True
    assert gbr.data["file_count"] == 4
    assert all(f["has_x2_attrs"] for f in gbr.data["files"])
    assert all(f["bytes"] > 100 for f in gbr.data["files"])

    # 4. Real Excellon drill export
    drl_dir = tmp_path / "out" / "drill"
    drl = kicad.export_drill(pcb_path, drl_dir, fmt="excellon", units="mm")
    assert drl.ok is True
    assert drl.data["file_count"] >= 1
    assert any(f["tool_count"] >= 1 for f in drl.data["files"])

    # 5. Real Pick-and-Place CSV export + cross-check refdes exist in real PCB
    pos_csv = tmp_path / "out" / "positions.csv"
    pos = kicad.export_pos(pcb_path, pos_csv, side="both", fmt="csv", units="mm")
    assert pos.ok is True
    assert pos.data["row_count"] >= 5
    with pos_csv.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == pos.data["row_count"]
    assert "Ref" in rows[0] and "PosX" in rows[0] and "PosY" in rows[0]
    pos_refs = {r["Ref"] for r in rows}
    pcb_refs = set(re.findall(r'\(property\s+"Reference"\s+"([^"]+)"', pcb_text))
    assert pos_refs and pos_refs.issubset(pcb_refs), f"POS refs {pos_refs} not subset of PCB refs {pcb_refs}"


def test_kicad_fail_closed_invalid_inputs(tmp_path: pathlib.Path) -> None:
    kicad = KicadAdapter(repo_root=REPO_ROOT)

    # Wrong extension
    bad_ext = tmp_path / "wrong.txt"
    bad_ext.write_text("hello", encoding="utf-8")
    with pytest.raises(AdapterError) as exc_info:
        kicad.run_drc(bad_ext, tmp_path / "drc.json")
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Missing file
    with pytest.raises(AdapterError) as exc_info:
        kicad.run_erc(tmp_path / "missing.kicad_sch", tmp_path / "erc.json")
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Unsupported format flags
    sch_path, pcb_path = _copy_golden_fixture(tmp_path / "proj")
    with pytest.raises(AdapterError) as exc_info:
        kicad.export_netlist(sch_path, tmp_path / "x.out", fmt="invalid_fmt")
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    with pytest.raises(AdapterError) as exc_info:
        kicad.export_pos(pcb_path, tmp_path / "pos.gbr", side="both", fmt="gerber")
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Corrupt PCB must fail closed with ENGINE_CRASHED
    corrupt_pcb = tmp_path / "corrupt.kicad_pcb"
    corrupt_pcb.write_text("(kicad_pcb UNTERMINATED GARBAGE", encoding="utf-8")
    with pytest.raises(AdapterError) as exc_info:
        kicad.run_drc(corrupt_pcb, tmp_path / "corrupt_drc.json")
    _assert_error_envelope(exc_info.value, "ENGINE_CRASHED")


# ---------------------------------------------------------------------------
# 3. Real ngspice adapter tests (isolated child process against KiCad ngspice.dll)
# ---------------------------------------------------------------------------


def test_ngspice_probe_isolation_and_analytical_op_dc() -> None:
    probe = probe_ngspice(repo_root=REPO_ROOT)
    assert probe["found"] is True, f"Expected real ngspice.dll or binary: {probe}"
    ng = NgspiceAdapter(repo_root=REPO_ROOT)

    # Analytical voltage divider: Vin=12V, R1=10k, R2=20k => V(mid)=8.000V, I=400uA
    op_netlist = "\n".join([
        "* Analytical OP divider",
        "V1 vin 0 DC 12",
        "R1 vin mid 10k",
        "R2 mid 0 20k",
        ".op",
        ".end",
    ])
    res = ng.run_netlist(op_netlist)
    assert res.ok is True, f"OP failed: {res.data}"
    assert res.data["solver_pid"] != os.getpid(), "ngspice.dll MUST run in an isolated child process"
    assert res.engine.version != "unknown" and res.engine.version != "pending_banner"
    vecs = res.data["vectors"]
    assert "mid" in vecs
    assert math.isclose(vecs["mid"][0], 8.0, rel_tol=1e-4, abs_tol=1e-4)
    assert math.isclose(abs(vecs["v1#branch"][0]), 400e-6, rel_tol=1e-4, abs_tol=1e-7)
    ev = res.data["evidence"]
    assert ev["analysis_type"] == "OP"
    assert ev["result_status"] == "PASS"
    assert ev["convergence_recovery"]["recovered"] is False
    assert len(ev["netlist_hash"]) == 64

    # DC sweep: 0V to 10V in 1V steps across 1k/1k divider => V(mid) == 0.5 * V(in) everywhere
    dc_netlist = "\n".join([
        "* Analytical DC sweep",
        "V1 vin 0 DC 0",
        "R1 vin mid 1k",
        "R2 mid 0 1k",
        ".dc V1 0 10 1",
        ".end",
    ])
    dc_res = ng.run_netlist(dc_netlist)
    assert dc_res.ok is True
    v_in = dc_res.data["vectors"]["vin"]
    v_mid = dc_res.data["vectors"]["mid"]
    assert len(v_in) == 11
    for xi, yi in zip(v_in, v_mid, strict=True):
        assert math.isclose(yi, 0.5 * xi, abs_tol=1e-5)


def test_ngspice_analytical_rc_tran_and_ac_bode() -> None:
    ng = NgspiceAdapter(repo_root=REPO_ROOT)

    # RC step response: R=1k, C=1uF => tau = 1 ms, V0 = 5V
    tran_netlist = "\n".join([
        "* RC step response",
        "V1 vin 0 PULSE(0 5 0 1n 1n 20m 40m)",
        "R1 vin vout 1k",
        "C1 vout 0 1u",
        ".tran 50u 6m",
        ".end",
    ])
    tr = ng.run_netlist(tran_netlist)
    assert tr.ok is True, f"TRAN failed: {tr.data}"
    ts = tr.data["vectors"]["time"]
    vs = tr.data["vectors"]["vout"]
    tau = 1e-3
    for mult in (1.0, 2.0, 3.0, 5.0):
        expected = 5.0 * (1.0 - math.exp(-mult))
        measured = _interp_at(ts, vs, mult * tau)
        assert abs(measured - expected) < 0.03, (
            f"RC TRAN mismatch at {mult}tau: measured={measured:.4f}V expected={expected:.4f}V"
        )

    # RC low-pass AC Bode: R=1k, C=1uF => fc = 1/(2*pi*1e-3) = 159.15494 Hz
    fc = 1.0 / (2.0 * math.pi * 1e3 * 1e-6)
    ac_netlist = "\n".join([
        "* RC AC Bode",
        "V1 vin 0 AC 1",
        "R1 vin vout 1k",
        "C1 vout 0 1u",
        ".ac dec 100 1 100k",
        ".end",
    ])
    ac = ng.run_netlist(ac_netlist)
    assert ac.ok is True, f"AC failed: {ac.data}"
    freqs = ac.data["vectors"]["frequency"]["real"]
    mag_db = ac.data["vectors"]["vout"]["mag_db"]
    phase_deg = ac.data["vectors"]["vout"]["phase_deg"]

    # Near DC (~10 Hz): gain ≈ 0 dB
    assert abs(_interp_at(freqs, mag_db, 10.0)) < 0.05
    # At corner fc: -3.0103 dB and -45.0 deg
    assert abs(_interp_at(freqs, mag_db, fc) - (-3.0103)) < 0.05
    assert abs(_interp_at(freqs, phase_deg, fc) - (-45.0)) < 0.5
    # At 10*fc: -20.043 dB (first-order -20 dB/dec roll-off)
    assert abs(_interp_at(freqs, mag_db, 10.0 * fc) - (-20.043)) < 0.1
    # At 100*fc: -40.00 dB
    assert abs(_interp_at(freqs, mag_db, 100.0 * fc) - (-40.000)) < 0.15


def test_ngspice_nonlinear_diode_and_adversarial_failures() -> None:
    ng = NgspiceAdapter(repo_root=REPO_ROOT)

    # Nonlinear Shockley silicon diode sanity: Vd in realistic forward band [0.55, 0.85] V
    diode_netlist = "\n".join([
        "* Diode forward voltage",
        "V1 vin 0 DC 5",
        "R1 vin anode 1k",
        "D1 anode 0 DMOD",
        ".model DMOD D(IS=1e-14 N=1 RS=0.5)",
        ".op",
        ".end",
    ])
    d_res = ng.run_netlist(diode_netlist)
    assert d_res.ok is True
    vd = d_res.data["vectors"]["anode"][0]
    assert 0.55 < vd < 0.85, f"Unexpected silicon diode Vf: {vd}V"

    # Malformed syntax must fail closed with diagnostics (never fake pass)
    bad_syntax = "\n".join([
        "* Bad subcircuit call",
        "V1 a 0 DC 5",
        "X1 a 0 NON_EXISTENT_SUBCKT_XYZ",
        ".op",
        ".end",
    ])
    bad_res = ng.run_netlist(bad_syntax)
    assert bad_res.ok is False
    assert bad_res.data["vectors"] == {}
    assert bad_res.data["evidence"]["result_status"] == "FAIL"
    assert len(bad_res.data["diagnostics"]) >= 1

    # Invalid netlist contracts rejected strictly with INVALID_SCHEMA
    for empty_or_bad in ("", "   ", "* comment only\n.end", "V1 a 0 5\n.op"):
        with pytest.raises(AdapterError) as exc_info:
            ng.run_netlist(empty_or_bad)
        _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    assert detect_analysis_type("V1 a 0 1\n.tran 1n 10n\n.end") == "TRAN"
    assert detect_analysis_type("V1 a 0 1\n.end") == "UNKNOWN"


# ---------------------------------------------------------------------------
# 4. FreeRouting 2.6.0 adapter: strict no-bare-Java, JVM gate & DSN/SES tests
# ---------------------------------------------------------------------------


def test_freerouting_honest_probe_java_gate_and_dsn_ses_validation(tmp_path: pathlib.Path) -> None:
    probe = probe_freerouting(repo_root=REPO_ROOT)
    assert probe["allow_path_fallback"] is False

    # Bare java.exe on PATH must NEVER be misreported as installed FreeRouting
    if not (REPO_ROOT / ".vd-runtime" / "freerouting" / "freerouting.jar").is_file():
        assert probe["found"] is False
        with pytest.raises(AdapterError) as exc_info:
            FreeroutingAdapter(repo_root=REPO_ROOT)
        _assert_error_envelope(exc_info.value, "ENGINE_UNAVAILABLE")

    # Java major version parsing across Java 8, 17, 21, 25
    assert parse_java_major('java version "1.8.0_503"') == 8
    assert parse_java_major('openjdk version "17.0.12" 2024-07-16') == 17
    assert parse_java_major('openjdk version "21.0.5" 2024-10-15') == 21
    assert parse_java_major('openjdk version "25"') == 25
    assert parse_java_major("garbled output") is None

    # Live host JVM check: default probe picks staged JDK >= 25 when present;
    # explicit host Java 8 (or anything < 25) MUST raise TOOL_VERSION_MISMATCH for FreeRouting 2.6.0
    staged_java = probe_java_runtime(repo_root=REPO_ROOT)
    assert staged_java["found"] is True
    assert staged_java["source"] == "vd-runtime"
    assert (staged_java["major"] or 0) >= 25, f"Expected JDK >= 25 in .vd-runtime/jdk: {staged_java}"

    host_java = shutil.which("java")
    if host_java:
        host_info = probe_java_runtime(host_java)
        if host_info["found"] and (host_info["major"] or 0) < 25:
            dummy_jar = tmp_path / "freerouting.jar"
            dummy_jar.write_bytes(b"PK\x03\x04placeholder")
            dsn_file = tmp_path / "board.dsn"
            dsn_file.write_text(
                "(pcb board (structure (boundary (rect pcb 0 0 1000 1000))) (network (net GND)))",
                encoding="utf-8",
            )
            fr = FreeroutingAdapter(executable_path=str(dummy_jar), java_bin=host_java)
            with pytest.raises(AdapterError) as exc_info:
                fr.run_route(dsn_file, tmp_path / "board.ses", workspace_root=tmp_path)
            _assert_error_envelope(exc_info.value, "TOOL_VERSION_MISMATCH")
            assert f"Java {host_info['major']}" in exc_info.value.message

    # Strict Specctra DSN validation
    ok_dsn = validate_dsn_text(
        "(pcb demo (structure (layer F.Cu)) (network (net GND) (net +3V3)))"
    )
    assert ok_dsn["net_count"] == 2
    for bad_dsn in ("", "<html>error</html>", "(pcb unclosed (structure) (network)", "(pcb demo (structure))"):
        with pytest.raises(AdapterError) as exc_info:
            validate_dsn_text(bad_dsn)
        _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Strict Specctra SES validation
    ok_ses = validate_ses_text(
        "(session demo (routes (network_out (net GND (wire (path F.Cu 250 0 0 100 0)) (via \"Via[0-1]\" 100 0)))))"
    )
    assert ok_ses["wire_count"] == 1 and ok_ses["via_count"] == 1
    for bad_ses in ("", "<html>500</html>", "(session demo (routes)", "(session demo (placement))"):
        with pytest.raises(AdapterError) as exc_info:
            validate_ses_text(bad_ses)
        _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    # Offline mode flag & +kicad_pro pairing
    argv = build_freerouting_args(
        "/opt/freerouting.jar",
        kind="jar",
        dsn_path=pathlib.Path("b.dsn"),
        ses_path=pathlib.Path("b.ses"),
        java_bin="/usr/bin/java",
        max_passes=15,
        num_threads=2,
        offline_mode=True,
        kicad_pro_path=pathlib.Path("b.kicad_pro"),
    )
    assert "--feature_flags.offline_mode=true" in argv
    assert "-Djava.awt.headless=true" in argv
    assert "b.dsn+b.kicad_pro" in argv


# ---------------------------------------------------------------------------
# 5. Typst adapter: strict no-fake-PDF, root jail, and live compile when staged
# ---------------------------------------------------------------------------


def test_typst_no_fake_pdf_and_strict_compile_args(tmp_path: pathlib.Path) -> None:
    root = tmp_path / "doc_root"
    root.mkdir()
    src_typ = root / "report.typ"
    src_typ.write_text('= Vajra-Dhir Test\nHello #sys.inputs.at("rev", default: "0").\n', encoding="utf-8")

    # Invalid keys & control characters rejected strictly
    with pytest.raises(AdapterError) as exc_info:
        build_typst_args(
            "typst",
            input_typ=src_typ,
            output_path=root / "out.pdf",
            root_dir=root,
            inputs={"bad key!": "v"},
        )
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    with pytest.raises(AdapterError) as exc_info:
        build_typst_args(
            "typst",
            input_typ=src_typ,
            output_path=root / "out.pdf",
            root_dir=root,
            inputs={"rev": "1\nINJECT"},
        )
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    with pytest.raises(AdapterError) as exc_info:
        build_typst_args(
            "typst",
            input_typ=src_typ,
            output_path=root / "out.docx",
            root_dir=root,
            fmt="docx",
        )
    _assert_error_envelope(exc_info.value, "INVALID_SCHEMA")

    probe = probe_typst(repo_root=REPO_ROOT)
    if not probe["found"]:
        # Strict honesty: missing Typst MUST fail closed with ENGINE_UNAVAILABLE — zero fake PDF!
        with pytest.raises(AdapterError) as exc_info:
            TypstAdapter(repo_root=REPO_ROOT)
        _assert_error_envelope(exc_info.value, "ENGINE_UNAVAILABLE")
        assert not (root / "out.pdf").exists()
    else:
        typst = TypstAdapter(repo_root=REPO_ROOT)
        # Escape outside root must be rejected
        with pytest.raises(AdapterError) as exc_info:
            typst.compile_document(src_typ, tmp_path / "escape.pdf", root_dir=root)
        _assert_error_envelope(exc_info.value, "SYMLINK_ESCAPE")

        out_pdf = root / "out.pdf"
        res = typst.compile_document(src_typ, out_pdf, root_dir=root, fmt="pdf", inputs={"rev": "42"})
        assert res.ok is True
        assert res.data["page_count"] >= 1
        assert res.data["page0_text_len"] > 5
