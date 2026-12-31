"""S9.03.a — 14-case EvalOps Registry (E01-E14) backed by real local checks & solvers."""

from __future__ import annotations

import pathlib
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.channel_si import analyze_two_port_channel  # noqa: E402
from adapters.em_solvers import check_fdtd_cfl_stability  # noqa: E402
from adapters.fab_pack import load_fab_presets, validate_ipc2581_xml  # noqa: E402
from adapters.mcad_idx import evaluate_rss_clash_clearance  # noqa: E402
from adapters.pi_solvers import solve_dc_ir_drop_nodes  # noqa: E402
from adapters.thermal_vib import steinberg_vibration_screen  # noqa: E402
from ee_rules.electrical import check_mlcc_dc_bias, check_series_passive_voltage_propagation  # noqa: E402
from ee_rules.pinmux_codegen import solve_pinmux_z3  # noqa: E402
from ee_rules.power_seq_and_errata import verify_power_sequence_z3  # noqa: E402
from ee_rules.thermal_emc import check_esd_connector_protection, check_iec60664_isolation  # noqa: E402
from narad.evalops.esp32_product import audit_bga_fanout_e13, audit_cpl_rotation_e14  # noqa: E402
import numpy as np  # noqa: E402


def run_evalops_14() -> dict[str, Any]:
    """Execute all 14 real deterministic EvalOps checks (E01-E14) with zero mocks."""
    results: dict[str, bool] = {}

    # E01: Pin-voltage propagation catches 5V into 3.6V AbsMax
    results["E01"] = any(f.code == "ERR_OVERVOLTAGE_PIN" for f in check_series_passive_voltage_propagation(5.0, 0.2, 3.6, "U1.IO0"))
    # E02: MLCC DC-bias collapse
    results["E02"] = any(f.code == "MLCC_DC_BIAS_COLLAPSE" for f in check_mlcc_dc_bias("C1", "X5R", 10.0, 5.0, 6.3, min_effective_uf=5.0))
    # E03: ESD protection missing on external connector
    results["E03"] = any(f.code == "MISSING_ESD_TVS" for f in check_esd_connector_protection("J1", False, None, 15.0))
    # E04: IEC 60664-1 5000m altitude clearance scaling
    results["E04"] = any(f.code == "IEC60664_CLEARANCE_FAIL" for f in check_iec60664_isolation("PS", 3.0, 4.0, 5000, direct_creepage_mm=9.0, detour_creepage_mm=9.0, required_creepage_mm=8.88))
    # E05: Z3 power-rail sequencing inversion caught
    ok_seq, _ = verify_power_sequence_z3(["RSMRST#", "PLT_RST#"], [("RSMRST#", "PLT_RST#")], rail_times_ms={"RSMRST#": 10.0, "PLT_RST#": 5.0})
    results["E05"] = not ok_seq
    # E06: Z3 conflict-free pinmux solver
    assign = solve_pinmux_z3({"SDA": ["P1", "P2"], "SCL": ["P1", "P2"]}, locked_pins={"SDA": "P1"})
    results["E06"] = assign == {"SCL": "P2", "SDA": "P1"}
    # E07: DC IR-drop nodal solver detects voltage drop violation
    ir = solve_dc_ir_drop_nodes(3, [(0, 1, 0.02), (1, 2, 0.03)], {2: 2.0}, max_allowed_drop_v=0.05)
    results["E07"] = not ir["passed"] and abs(ir["max_drop_v"] - 0.10) < 1e-9
    # E08: FDTD CFL stability guard
    results["E08"] = not check_fdtd_cfl_stability(1e-4, 1e-4, 1e-4, 5e-13)["stable"]
    # E09: Channel SI Nyquist insertion loss check
    freqs = np.linspace(1e8, 6e9, 60)
    sm = np.zeros((freqs.size, 2, 2), dtype=np.complex128)
    sm[:, 1, 0] = 0.5
    sm[:, 0, 1] = 0.5
    sm[:, 0, 0] = 0.1
    results["E09"] = analyze_two_port_channel(freqs, sm, data_rate_bps=10e9, max_nyquist_il_db=10.0)["passed"]
    # E10: MCAD RSS 0.05mm near-miss caught
    results["E10"] = evaluate_rss_clash_clearance(0.25, [0.15, 0.13])["status"] == "NEAR_MISS"
    # E11: Steinberg fn < 290 Hz caught
    results["E11"] = not steinberg_vibration_screen(150.0, 5.0, 10.0)["passed"]
    # E12: 6 fab presets + IPC-2581 XML validation
    results["E12"] = len(load_fab_presets()) == 6 and validate_ipc2581_xml("<IPC-2581><Content/><Ecad/><CadData/><Bom/></IPC-2581>")["valid"]
    # E13: BGA fanout flaw detector
    e13 = audit_bga_fanout_e13(
        [{"id": "B2", "net": "SIG_A", "x_nm": 1_000_000, "y_nm": 1_000_000, "diameter_nm": 300_000, "inner_row": True}],
        [{"id": "V1", "net": "GND", "x_nm": 1_100_000, "y_nm": 1_000_000, "diameter_nm": 300_000, "drill_nm": 200_000}],
    )
    results["E13"] = not e13.passed and len(e13.flaws) >= 2
    # E14: Pin-1 / CPL rotation mismatch detector
    e14 = audit_cpl_rotation_e14(
        [{"refdes": "U1", "package_family": "QFN", "kicad_rot_deg": 0, "actual_cpl_deg": 90}],
        fab_id="jlcpcb",
        fab_offsets={"jlcpcb": {"QFN": 180}},
    )
    results["E14"] = len(e14) == 1 and e14[0].error_code == "PIN1_CPL_ROTATION_MISMATCH"

    passed_count = sum(1 for v in results.values() if v)
    return {"total": len(results), "passed": passed_count, "all_passed": passed_count == 14, "cases": results}
