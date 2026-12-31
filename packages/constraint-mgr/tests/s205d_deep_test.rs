use vd_constraint_mgr::{ConstraintEvaluator, NetClassRule, RoutedNetSample};

fn usb_hs_rule() -> NetClassRule {
    NetClassRule {
        name: "USB_HS".to_string(),
        min_width_nm: 150_000,
        min_clearance_nm: 150_000,
        diff_pair_gap_nm: Some(150_000),
        target_zdiff_ohm: Some(90.0),
        max_skew_nm: Some(250_000),
        min_length_nm: Some(10_000_000),
        max_length_nm: Some(50_000_000),
    }
}

#[test]
fn test_exact_delay_and_boundary_thresholds() {
    let rules = vec![usb_hs_rule()];

    // Exact lower/upper boundaries must pass
    let exact_pass = vec![
        RoutedNetSample {
            name: "USB_EXACT_MIN".to_string(),
            netclass: "USB_HS".to_string(),
            width_nm: 150_000,
            clearance_nm: 150_000,
            p_length_nm: 10_000_000,
            n_length_nm: Some(10_250_000), // exact max_skew = 250_000 nm
            er_eff: 3.8,
        },
        RoutedNetSample {
            name: "USB_EXACT_MAX".to_string(),
            netclass: "USB_HS".to_string(),
            width_nm: 150_000,
            clearance_nm: 150_000,
            p_length_nm: 50_000_000,
            n_length_nm: Some(49_750_000),
            er_eff: 3.8,
        },
    ];
    let ok = ConstraintEvaluator::evaluate(&rules, &exact_pass);
    assert!(ok.passed, "expected exact bounds to pass: {:?}", ok.violations);
    assert_eq!(ok.checked_nets, 2);
    // 10 mm * sqrt(3.8) / 0.299792458 mm/ps = 65.0238 ps -> rounded 65.02 ps
    let expected_delay = ((10.0 * 3.8_f64.sqrt() / 0.299792458) * 100.0).round() / 100.0;
    assert!((ok.metrics[0].propagation_delay_ps - expected_delay).abs() < 1e-9);
    assert_eq!(ok.metrics[0].skew_nm, 250_000);

    // Off-by-1 nm must fail every threshold
    let off_by_one = vec![RoutedNetSample {
        name: "USB_OFF_BY_1NM".to_string(),
        netclass: "USB_HS".to_string(),
        width_nm: 149_999,
        clearance_nm: 149_999,
        p_length_nm: 10_000_000,
        n_length_nm: Some(9_999_999), // violates MIN_ROUTED_LENGTH_N
        er_eff: 3.8,
    }];
    let bad = ConstraintEvaluator::evaluate(&rules, &off_by_one);
    assert!(!bad.passed);
    let rule_names: Vec<&str> = bad.violations.iter().map(|v| v.rule.as_str()).collect();
    assert!(rule_names.contains(&"MIN_TRACE_WIDTH"));
    assert!(rule_names.contains(&"MIN_CLEARANCE"));
    assert!(rule_names.contains(&"MIN_ROUTED_LENGTH_N"));

    // N leg over max_length while P leg is inside bounds must fail
    let n_too_long = vec![RoutedNetSample {
        name: "USB_N_LONG".to_string(),
        netclass: "USB_HS".to_string(),
        width_nm: 160_000,
        clearance_nm: 160_000,
        p_length_nm: 49_900_000,
        n_length_nm: Some(50_000_001),
        er_eff: 3.8,
    }];
    let bad_n = ConstraintEvaluator::evaluate(&rules, &n_too_long);
    assert!(!bad_n.passed);
    assert!(bad_n.violations.iter().any(|v| v.rule == "MAX_ROUTED_LENGTH_N"));
    assert!(!bad_n.violations.iter().any(|v| v.rule == "MAX_ROUTED_LENGTH"));
}

#[test]
fn test_adversarial_invalid_inputs_and_overflow_safety() {
    let rules = vec![usb_hs_rule()];

    for bad_er in [0.0, -3.5, f64::NAN, f64::INFINITY] {
        let rep = ConstraintEvaluator::evaluate(
            &rules,
            &[RoutedNetSample {
                name: "BAD_ER".to_string(),
                netclass: "USB_HS".to_string(),
                width_nm: 180_000,
                clearance_nm: 180_000,
                p_length_nm: 20_000_000,
                n_length_nm: None,
                er_eff: bad_er,
            }],
        );
        assert!(!rep.passed, "bad er_eff={bad_er} must fail closed");
        assert!(rep.violations.iter().any(|v| v.rule == "INVALID_ER_EFF"));
        assert_eq!(rep.metrics[0].propagation_delay_ps, 0.0);
    }

    // Negative / zero geometry and unknown netclass
    let bad_geom = ConstraintEvaluator::evaluate(
        &rules,
        &[RoutedNetSample {
            name: "BAD_GEOM".to_string(),
            netclass: "NO_SUCH_CLASS".to_string(),
            width_nm: 0,
            clearance_nm: -1,
            p_length_nm: i64::MAX,
            n_length_nm: Some(i64::MIN),
            er_eff: 3.8,
        }],
    );
    assert!(!bad_geom.passed);
    assert!(bad_geom.violations.iter().any(|v| v.rule == "INVALID_NET_GEOMETRY"));
    assert!(bad_geom.violations.iter().any(|v| v.rule == "UNKNOWN_NETCLASS"));
    assert_eq!(bad_geom.metrics[0].skew_nm, i64::MAX);
}

#[test]
fn test_pair_synthesis_geometry_and_rejections() {
    let rule = usb_hs_rule();
    let traj = ConstraintEvaluator::synthesize_pair_from_rule(&[[0, 0], [20_000_000, 0]], &rule)
        .expect("valid guide path should synthesize pair");
    let sep = (traj.p_trace_points[0][1] - traj.n_trace_points[0][1]).abs();
    assert_eq!(sep, rule.min_width_nm + rule.diff_pair_gap_nm.unwrap_or(0));
    assert_eq!(traj.p_length_nm, 20_000_000);
    assert_eq!(traj.n_length_nm, 20_000_000);
    assert_eq!(traj.skew_diff_nm, 0);

    // Degenerate guide path
    assert!(ConstraintEvaluator::synthesize_pair_from_rule(&[[0, 0]], &rule).is_none());

    // Invalid rule dimensions
    let mut bad = rule.clone();
    bad.min_width_nm = 0;
    assert!(ConstraintEvaluator::synthesize_pair_from_rule(&[[0, 0], [10_000_000, 0]], &bad).is_none());
    let mut bad_z = rule;
    bad_z.target_zdiff_ohm = Some(f64::NAN);
    assert!(ConstraintEvaluator::synthesize_pair_from_rule(&[[0, 0], [10_000_000, 0]], &bad_z).is_none());
}
