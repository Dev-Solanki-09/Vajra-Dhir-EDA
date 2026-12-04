use vd_placer::{
    verify_placement_legality, KeepoutZone, PlacerComponent, PlacerConfig, PlacerNet, PlacerPin,
    SimulatedAnnealingPlacer, ViolationKind,
};

#[test]
fn test_placer_respects_locked_components() {
    let placer = SimulatedAnnealingPlacer::new(PlacerConfig {
        steps_per_temp: 20,
        cooling_rate: 0.90,
        ..Default::default()
    });

    let locked_x = 10_000_000;
    let locked_y = 10_000_000;

    let mut components = vec![
        PlacerComponent::rect("comp-locked", "U1", locked_x, locked_y, 10_000_000, 10_000_000, 0, 100.0, true),
        PlacerComponent::rect("comp-free", "R1", 80_000_000, 70_000_000, 2_000_000, 1_000_000, 0, 5.0, false),
    ];

    let nets = vec![PlacerNet {
        id: "net-sig".into(),
        pins: vec![
            PlacerPin { comp_id: "comp-locked".into(), offset_x_nm: 0, offset_y_nm: 0 },
            PlacerPin { comp_id: "comp-free".into(), offset_x_nm: 0, offset_y_nm: 0 },
        ],
        weight: 1.0,
    }];

    let metrics = placer.place(&mut components, &nets, &[]);
    assert_eq!(components[0].x_nm, locked_x);
    assert_eq!(components[0].y_nm, locked_y);
    assert!(metrics.is_legal, "Expected legal placement: {:?}", metrics.violations);
    assert!(metrics.final_cost <= metrics.initial_cost);
    let final_dist = (components[1].x_nm - locked_x).abs() + (components[1].y_nm - locked_y).abs();
    let initial_dist = (80_000_000 - locked_x).abs() + (70_000_000 - locked_y).abs();
    assert!(final_dist < initial_dist);
}

#[test]
fn test_placer_resolves_overlapping_components() {
    let placer = SimulatedAnnealingPlacer::new(PlacerConfig {
        steps_per_temp: 50,
        cooling_rate: 0.90,
        beta_overlap: 200.0,
        ..Default::default()
    });

    let mut components = vec![
        PlacerComponent::rect("c1", "R1", 50_000_000, 40_000_000, 4_000_000, 4_000_000, 0, 0.0, false),
        PlacerComponent::rect("c2", "R2", 50_000_000, 40_000_000, 4_000_000, 4_000_000, 0, 0.0, false),
    ];

    let metrics = placer.place(&mut components, &[], &[]);
    assert_eq!(metrics.overlap_count, 0, "Placer should resolve overlap");
    assert!(metrics.is_legal);
}

#[test]
fn test_placer_w_cong_increases_congested_cost() {
    let base_components = vec![
        PlacerComponent::rect("u1", "U1", 20_000_000, 20_000_000, 4_000_000, 4_000_000, 0, 0.0, false),
        PlacerComponent::rect("u2", "U2", 26_000_000, 20_000_000, 4_000_000, 4_000_000, 0, 0.0, false),
    ];
    let nets: Vec<PlacerNet> = (0..4)
        .map(|i| PlacerNet {
            id: format!("n-{i}"),
            pins: vec![
                PlacerPin { comp_id: "u1".into(), offset_x_nm: 0, offset_y_nm: 0 },
                PlacerPin { comp_id: "u2".into(), offset_x_nm: 0, offset_y_nm: 0 },
            ],
            weight: 1.0,
        })
        .collect();

    let placer_zero = SimulatedAnnealingPlacer::new(PlacerConfig { w_cong: 0.0, ..Default::default() });
    let placer_cong = SimulatedAnnealingPlacer::new(PlacerConfig { w_cong: 10.0, ..Default::default() });

    let cost_zero = placer_zero.evaluate_cost(&base_components, &nets, &[]);
    let cost_cong = placer_cong.evaluate_cost(&base_components, &nets, &[]);
    assert!(cost_cong > cost_zero);
}

#[test]
fn test_45deg_rotation_polygonal_courtyard_and_hard_legality_rejection() {
    let cfg = PlacerConfig::default();

    // Two 45-deg rotated slender bars placed within unrotated bounding distance MUST still detect SAT overlap
    let c1 = PlacerComponent::rect("rot1", "U1", 50_000_000, 40_000_000, 12_000_000, 2_000_000, 45_000, 0.0, true);
    let mut c2 = PlacerComponent::rect("rot2", "U2", 52_000_000, 42_000_000, 12_000_000, 2_000_000, 45_000, 0.0, true);
    // Polygonal L-shaped / wedge courtyard for c3
    let mut poly_c = PlacerComponent::rect("poly3", "J1", 10_000_000, 10_000_000, 4_000_000, 4_000_000, 0, 0.0, false);
    poly_c.courtyard_polygon_nm = vec![[-3_000_000, -2_000_000], [3_000_000, -2_000_000], [0, 4_000_000]];

    let keepouts = vec![KeepoutZone {
        min_x_nm: 8_000_000,
        min_y_nm: 8_000_000,
        max_x_nm: 12_000_000,
        max_y_nm: 12_000_000,
    }];

    // Both locked overlapping components MUST fail hard legality verification
    let err = verify_placement_legality(&[c1.clone(), c2.clone(), poly_c.clone()], &keepouts, &cfg, None).unwrap_err();
    assert!(err.iter().any(|v| v.kind == ViolationKind::ComponentOverlap));
    assert!(err.iter().any(|v| v.kind == ViolationKind::KeepoutIntersection));

    // Unlocking c2 and placing with keepout legalizer resolves collisions
    c2.locked = false;
    let placer = SimulatedAnnealingPlacer::new(PlacerConfig { steps_per_temp: 20, cooling_rate: 0.90, ..Default::default() });
    let metrics = placer.place(&mut [c1, c2, poly_c], &[], &keepouts);
    assert!(metrics.is_legal, "Expected legal placement after SAT legalization: {:?}", metrics.violations);
}
