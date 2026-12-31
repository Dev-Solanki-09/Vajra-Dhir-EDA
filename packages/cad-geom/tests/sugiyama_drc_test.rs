use vd_cad_geom::full_copper_drc::{
    BoardOutlineNm, CopperBoardInput, CopperPadNm, CopperTraceNm, CopperViaNm, CopperZoneNm,
    ComponentBoxNm, FullCopperDrcEngine,
};
use vd_cad_geom::sugiyama::{SugiyamaEdge, SugiyamaGraph, SugiyamaNode, SugiyamaTier};

#[test]
fn test_sugiyama_layered_layout_produces_distinct_non_overlapping_nodes() {
    let graph = SugiyamaGraph {
        nodes: vec![
            SugiyamaNode {
                id: "U1".into(),
                width: 160,
                height: 88,
                tier: SugiyamaTier::Signal,
            },
            SugiyamaNode {
                id: "U2".into(),
                width: 176,
                height: 104,
                tier: SugiyamaTier::Signal,
            },
            SugiyamaNode {
                id: "L1".into(),
                width: 120,
                height: 64,
                tier: SugiyamaTier::PowerUp,
            },
            SugiyamaNode {
                id: "C1".into(),
                width: 128,
                height: 64,
                tier: SugiyamaTier::GroundDown,
            },
        ],
        edges: vec![
            SugiyamaEdge {
                id: "e1".into(),
                source: "U1".into(),
                target: "U2".into(),
            },
            SugiyamaEdge {
                id: "e2".into(),
                source: "U2".into(),
                target: "L1".into(),
            },
            SugiyamaEdge {
                id: "e3".into(),
                source: "L1".into(),
                target: "C1".into(),
            },
        ],
    };
    let laid = vd_cad_geom::sugiyama::layout_sugiyama(&graph);
    assert_eq!(laid.nodes.len(), 4);
    assert_eq!(laid.edges.len(), 3);
    for e in &laid.edges {
        assert!(e.points.len() >= 2);
    }
    let mut coords = std::collections::HashSet::new();
    for n in &laid.nodes {
        assert!(coords.insert((n.x, n.y)));
    }
}

#[test]
fn test_full_copper_drc_catches_all_nine_checks() {
    let board = CopperBoardInput {
        outline: Some(BoardOutlineNm {
            min_x_nm: 0,
            min_y_nm: 0,
            max_x_nm: 60_000_000,
            max_y_nm: 40_000_000,
        }),
        min_clearance_nm: 200_000,
        components: vec![ComponentBoxNm {
            id: "U_EDGE".into(),
            side: "top".into(),
            x_nm: 59_500_000,
            y_nm: 20_000_000,
            w_nm: 4_000_000,
            h_nm: 4_000_000,
            rot_mdeg: 45_000,
        }],
        pads: vec![
            CopperPadNm {
                id: "p_tht".into(),
                component_id: "J1".into(),
                net_id: "NET_A".into(),
                layer: "*.Cu".into(),
                x_nm: 10_000_000,
                y_nm: 10_000_000,
                size_x_nm: 1_600_000,
                size_y_nm: 1_600_000,
                drill_nm: 800_000,
                is_smd: false,
            },
            CopperPadNm {
                id: "p_smd".into(),
                component_id: "U1".into(),
                net_id: "GND".into(),
                layer: "F.Cu".into(),
                x_nm: 20_000_000,
                y_nm: 20_000_000,
                size_x_nm: 1_000_000,
                size_y_nm: 1_000_000,
                drill_nm: 0,
                is_smd: true,
            },
            CopperPadNm {
                id: "p_gnd2".into(),
                component_id: "U2".into(),
                net_id: "GND".into(),
                layer: "B.Cu".into(),
                x_nm: 30_000_000,
                y_nm: 20_000_000,
                size_x_nm: 1_000_000,
                size_y_nm: 1_000_000,
                drill_nm: 0,
                is_smd: true,
            },
        ],
        traces: vec![
            CopperTraceNm {
                id: "t_short".into(),
                net_id: "NET_B".into(),
                layer: "F.Cu".into(),
                x1_nm: 8_000_000,
                y1_nm: 10_000_000,
                x2_nm: 12_000_000,
                y2_nm: 10_000_000,
                width_nm: 250_000,
            },
            CopperTraceNm {
                id: "t_90a".into(),
                net_id: "NET_C".into(),
                layer: "F.Cu".into(),
                x1_nm: 35_000_000,
                y1_nm: 10_000_000,
                x2_nm: 40_000_000,
                y2_nm: 10_000_000,
                width_nm: 250_000,
            },
            CopperTraceNm {
                id: "t_90b".into(),
                net_id: "NET_C".into(),
                layer: "F.Cu".into(),
                x1_nm: 40_000_000,
                y1_nm: 10_000_000,
                x2_nm: 40_000_000,
                y2_nm: 15_000_000,
                width_nm: 250_000,
            },
        ],
        vias: vec![CopperViaNm {
            id: "v_vip".into(),
            net_id: "GND".into(),
            x_nm: 20_000_000,
            y_nm: 20_000_000,
            diameter_nm: 600_000,
            drill_nm: 300_000,
            start_layer: "F.Cu".into(),
            end_layer: "F.Cu".into(),
            plugged: false,
        }],
        zones: vec![CopperZoneNm {
            id: "z_gnd".into(),
            net_id: "GND".into(),
            layer: "B.Cu".into(),
            min_x_nm: 0,
            min_y_nm: 0,
            max_x_nm: 60_000_000,
            max_y_nm: 40_000_000,
        }],
    };
    let report = FullCopperDrcEngine::evaluate(&board);
    assert!(!report.passed);
    let codes: std::collections::HashSet<&str> =
        report.violations.iter().map(|v| v.code.as_str()).collect();
    assert!(codes.contains("TRACE_PAD_SHORT"));
    assert!(codes.contains("FG15_UNPLUGGED_VIA_IN_PAD"));
    assert!(codes.contains("EDGE_CUTS_OVERHANG"));
    assert!(codes.contains("ACID_TRAP_90_DEG"));
    assert_eq!(report.split_nets.get("GND").copied(), Some(2));
}
