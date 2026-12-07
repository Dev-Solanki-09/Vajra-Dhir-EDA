"""Phase 12 (M-ACT-26) M1 Fab-Readiness & Bench-Capture verification."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
DAEMON_SRC = ROOT / "packages" / "vd-daemon" / "src"
if str(DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(DAEMON_SRC))

from m1_fab_readiness import audit_all_m1_boards, verify_bench_report_evidence  # noqa: E402


def test_m1_boards_software_fab_readiness_and_truthful_status(tmp_path: pathlib.Path) -> None:
    if (ROOT / "designs" / "board-1-buck-pd").is_dir():
        res = audit_all_m1_boards(ROOT)
        assert res["all_software_ready"] is True
        assert res["physical_fabrication_status"] == "NOT_FABRICATED_0_OF_3"
        assert len(res["boards"]) == 3
        for b in res["boards"]:
            assert b["software_ready"] is True
            assert b["component_count"] > 0
            assert b["bom_rows"] > 0
            assert b["pnp_rows"] > 0
            assert b["physical_fabrication_status"] == "NOT_FABRICATED_0_OF_3"
            assert b["release_authorized"] is False
            assert b["bringup_runbook"]["rail_count"] == 2
    else:
        res = audit_all_m1_boards(tmp_path)
        assert res["physical_fabrication_status"] == "NOT_FABRICATED_0_OF_3"
        assert res["all_software_ready"] is False


def test_bench_report_evidence_fails_closed_without_measurements() -> None:
    empty = verify_bench_report_evidence({"board_id": "VD-BRD-001", "measurements": []})
    assert empty["accepted"] is False
    assert empty["error_code"] == "BENCH_EVIDENCE_MISSING"

    incomplete = verify_bench_report_evidence(
        {"board_id": "VD-BRD-001", "measurements": [{"rail": "3V3_BUCK", "measured_v": 3.31}]}
    )
    assert incomplete["accepted"] is False
    assert incomplete["error_code"] == "INCOMPLETE_BENCH_MEASUREMENT"

    complete = verify_bench_report_evidence(
        {
            "board_id": "VD-BRD-001",
            "measurements": [{"rail": "3V3_BUCK", "measured_v": 3.31, "ripple_mvpp": 18.5, "thermal_max_c": 46.2}],
        }
    )
    assert complete["accepted"] is True
    assert complete["measured_rails"] == 1
