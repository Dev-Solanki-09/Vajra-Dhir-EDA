use vd_placer::{
    audit_backdrill_stub_nm, audit_rf_fence_pitch_nm, check_skew_matching_ps,
    glass_weave_angle_safe, total_path_delay_ps, HighSpeedError, SignalPathTiming,
    DEFAULT_VIA_DELAY_PS, MAX_BACKDRILL_STUB_NM, MIN_WEAVE_ANGLE_MDEG,
};

#[test]
fn skew_matching_accounts_for_pad_to_die_and_10_94ps_via_delay() -> Result<(), HighSpeedError> {
    // Two lanes with IDENTICAL planar trace length (20 mm), but lane B has 1 extra via (10.94 ps)
    // and lane A has +500 um longer package pad_to_die (~3.335 ps at 6.67 ps/mm).
    let a = SignalPathTiming {
        trace_len_nm: 20_000_000,
        pad_to_die_um: 500,
        via_count: 0,
        ps_per_mm: 6.67,
        via_delay_ps: DEFAULT_VIA_DELAY_PS,
    };
    let b = SignalPathTiming {
        trace_len_nm: 20_000_000,
        pad_to_die_um: 0,
        via_count: 1,
        ps_per_mm: 6.67,
        via_delay_ps: DEFAULT_VIA_DELAY_PS,
    };
    let da = total_path_delay_ps(&a)?;
    let db = total_path_delay_ps(&b)?;
    assert!((da - 136.735).abs() < 1e-6);
    assert!((db - 144.340).abs() < 1e-6);

    let fail = check_skew_matching_ps(&a, &b, 2.0)?;
    assert!(!fail.passed);
    assert!((fail.skew_ps - 7.605).abs() < 1e-6);

    // Adding 1.14 mm to lane A brings skew within +-2.0 ps!
    let mut a_tuned = a;
    a_tuned.trace_len_nm = 21_140_000;
    let pass = check_skew_matching_ps(&a_tuned, &b, 2.0)?;
    assert!(pass.passed, "expected tuned skew <= 2.0 ps, got {}", pass.skew_ps);

    // Negative trace / invalid er MUST fail closed.
    let mut bad = a;
    bad.trace_len_nm = -1;
    assert!(total_path_delay_ps(&bad).is_err());
    Ok(())
}

#[test]
fn backdrill_stub_0_30mm_matches_121_9ghz_resonance_in_fr4() -> Result<(), HighSpeedError> {
    let ok = audit_backdrill_stub_nm(300_000, MAX_BACKDRILL_STUB_NM, 4.2)?;
    assert!(ok.passed);
    assert!(
        (ok.quarter_wave_res_ghz - 121.9).abs() < 0.2,
        "expected ~121.9 GHz, got {}",
        ok.quarter_wave_res_ghz
    );

    let too_long = audit_backdrill_stub_nm(300_001, MAX_BACKDRILL_STUB_NM, 4.2)?;
    assert!(!too_long.passed);

    let zero_stub = audit_backdrill_stub_nm(0, MAX_BACKDRILL_STUB_NM, 4.2)?;
    assert!(zero_stub.passed && zero_stub.quarter_wave_res_ghz.is_infinite());

    assert!(audit_backdrill_stub_nm(100_000, MAX_BACKDRILL_STUB_NM, 0.9).is_err());
    assert!(audit_backdrill_stub_nm(-10, MAX_BACKDRILL_STUB_NM, 4.2).is_err());
    Ok(())
}

#[test]
fn glass_weave_angle_and_rf_fence_lambda_over_20() -> Result<(), HighSpeedError> {
    // 0, 5, 85, 90, -5 deg fail 10 deg weave rule; 10, 45, 80, -10 deg pass!
    for bad in [0, 5_000, 85_000, 90_000, -5_000, 185_000] {
        assert!(!glass_weave_angle_safe(bad, MIN_WEAVE_ANGLE_MDEG), "should reject {bad} mdeg");
    }
    for good in [10_000, 45_000, 80_000, -10_000, 100_000] {
        assert!(glass_weave_angle_safe(good, MIN_WEAVE_ANGLE_MDEG), "should accept {good} mdeg");
    }

    // 2.4 GHz on er_eff=3.5: lambda_g = 299792458 / (2.4e9 * sqrt(3.5)) = 66.768 mm -> /20 = 3.338 mm
    let (ok, max_pitch) = audit_rf_fence_pitch_nm(3_000_000, 2.4e9, 3.5)?;
    assert!(ok);
    assert!((3_300_000..=3_400_000).contains(&max_pitch));

    let (fail, _) = audit_rf_fence_pitch_nm(3_500_000, 2.4e9, 3.5)?;
    assert!(!fail);

    assert!(audit_rf_fence_pitch_nm(1_000_000, 0.0, 3.5).is_err());
    assert!(audit_rf_fence_pitch_nm(1_000_000, 2.4e9, 0.5).is_err());
    assert!(audit_rf_fence_pitch_nm(-1, 2.4e9, 3.5).is_err());
    Ok(())
}
