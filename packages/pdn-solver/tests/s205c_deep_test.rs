use vd_pdn_solver::{
    arrhenius_life_hours, audit_steinberg_bga_hz, effective_mlcc_cap_f, pdn_ac_impedance_ohm,
    DecouplingCap, MlccDielectric, ReliabilityError,
};

#[test]
fn mlcc_dc_bias_raises_ac_pdn_impedance_and_blocks_overvoltage() -> Result<(), ReliabilityError> {
    let x5r = DecouplingCap {
        nominal_cap_f: 10e-6,
        esr_ohm: 0.005,
        esl_h: 0.5e-9,
        rated_v: 6.3,
        dc_bias_v: 5.0,
        dielectric: MlccDielectric::X5r,
    };
    let c0g = DecouplingCap {
        nominal_cap_f: 100e-9,
        esr_ohm: 0.01,
        esl_h: 0.4e-9,
        rated_v: 50.0,
        dc_bias_v: 24.0,
        dielectric: MlccDielectric::C0g,
    };

    // C0G suffers zero DC-bias drop; X5R at 5V / 6.3V collapses substantially.
    assert!((effective_mlcc_cap_f(&c0g)? - 100e-9).abs() < 1e-18);
    let x5r_eff = effective_mlcc_cap_f(&x5r)?;
    assert!(x5r_eff < 4.0e-6, "expected severe X5R DC-bias collapse, got {x5r_eff}");

    // At 50 kHz (capacitive region), DC-bias collapse causes |Z_PDN| to spike significantly!
    let z_ideal = pdn_ac_impedance_ohm(&[x5r], 50e3, false)?;
    let z_biased = pdn_ac_impedance_ohm(&[x5r], 50e3, true)?;
    assert!(z_biased > z_ideal * 2.0, "expected >2x impedance spike: {z_ideal} -> {z_biased}");

    // Over-voltage bias MUST fail closed with OverVoltage error.
    let mut ov = x5r;
    ov.dc_bias_v = 6.4;
    assert!(matches!(
        effective_mlcc_cap_f(&ov),
        Err(ReliabilityError::OverVoltage { .. })
    ));
    assert!(pdn_ac_impedance_ohm(&[], 50e3, true).is_err());
    assert!(pdn_ac_impedance_ohm(&[x5r], 0.0, true).is_err());
    Ok(())
}

#[test]
fn arrhenius_10c_halving_rule_at_45c_vs_55c() -> Result<(), ReliabilityError> {
    let life_105 = arrhenius_life_hours(2000.0, 105.0, 105.0)?;
    let life_45 = arrhenius_life_hours(2000.0, 105.0, 45.0)?;
    let life_55 = arrhenius_life_hours(2000.0, 105.0, 55.0)?;
    assert!((life_105 - 2000.0).abs() < 1e-6);
    // Raising tropical ambient from 45 C -> 55 C MUST halve capacitor life exactly!
    assert!((life_45 / life_55 - 2.0).abs() < 1e-6);
    assert!(arrhenius_life_hours(0.0, 105.0, 55.0).is_err());
    Ok(())
}

#[test]
fn steinberg_bga_rejects_sub_290hz_resonance_and_bad_dims() -> Result<(), ReliabilityError> {
    let fail = audit_steinberg_bga_hz(240.0, 290.0, 100.0, 1.6, 15.0, 1.75)?;
    assert!(!fail.passed);
    assert!(fail.max_allowable_deflection_mm > 0.0);

    let pass = audit_steinberg_bga_hz(290.0, 290.0, 100.0, 1.6, 15.0, 1.75)?;
    assert!(pass.passed);

    assert!(audit_steinberg_bga_hz(300.0, 290.0, 0.0, 1.6, 15.0, 1.75).is_err());
    assert!(audit_steinberg_bga_hz(-1.0, 290.0, 100.0, 1.6, 15.0, 1.75).is_err());
    Ok(())
}
