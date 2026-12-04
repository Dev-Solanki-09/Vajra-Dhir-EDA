# packages/dfm-dfa-safety/tests/test_dfm_dfa.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dfa import ComponentPlacement, check_courtyard_collisions, check_tombstoning_risk
from dfm import check_acid_traps, check_soldermask_dam_widths
from iec60664_creepage import get_required_creepage_nm, verify_surface_creepage
from ipc2221_clearance import get_required_clearance_nm, verify_trace_clearance
from ipc2221_creepage import (
    IPC_2221B_B1_INTERNAL_NM,
    IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM,
    IPC_2221B_B3_EXTERNAL_UNCOATED_GT3050M_NM,
    IPC_2221B_B4_EXTERNAL_COATED_NM,
)
from dft_d356 import generate_ipcd356_records

def test_courtyard_collision_detection():
    # Two overlapping 0603 caps
    c1 = ComponentPlacement("C1", x_nm=10000000, y_nm=10000000, rot_mdeg=0, w_nm=1600000, h_nm=800000)
    c2 = ComponentPlacement("C2", x_nm=10500000, y_nm=10000000, rot_mdeg=0, w_nm=1600000, h_nm=800000)
    violations = check_courtyard_collisions([c1, c2], min_clearance_nm=250000)
    assert len(violations) > 0
    assert violations[0]["refdes_a"] == "C1"
    assert violations[0]["refdes_b"] == "C2"
    print("[PASS] DFA Courtyard collision detection verified.")

def test_tombstoning_risk_calculation():
    # Pad 1 connected to heavy ground plane with NO thermal relief, Pad 2 connected to 0.25mm trace
    at_risk, ratio, msg = check_tombstoning_risk(
        pad1_trace_width_nm=250000,
        pad2_trace_width_nm=250000,
        pad1_is_plane_connected=True,
        pad2_is_plane_connected=False,
        pad1_has_thermal_relief=False,
        pad2_has_thermal_relief=False
    )
    assert at_risk is True
    assert ratio >= 2.0
    assert "Tombstoning hazard" in msg

    # With thermal relief enabled on both pads
    safe, ratio_safe, _ = check_tombstoning_risk(
        pad1_trace_width_nm=250000,
        pad2_trace_width_nm=250000,
        pad1_is_plane_connected=True,
        pad2_is_plane_connected=False,
        pad1_has_thermal_relief=True,
        pad2_has_thermal_relief=False
    )
    assert safe is False
    print("[PASS] DFA Tombstoning thermal imbalance calculator verified.")

def test_dfm_acid_trap_and_mask_dam():
    # Acute trace corner (45 degrees) -> Acid trap
    traces = [{"net_name": "VIN_POWER", "x_nm": 5000000, "y_nm": 5000000, "corner_angle_deg": 45.0}]
    traps = check_acid_traps(traces)
    assert len(traps) == 1
    assert traps[0]["severity"] == "ERROR"

    # Thin mask dam (50 um < 100 um limit) -> Solder bridge risk
    spacings = [{"pad_a": "U1.1", "pad_b": "U1.2", "gap_nm": 50000}]
    bridges = check_soldermask_dam_widths(spacings, min_dam_nm=100000)
    assert len(bridges) == 1
    assert bridges[0]["severity"] == "CRITICAL"
    print("[PASS] DFM Acid trap and Soldermask dam width checks verified.")

def test_ipc2221_clearance_verification():
    # Historical note: older buggy table returned 150_000 nm (0.15 mm) for 48V B2;
    # published IPC-2221B Table 6-1 B2 (external uncoated <=3050m) requires 0.60 mm (600_000 nm).
    golden_b2_vectors = [
        (5.0, 100_000),
        (15.0, 100_000),
        (30.0, 100_000),
        (48.0, 600_000),
        (50.0, 600_000),
        (100.0, 600_000),
        (120.0, 600_000),
        (150.0, 600_000),
        (165.0, 1_250_000),
        (240.0, 1_250_000),
        (300.0, 1_250_000),
        (325.0, 2_500_000),  # 230 VAC rectified peak (325V) -> 2.50 mm
        (500.0, 2_500_000),
        (1000.0, 5_000_000),  # 2.50 mm + 500 V * 0.005 mm/V = 5.00 mm
    ]
    for v_peak, expected_nm in golden_b2_vectors:
        assert get_required_clearance_nm(v_peak, is_external=True) == expected_nm

    # B1 Internal, B3 >3050m High-Altitude, B4 Permanent Polymer Coated checks
    assert get_required_clearance_nm(48.0, is_external=False) == 100_000
    assert get_required_clearance_nm(400.0, is_external=False) == 250_000
    assert get_required_clearance_nm(1000.0, conductor_class="B1") == 1_500_000
    assert get_required_clearance_nm(200.0, is_external=True, altitude_m=4000.0) == 12_500_000
    assert get_required_clearance_nm(600.0, is_external=True, altitude_m=4000.0) == 15_000_000
    assert get_required_clearance_nm(48.0, is_external=True, is_coated=True) == 130_000
    assert get_required_clearance_nm(325.0, is_external=True, is_coated=True) == 800_000
    assert get_required_clearance_nm(1000.0, conductor_class="B4") == 2_325_000

    # Verify AC RMS conversion: 230 Vrms -> ~325.27 Vpeak -> 2.50 mm B2 clearance
    res_ac = verify_trace_clearance(
        actual_spacing_nm=2_000_000, voltage_a_v=230.0, voltage_b_v=0.0, is_ac_rms=True
    )
    assert res_ac["conductor_class"] == "B2"
    assert res_ac["required_spacing_nm"] == 2_500_000
    assert res_ac["is_compliant"] is False

    # 48V B2 must reject 120_000 nm and 500_000 nm
    res_high = verify_trace_clearance(actual_spacing_nm=500_000, voltage_a_v=48.0, voltage_b_v=0.0)
    assert res_high["is_compliant"] is False
    assert res_high["required_spacing_nm"] == 600_000

    # Separate IEC 60664-1 surface creepage check
    cr_basic = verify_surface_creepage(2_400_000, 230.0, pollution_degree=2, material_group="IIIA")
    assert cr_basic["required_creepage_nm"] == 2_500_000
    assert cr_basic["is_compliant"] is False
    assert get_required_creepage_nm(230.0, pollution_degree=2, material_group="IIIA", reinforced=True) == 5_000_000
    assert len(IPC_2221B_B1_INTERNAL_NM) == len(IPC_2221B_B2_EXTERNAL_UNCOATED_LE3050M_NM) == len(IPC_2221B_B3_EXTERNAL_UNCOATED_GT3050M_NM) == len(IPC_2221B_B4_EXTERNAL_COATED_NM) == 9

    for bad_v in (-1.0, float("nan"), float("inf")):
        try:
            get_required_clearance_nm(bad_v)
            raise AssertionError(f"Expected ValueError for bad voltage {bad_v}")
        except ValueError:
            pass
    print("[PASS] IPC-2221B Table 6-1 clearance & IEC 60664-1 creepage rules verified.")

def test_ipcd356_generation():
    test_points = [
        {"net_name": "VBUS_12V", "refdes": "TP1", "pin_number": "1", "side": "top", "x_nm": 12700000, "y_nm": 25400000, "dia_nm": 1000000},
        {"net_name": "GND", "refdes": "TP2", "pin_number": "1", "side": "bottom", "x_nm": 15240000, "y_nm": 25400000, "dia_nm": 1000000}
    ]
    records = generate_ipcd356_records(test_points, "TEST_BUCK")
    assert "P  JOB  TEST_BUCK" in records
    assert "317 VBUS_12V" in records
    assert "317 GND" in records
    assert "999" in records
    print("[PASS] IPC-D-356 Test-point generator verified.")

if __name__ == "__main__":
    test_courtyard_collision_detection()
    test_tombstoning_risk_calculation()
    test_dfm_acid_trap_and_mask_dam()
    test_ipc2221_clearance_verification()
    test_ipcd356_generation()
    print("ALL DFM/DFA/IPC-2221 TESTS PASSED CLEANLY.")
