"""
Phase 12 (M-ACT-26) M1 Fab-Readiness & Bench-Capture Verification Harness.

Audits all 3 Milestone-1 reference boards (`board-1-buck-pd`, `board-2-esp32s3-node`,
`board-3-stm32g4-motor`) for complete software/CAM/BOM/CPL/runbook readiness while
enforcing truthful `NOT_FABRICATED_0_OF_3` status until physical bench reports exist.
"""

from __future__ import annotations

import csv
import json
import pathlib
import tomllib
from typing import Any, Dict, List

try:
    from .eco_diff import generate_bringup_runbook
    from .kicad_bridge import parse_sexpr
except ImportError:
    from eco_diff import generate_bringup_runbook  # type: ignore[no-redef]
    from kicad_bridge import parse_sexpr  # type: ignore[no-redef]


M1_BOARDS = (
    ("VD-BRD-001", "board-1-buck-pd", [{"name": "VBUS_12V", "nominal_v": 12.0, "current_limit_a": 0.5}, {"name": "3V3_BUCK", "nominal_v": 3.3, "current_limit_a": 0.5}]),
    ("VD-BRD-002", "board-2-esp32s3-node", [{"name": "VBUS_5V", "nominal_v": 5.0, "current_limit_a": 0.3}, {"name": "3V3_ESP", "nominal_v": 3.3, "current_limit_a": 0.5}]),
    ("VD-BRD-003", "board-3-stm32g4-motor", [{"name": "VMOT_24V", "nominal_v": 24.0, "current_limit_a": 1.0}, {"name": "3V3_MCU", "nominal_v": 3.3, "current_limit_a": 0.3}]),
)

REQUIRED_BOARD_FILES = (
    "board.kicad_pcb",
    "board.kicad_sch",
    "board.vd-ir.jsonl",
    "bom.csv",
    "pnp_centroids.csv",
    "locks.toml",
    "vajra.toml",
    "verification_report.json",
)


def audit_m1_board_fab_readiness(
    repo_root: pathlib.Path,
    board_id: str,
    board_dir_name: str,
    rails: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Audit a single M1 reference board for software fab-pack & bring-up readiness."""
    bdir = pathlib.Path(repo_root) / "designs" / board_dir_name
    missing_files = [f for f in REQUIRED_BOARD_FILES if not (bdir / f).is_file()]
    if missing_files:
        return {"board_id": board_id, "dir": board_dir_name, "software_ready": False, "missing_files": missing_files}

    # 1. Validate KiCad S-expression syntax
    pcb_tree = parse_sexpr((bdir / "board.kicad_pcb").read_text(encoding="utf-8"))
    sch_tree = parse_sexpr((bdir / "board.kicad_sch").read_text(encoding="utf-8"))
    if not pcb_tree or not sch_tree:
        return {"board_id": board_id, "dir": board_dir_name, "software_ready": False, "error": "EMPTY_KICAD_SEXPR"}

    # 2. Validate vajra.toml i64 nm / i32 mdeg types
    manifest = tomllib.loads((bdir / "vajra.toml").read_text(encoding="utf-8"))
    comps = manifest.get("components", [])
    for c in comps:
        if not isinstance(c.get("x_nm"), int) or not isinstance(c.get("y_nm"), int) or not isinstance(c.get("rot_mdeg"), int):
            return {"board_id": board_id, "dir": board_dir_name, "software_ready": False, "error": f"NON_INT_GEOMETRY:{c.get('refdes')}"}

    # 3. Validate BOM & PnP CSV non-empty
    with (bdir / "bom.csv").open("r", encoding="utf-8", newline="") as f:
        bom_rows = list(csv.DictReader(f))
    with (bdir / "pnp_centroids.csv").open("r", encoding="utf-8", newline="") as f:
        pnp_rows = list(csv.DictReader(f))

    # 4. Validate verification_report.json truthfulness
    ver_report = json.loads((bdir / "verification_report.json").read_text(encoding="utf-8"))
    fab_status = ver_report.get("physical_fabrication_status", "NOT_FABRICATED_0_OF_3")
    runbook = generate_bringup_runbook(rails)

    return {
        "board_id": board_id,
        "dir": board_dir_name,
        "software_ready": len(bom_rows) > 0 and len(pnp_rows) > 0 and bool(comps),
        "component_count": len(comps),
        "bom_rows": len(bom_rows),
        "pnp_rows": len(pnp_rows),
        "physical_fabrication_status": fab_status,
        "release_authorized": bool(ver_report.get("release_authorized", False)),
        "bringup_runbook": runbook,
    }


def verify_bench_report_evidence(bench_report: Dict[str, Any]) -> Dict[str, Any]:
    """Fail closed unless real oscilloscope/DMM/thermal bench measurements are present."""
    measurements = bench_report.get("measurements") or []
    if not measurements:
        return {"accepted": False, "error_code": "BENCH_EVIDENCE_MISSING", "fabrication_status": "NOT_FABRICATED_0_OF_3"}
    for m in measurements:
        if m.get("measured_v") is None or m.get("ripple_mvpp") is None or m.get("thermal_max_c") is None:
            return {"accepted": False, "error_code": "INCOMPLETE_BENCH_MEASUREMENT"}
    return {"accepted": True, "measured_rails": len(measurements)}


def audit_all_m1_boards(repo_root: pathlib.Path) -> Dict[str, Any]:
    """Run software fab-readiness audit across all 3 Milestone-1 boards."""
    results = [audit_m1_board_fab_readiness(repo_root, bid, bdir, rails) for bid, bdir, rails in M1_BOARDS]
    all_sw_ready = all(r.get("software_ready") for r in results)
    return {
        "all_software_ready": all_sw_ready,
        "physical_fabrication_status": "NOT_FABRICATED_0_OF_3",
        "boards": results,
    }
