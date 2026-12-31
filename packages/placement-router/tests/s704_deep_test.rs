//! Strict adversarial high-speed detailing tests (`S7.04`):
//! skew matching w/ `pad_to_die` + `10.94 ps` via delay, backdrill stub resonance,
//! `10°` glass-weave rotation, `lambda_g / 20` RF fence pitch, and 2D roughness Z0.

use vd_placer::high_speed::{
    audit_backdrill_stub_nm, audit_rf_fence_pitch_nm, check_skew_matching_ps,
    glass_weave_angle_safe, roughness_corrected_z0_ohm, SignalPathTiming, DEFAULT_VIA_DELAY_PS,
    MAX_BACKDRILL_STUB_NM, MIN_WEAVE_ANGLE_MDEG,
};

#[test]
fn s704_skew_backdrill_weave_and_rf_fence_strict() {
    // 1. Skew matching: 1 extra via adds 10.94 ps -> MUST fail 2.0 ps budget
    let a = SignalPathTiming {
        trace_len_nm: 40_000_000,
        pad_to_die_um: 500,
        via_count: 1,
        ps_per_mm: 6.5,
        via_delay_ps: DEFAULT_VIA_DELAY_PS,
    };
    let b = SignalPathTiming {
        via_count: 2,
        ..a
    };
    let bad_skew = check_skew_matching_ps(&a, &b, 2.0).expect("valid timing inputs");
    assert!(!bad_skew.passed);
    assert!((bad_skew.skew_ps - DEFAULT_VIA_DELAY_PS).abs() < 1e-9);

    // Equalizing trace length by 10.94 / 6.5 = 1.683 mm passes strictly
    let a_matched = SignalPathTiming {
        trace_len_nm: 41_683_077,
        ..a
    };
    let ok_skew = check_skew_matching_ps(&a_matched, &b, 2.0).expect("valid timing inputs");
    assert!(ok_skew.passed);
    assert!(ok_skew.skew_ps < 0.05);

    // 2. Backdrill stub <= 0.30 mm gives ~122 GHz quarter-wave resonance in FR-4 (er=4.2)
    let ok_bd = audit_backdrill_stub_nm(MAX_BACKDRILL_STUB_NM, MAX_BACKDRILL_STUB_NM, 4.2)
        .expect("valid backdrill");
    assert!(ok_bd.passed);
    assert!(ok_bd.quarter_wave_res_ghz > 118.0 && ok_bd.quarter_wave_res_ghz < 126.0);

    let bad_bd = audit_backdrill_stub_nm(MAX_BACKDRILL_STUB_NM + 1, MAX_BACKDRILL_STUB_NM, 4.2)
        .expect("valid backdrill");
    assert!(!bad_bd.passed);

    // 3. Glass-weave 10 deg safety (including negative angles)
    assert!(!glass_weave_angle_safe(0, MIN_WEAVE_ANGLE_MDEG));
    assert!(!glass_weave_angle_safe(89_999, MIN_WEAVE_ANGLE_MDEG));
    assert!(!glass_weave_angle_safe(-9_999, MIN_WEAVE_ANGLE_MDEG));
    assert!(glass_weave_angle_safe(10_000, MIN_WEAVE_ANGLE_MDEG));
    assert!(glass_weave_angle_safe(45_000, MIN_WEAVE_ANGLE_MDEG));

    // 4. RF fence pitch @ 2.45 GHz, er_eff=3.3 -> lambda/20 ≈ 3.367 mm
    let (ok_fence, max_pitch) = audit_rf_fence_pitch_nm(3_000_000, 2.45e9, 3.3).expect("valid fence");
    assert!(ok_fence);
    assert!(max_pitch > 3_300_000 && max_pitch < 3_400_000);
    let (bad_fence, _) = audit_rf_fence_pitch_nm(max_pitch + 1, 2.45e9, 3.3).expect("valid fence");
    assert!(!bad_fence);
}

#[test]
fn s704_2d_roughness_z0_correction_and_fail_closed() {
    // Zero roughness gives exact K_r = 1.0 and zero shift
    let smooth = roughness_corrected_z0_ohm(50.0, 0.0, 10e9).expect("valid smooth");
    assert!((smooth.hammerstad_factor - 1.0).abs() < 1e-12);
    assert!((smooth.z0_rough_ohm - 50.0).abs() < 1e-12);
    assert!(smooth.skin_depth_um > 0.6 && smooth.skin_depth_um < 0.72); // ~0.66 um in Cu @ 10 GHz

    // Standard RTF foil (Rq = 2.0 um) @ 10 GHz increases K_r substantially and stays in [1, 2]
    let rough = roughness_corrected_z0_ohm(50.0, 2.0, 10e9).expect("valid rough");
    assert!(rough.hammerstad_factor > 1.5 && rough.hammerstad_factor <= 2.0);
    assert!(rough.z0_rough_ohm > 50.5 && rough.z0_rough_ohm < 52.0);

    // Higher frequency shrinks skin depth -> higher roughness factor at fixed Rq=0.5 um
    let low_f = roughness_corrected_z0_ohm(50.0, 0.5, 1e9).expect("1GHz");
    let high_f = roughness_corrected_z0_ohm(50.0, 0.5, 25e9).expect("25GHz");
    assert!(high_f.skin_depth_um < low_f.skin_depth_um);
    assert!(high_f.hammerstad_factor > low_f.hammerstad_factor);

    // Invalid inputs fail closed
    assert!(roughness_corrected_z0_ohm(0.0, 1.0, 10e9).is_err());
    assert!(roughness_corrected_z0_ohm(50.0, -0.1, 10e9).is_err());
    assert!(roughness_corrected_z0_ohm(50.0, 1.0, 0.0).is_err());
    assert!(roughness_corrected_z0_ohm(f64::NAN, 1.0, 10e9).is_err());
}
