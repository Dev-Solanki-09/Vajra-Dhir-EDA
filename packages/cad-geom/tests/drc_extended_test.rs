use vd_cad_geom::{
    audit_copper_balance, audit_mlcc_flex, check_trace_clearance_with_net_ties,
    segments_intersect_i128, BoardEdgeNm, LayerCopperArea, MlccPlacement, NetTieBridge, TraceSegNm,
};

#[test]
fn diagonal_crossing_traces_with_distant_endpoints_caught() {
    let a = TraceSegNm {
        id: "T1".into(),
        net_id: "NET_A".into(),
        layer: "F.Cu".into(),
        x1_nm: 0,
        y1_nm: 0,
        x2_nm: 10_000_000,
        y2_nm: 10_000_000,
        width_nm: 200_000,
    };
    let b = TraceSegNm {
        id: "T2".into(),
        net_id: "NET_B".into(),
        layer: "F.Cu".into(),
        x1_nm: 0,
        y1_nm: 10_000_000,
        x2_nm: 10_000_000,
        y2_nm: 0,
        width_nm: 200_000,
    };
    assert!(segments_intersect_i128(
        (a.x1_nm, a.y1_nm),
        (a.x2_nm, a.y2_nm),
        (b.x1_nm, b.y1_nm),
        (b.x2_nm, b.y2_nm),
    ));

    let hits = check_trace_clearance_with_net_ties(&[a.clone(), b.clone()], &[], 150_000);
    assert_eq!(hits.len(), 1);
    assert_eq!(hits[0].code, "TRACE_SHORT");

    // Clean matching non-net-tie resistor MUST NOT suppress the short.
    let fake_tie = NetTieBridge {
        refdes: "R1".into(),
        net_a: "NET_A".into(),
        net_b: "NET_B".into(),
        is_net_tie: false,
    };
    assert_eq!(
        check_trace_clearance_with_net_ties(&[a.clone(), b.clone()], &[fake_tie], 150_000).len(),
        1
    );

    // Different layer traces crossing at identical XY MUST NOT short.
    let mut other_layer = b.clone();
    other_layer.layer = "B.Cu".into();
    assert!(
        check_trace_clearance_with_net_ties(&[a.clone(), other_layer], &[], 150_000).is_empty()
    );

    // Explicit net-tie suppresses ONLY the bridged net pair.
    let tie = NetTieBridge {
        refdes: "NT1".into(),
        net_a: "NET_A".into(),
        net_b: "NET_B".into(),
        is_net_tie: true,
    };
    let suppressed = check_trace_clearance_with_net_ties(&[a, b], &[tie], 150_000);
    assert!(suppressed.is_empty());
}

#[test]
fn collinear_t_junction_and_huge_i128_crossing_and_zero_area_guard() {
    // Collinear overlapping segments
    assert!(segments_intersect_i128((0, 0), (10, 0), (5, 0), (15, 0)));
    // Disjoint collinear segments
    assert!(!segments_intersect_i128((0, 0), (4, 0), (5, 0), (10, 0)));
    // Endpoint T-junction
    assert!(segments_intersect_i128((0, 0), (10, 0), (5, 0), (5, 8)));
    // Large coordinates that would overflow i64 multiplication
    let big = 1_000_000_000_000_i64;
    assert!(segments_intersect_i128(
        (-big, -big),
        (big, big),
        (-big, big),
        (big, -big)
    ));
    // Zero board area does not divide by zero
    let z = LayerCopperArea {
        layer: "F.Cu".into(),
        copper_area_nm2: 100,
        board_area_nm2: 0,
    };
    assert!(audit_copper_balance(&z, &z, 20.0).is_none());
}

#[test]
fn copper_balance_flags_large_opposing_layer_delta() {
    let top = LayerCopperArea {
        layer: "F.Cu".into(),
        copper_area_nm2: 800,
        board_area_nm2: 1000,
    };
    let bot_bad = LayerCopperArea {
        layer: "B.Cu".into(),
        copper_area_nm2: 400,
        board_area_nm2: 1000,
    };
    let bot_ok = LayerCopperArea {
        layer: "B.Cu".into(),
        copper_area_nm2: 700,
        board_area_nm2: 1000,
    };
    let finding = audit_copper_balance(&top, &bot_bad, 20.0);
    assert!(finding.is_some());
    assert_eq!(finding.map(|f| f.code).as_deref(), Some("COPPER_IMBALANCE"));
    assert!(audit_copper_balance(&top, &bot_ok, 20.0).is_none());
}

#[test]
fn mlcc_flex_escalates_perpendicular_cap_near_board_edge() {
    let edge = BoardEdgeNm {
        min_x_nm: 0,
        min_y_nm: 0,
        max_x_nm: 50_000_000,
        max_y_nm: 40_000_000,
    };
    let cap_perp = MlccPlacement {
        refdes: "C1".into(),
        x_nm: 2_000_000,
        y_nm: 20_000_000,
        body_len_nm: 2_000_000,
        body_wid_nm: 1_250_000,
        rot_mdeg: 0, // horizontal long axis -> perp to left edge
    };
    let cap_par = MlccPlacement {
        refdes: "C2".into(),
        x_nm: 2_000_000,
        y_nm: 20_000_000,
        body_len_nm: 2_000_000,
        body_wid_nm: 1_250_000,
        rot_mdeg: 90_000, // parallel to left edge
    };
    let findings = audit_mlcc_flex(&[cap_perp, cap_par], edge, 3_000_000);
    assert_eq!(findings.len(), 2);
    assert_eq!(findings[0].severity, "error");
    assert_eq!(findings[1].severity, "warning");
}
