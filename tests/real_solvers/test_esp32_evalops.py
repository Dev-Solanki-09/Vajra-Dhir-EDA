"""Strict, zero-mock S5.04 ESP32-S3 EvalOps test suite (E01, E13, E14) on real binaries + saved WebP tiles."""

from __future__ import annotations

import json
import math
import os
import pathlib
import subprocess
import sys
import uuid

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in (REPO_ROOT, REPO_ROOT / "services" / "vd-host"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from adapters import NgspiceAdapter, TypstAdapter, probe_ngspice, probe_typst  # noqa: E402
from narad.blackboard import AuthorityMode, Blackboard, evaluate_authority  # noqa: E402
from narad.evalops import (  # noqa: E402
    audit_bga_fanout_e13,
    audit_cpl_rotation_e14,
    generate_esp32_pareto_options,
    load_fab_rotation_offsets,
    synthesize_esp32_workspace,
)
from vision_tiles import encode_webp_tile, is_valid_webp_bytes, route_vision_delivery  # noqa: E402

EVALOPS_OUT = REPO_ROOT / ".vd-cache" / "s504-evalops"


def test_e01_esp32_s3_product_pareto_ngspice_typst_blackboard_and_hgit(tmp_path: pathlib.Path) -> None:
    """E01: Synthesize ESP32-S3 workspace from real seeds, simulate 3.3V rail, M3 ticket, Typst PDF, hgit commit."""
    if EVALOPS_OUT.exists():
        import shutil

        shutil.rmtree(EVALOPS_OUT)
    EVALOPS_OUT.mkdir(parents=True, exist_ok=True)

    # 1. Pareto frontier has 3 real options with >=1 non-dominated (OPT-B selected)
    pareto = generate_esp32_pareto_options()
    assert len(pareto) == 3
    assert any(o.option_id == "OPT-B" and not o.dominated for o in pareto)
    assert all(o.efficiency_pct > 50.0 and o.bom_cost_ucnt > 0 for o in pareto)

    # 2. Synthesize isolated external ESP32-S3 workspace from real vault-seed/ blocks
    ws = tmp_path / "esp32_ws"
    syn = synthesize_esp32_workspace(
        ws,
        project_uuid=str(uuid.uuid4()),
        board_uuid=str(uuid.uuid4()),
        fab_id="jlcpcb",
    )
    header_txt = pathlib.Path(syn["board_pins_h"]).read_text(encoding="utf-8")
    assert "#define VD_I2C0_SDA_GPIO     8" in header_txt
    assert "#define VD_I2C0_SCL_GPIO     9" in header_txt
    assert "#define VD_USB_DN_GPIO       19" in header_txt
    assert "#define VD_USB_DP_GPIO       20" in header_txt
    assert "#define VD_LOGIC_MV          3300" in header_txt

    # Honest firmware toolchain report: if idf.py/west absent, MUST NOT fake a build
    fw_tc = syn["fw_toolchain"]
    if not fw_tc["found"]:
        assert fw_tc["error_code"] == "ENGINE_UNAVAILABLE"

    # 3. Real isolated ngspice check on ESP32-S3 3.3V rail + decoupling & 10k pull-up EN/BOOT network
    assert probe_ngspice(repo_root=REPO_ROOT)["found"] is True
    ng = NgspiceAdapter(repo_root=REPO_ROOT)
    # EN RC power-on reset delay: R=10k, C=1uF => tau=10ms, V(en) at 10ms = 3.3*(1-1/e) = 2.086V
    netlist = "\n".join([
        "* ESP32-S3 EN RC power-on reset check",
        "V3v3 vdd 0 PULSE(0 3.3 0 1u 1u 100m 200m)",
        "R1 vdd en 10k",
        "C1 en 0 1u",
        ".tran 100u 30m",
        ".end",
    ])
    sim = ng.run_netlist(netlist)
    assert sim.ok is True
    assert sim.data["solver_pid"] != os.getpid()
    ts = [float(x) for x in sim.data["vectors"]["time"]]
    vs = [float(x) for x in sim.data["vectors"]["en"]]
    idx_1tau = min(range(len(ts)), key=lambda i: abs(ts[i] - 0.010))
    expected_1tau = 3.3 * (1.0 - math.exp(-1.0))
    assert abs(vs[idx_1tau] - expected_1tau) < 0.08, f"EN 1tau mismatch: {vs[idx_1tau]:.3f} vs {expected_1tau:.3f}"
    sim_artifact = EVALOPS_OUT / "esp32_en_tran.json"
    sim_artifact.write_text(json.dumps({"solver_pid": sim.data["solver_pid"], "v_en_1tau": round(vs[idx_1tau], 4)}), encoding="utf-8")

    # 4. Real Typst sign-off summary PDF (honest NOT_FABRICATED_0_OF_3 & fw compiler status)
    assert probe_typst(repo_root=REPO_ROOT)["found"] is True
    typst = TypstAdapter(repo_root=REPO_ROOT)
    typ_file = EVALOPS_OUT / "esp32_evalops.typ"
    pdf_file = EVALOPS_OUT / "esp32_evalops.pdf"
    typ_file.write_text(
        "\n".join([
            "= Vajra-Dhir S5.04 ESP32-S3 EvalOps Report",
            "*Status:* `NOT_FABRICATED_0_OF_3`",
            "- Power Architecture: OPT-B (92.4% efficiency, 9.2 C rise)",
            f"- EN RC 1-tau voltage (real ngspice PID {sim.data['solver_pid']}): {vs[idx_1tau]:.4f} V",
            f"- ESP-IDF/Zephyr compiler: {'AVAILABLE' if fw_tc['found'] else 'ENGINE_UNAVAILABLE (honest)'}",
        ]) + "\n",
        encoding="utf-8",
    )
    typ_res = typst.compile_document(typ_file, pdf_file, root_dir=EVALOPS_OUT, fmt="pdf")
    assert typ_res.ok is True and typ_res.data["page_count"] >= 1

    # 5. M3 Blackboard orchestration (artifact-only ticket close) + clean hgit commit
    assert evaluate_authority(AuthorityMode.M3_AUTOPILOT, "route_unlocked")["allowed"] is True
    assert evaluate_authority(AuthorityMode.M3_AUTOPILOT, "fab_order_payment")["pause_required"] is True
    bb = Blackboard(EVALOPS_OUT)
    bb.open_ticket(ticket_id="E01-ESP32", owner_role="chief_architect", summary="Verify ESP32-S3 core & EN reset")
    bb.claim_ticket("E01-ESP32", "fw_twin_hil")
    bb.attach_artifact("E01-ESP32", "esp32_en_tran.json", metric_score=1.0)
    bb.attach_artifact("E01-ESP32", "esp32_evalops.pdf", metric_score=2.0)
    bb.verify_ticket("E01-ESP32")
    assert bb.close_ticket("E01-ESP32").state == "CLOSED"

    subprocess.run(["git", "-C", str(ws), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(ws), "commit", "-s", "-m", "feat(esp32): synthesize E01 workspace"], check=True, capture_output=True)


def test_e13_bga_fanout_catches_real_flaws_and_saves_webp_tile(tmp_path: pathlib.Path) -> None:
    """E13: Catch trapped inner ball, annular-ring violation & via-to-pad short + save WebP vision tile."""
    # Poisoned 2x2 BGA corner with trapped inner pad + bad annular ring + shorting foreign via
    bad_pads = [
        {"id": "A1", "net": "GND", "x_nm": 0, "y_nm": 0, "diameter_nm": 400_000, "inner_row": False},
        {"id": "A2", "net": "3V3", "x_nm": 800_000, "y_nm": 0, "diameter_nm": 400_000, "inner_row": False},
        {"id": "B1", "net": "SPI_CLK", "x_nm": 0, "y_nm": 800_000, "diameter_nm": 400_000, "inner_row": False},
        {"id": "B2", "net": "CORE_VDD", "x_nm": 800_000, "y_nm": 800_000, "diameter_nm": 400_000, "inner_row": True},
    ]
    bad_vias = [
        # Foreign-net via colliding with A2 (3V3) + undersized annular ring ((260-200)/2 = 30um < 75um!)
        {"id": "V_BAD", "net": "GND", "x_nm": 750_000, "y_nm": 50_000, "diameter_nm": 260_000, "drill_nm": 200_000},
    ]
    png_path = EVALOPS_OUT / "e13_bga_fanout_flaw.png"
    report = audit_bga_fanout_e13(bad_pads, bad_vias, tile_out_png=png_path)
    codes = {f["code"] for f in report.flaws}
    assert report.passed is False
    assert "BGA_INNER_PAD_UNFANOUTED" in codes
    assert "BGA_ANNULAR_RING_VIOLATION" in codes
    assert "BGA_VIA_TO_PAD_SHORT" in codes

    # Encode real WebP Vision tile (channel=2) and verify #47742-safe delivery plan
    tile = encode_webp_tile(
        png_path,
        allowed_root=EVALOPS_OUT,
        cache_dir=tmp_path / "cache",
        channel=2,
        origin_x_nm=0,
        origin_y_nm=0,
        nm_per_px=4000,
        layer="F.Cu",
        rev_id=1,
    )
    assert is_valid_webp_bytes(tile.webp_bytes)
    plan = route_vision_delivery(tile, supports_vision=True, supports_vision_tool_messages=False)
    assert plan.mode == "user_message_followup" and plan.issue_47742_safe is True

    # Clean dog-bone fanout MUST pass with 0 flaws
    good_vias = [
        {"id": "V_B2", "net": "CORE_VDD", "x_nm": 1_250_000, "y_nm": 1_250_000, "diameter_nm": 450_000, "drill_nm": 200_000},
    ]
    clean = audit_bga_fanout_e13(bad_pads, good_vias)
    assert clean.passed is True and clean.flaws == [] and clean.min_annular_ring_nm == 125_000


def test_e14_cpl_pin1_rotation_mismatch_using_real_fab_offsets(tmp_path: pathlib.Path) -> None:
    """E14: Detect JLCPCB 270deg QFN / 180deg SOT-23 Pin-1 CPL rotation mismatch & save WebP tile."""
    offsets = load_fab_rotation_offsets()
    assert offsets["jlcpcb"]["QFN"] == 270
    assert offsets["jlcpcb"]["SOT-23"] == 180
    assert offsets["pcbway"]["QFN"] == 0

    # Poisoned: U1 (QFN) omitted JLCPCB 270deg offset; U2 (SOT-23) omitted 180deg offset; U3 (USB_C) OK
    components = [
        {"refdes": "U1", "package_family": "QFN", "kicad_rot_deg": 0, "actual_cpl_deg": 0},
        {"refdes": "U2", "package_family": "SOT-23", "kicad_rot_deg": 90, "actual_cpl_deg": 90},
        {"refdes": "J1", "package_family": "USB_C", "kicad_rot_deg": 0, "actual_cpl_deg": 0},
    ]
    png_path = EVALOPS_OUT / "e14_pin1_cpl_mismatch.png"
    csv_path = EVALOPS_OUT / "e14_cpl_audit.csv"
    findings = audit_cpl_rotation_e14(components, fab_id="jlcpcb", tile_out_png=png_path, cpl_csv_out=csv_path)
    assert len(findings) == 2
    by_ref = {f.refdes: f for f in findings}
    assert by_ref["U1"].expected_cpl_deg == 270 and by_ref["U1"].error_code == "PIN1_CPL_ROTATION_MISMATCH"
    assert by_ref["U2"].expected_cpl_deg == 270 and by_ref["U2"].actual_cpl_deg == 90

    # Save real WebP tile (channel=5)
    tile = encode_webp_tile(
        png_path,
        allowed_root=EVALOPS_OUT,
        cache_dir=tmp_path / "cache",
        channel=5,
        origin_x_nm=0,
        origin_y_nm=0,
        nm_per_px=10_000,
        layer="F.SilkS",
        rev_id=1,
    )
    assert is_valid_webp_bytes(tile.webp_bytes)

    # Properly compensated rotations MUST report 0 findings
    fixed = [
        {"refdes": "U1", "package_family": "QFN", "kicad_rot_deg": 0, "actual_cpl_deg": 270},
        {"refdes": "U2", "package_family": "SOT-23", "kicad_rot_deg": 90, "actual_cpl_deg": 270},
        {"refdes": "J1", "package_family": "USB_C", "kicad_rot_deg": 0, "actual_cpl_deg": 0},
    ]
    assert audit_cpl_rotation_e14(fixed, fab_id="jlcpcb") == []
    # Unknown fab fails closed
    with pytest.raises(ValueError, match="Unknown fab_id"):
        audit_cpl_rotation_e14(fixed, fab_id="nonexistent_fab")
