use std::collections::BTreeMap;
use vd_cad_geom::{
    altitude_multiplier_x100, audit_flex_bend_radius, audit_pre_emc_return_path,
    compare_ipc_d356_netlist, evaluate_isolation, ipc7351_courtyard_nm, CtiGroup, DensityLevel,
    FlexMode, InsulationClass, IsolationRequest, PollutionDegree,
};

#[test]
fn altitude_5000m_scales_3mm_to_4_44mm_and_rejects_narrow_slot() {
    assert_eq!(altitude_multiplier_x100(2000), 100);
    assert_eq!(altitude_multiplier_x100(5000), 148);

    // Narrow 0.8 mm slot in PD2 MUST NOT be credited (minimum effective width is 1.0 mm).
    let narrow_slot = IsolationRequest {
        working_vrms: 264,
        base_clearance_nm: 3_000_000,
        pollution_degree: PollutionDegree::Pd2,
        cti_group: CtiGroup::IIIa,
        insulation: InsulationClass::Reinforced,
        altitude_m: 5000,
        measured_clearance_nm: 4_500_000,
        measured_direct_creepage_nm: 3_200_000,
        slot_width_nm: 800_000,
        slot_detour_creepage_nm: 9_000_000, // exceeds 8.88 mm reinforced creepage requirement
        via_wall_to_wall_nm: Some(600_000),
        min_caf_pitch_nm: Some(500_000),
    };
    let r1 = evaluate_isolation(&narrow_slot);
    assert_eq!(r1.required_clearance_nm, 4_440_000);
    assert_eq!(r1.required_creepage_nm, 8_880_000);
    assert!(!r1.slot_credited);
    assert!(!r1.passed);
    assert!(r1.reasons.iter().any(|s| s.starts_with("CREEPAGE_FAIL")));

    // Widening slot to 1.2 mm credits the 9.0 mm detour creepage and passes.
    let mut wide_slot = narrow_slot;
    wide_slot.slot_width_nm = 1_200_000;
    let r2 = evaluate_isolation(&wide_slot);
    assert!(r2.slot_credited);
    assert_eq!(r2.effective_creepage_nm, 9_000_000);
    assert!(r2.passed);
    assert!(r2.clause.contains("IEC 60664-1"));
}

#[test]
fn caf_risk_and_low_clearance_fail_closed() {
    let req = IsolationRequest {
        working_vrms: 264,
        base_clearance_nm: 3_000_000,
        pollution_degree: PollutionDegree::Pd3,
        cti_group: CtiGroup::I,
        insulation: InsulationClass::Basic,
        altitude_m: 5000,
        measured_clearance_nm: 4_439_999, // 1 nm below 4.44 mm!
        measured_direct_creepage_nm: 5_000_000,
        slot_width_nm: 0,
        slot_detour_creepage_nm: 0,
        via_wall_to_wall_nm: Some(300_000),
        min_caf_pitch_nm: Some(500_000),
    };
    let r = evaluate_isolation(&req);
    assert!(!r.passed);
    assert!(r.caf_risk);
    assert!(r.reasons.iter().any(|s| s.starts_with("CLEARANCE_FAIL")));
    assert!(r.reasons.iter().any(|s| s.starts_with("CAF_RISK")));
}

#[test]
fn flex_bend_and_pre_emc_and_ipc7351_edge_cases() {
    assert!(audit_flex_bend_radius(200_000, 1_999_999, FlexMode::StaticSingleLayer).is_err());
    assert!(audit_flex_bend_radius(200_000, 2_000_000, FlexMode::StaticSingleLayer).is_ok());
    assert!(audit_flex_bend_radius(200_000, 3_999_999, FlexMode::Dynamic).is_err());

    let hits = audit_pre_emc_return_path(
        ((0, 0), (10_000_000, 0)),
        ((5_000_000, -2_000_000), (5_000_000, 2_000_000)),
        &[(0, 0), (3_000_000, 0)],
        1_500_000,
    );
    assert_eq!(hits.len(), 2);
    assert!(hits[0].starts_with("SPLIT_PLANE_CROSSING"));
    assert!(hits[1].starts_with("STITCH_VIA_GAP_TOO_WIDE"));

    assert_eq!(
        ipc7351_courtyard_nm(2_010_000, 1_250_000, DensityLevel::Nominal),
        (2_550_000, 1_750_000)
    );
}

#[test]
fn ipc_d356_catches_gerber_only_short_open_and_missing_pin() {
    let mut cad = BTreeMap::new();
    cad.insert(("U1".into(), "1".into()), "3V3".into());
    cad.insert(("U1".into(), "2".into()), "GND".into());
    cad.insert(("R1".into(), "1".into()), "SIG".into());
    cad.insert(("R1".into(), "2".into()), "SIG".into());
    cad.insert(("C1".into(), "1".into()), "AUX".into());

    let mut gbr = BTreeMap::new();
    // Gerber-only short: 3V3 and GND merged into GBR_SHORT
    gbr.insert(("U1".into(), "1".into()), "GBR_SHORT".into());
    gbr.insert(("U1".into(), "2".into()), "GBR_SHORT".into());
    // Gerber-only open: SIG split into two Gerber nets
    gbr.insert(("R1".into(), "1".into()), "GBR_SIG_A".into());
    gbr.insert(("R1".into(), "2".into()), "GBR_SIG_B".into());
    // C1.1 intentionally omitted -> missing pin

    let report = compare_ipc_d356_netlist(&cad, &gbr);
    assert!(!report.passed);
    assert_eq!(report.gerber_shorts, vec![("3V3".into(), "GND".into())]);
    assert_eq!(report.gerber_opens, vec!["SIG".to_string()]);
    assert_eq!(report.missing_pins, vec![("C1".into(), "1".into())]);

    // Clean matching netlist passes.
    let ok = compare_ipc_d356_netlist(&cad, &cad);
    assert!(ok.passed);
}
