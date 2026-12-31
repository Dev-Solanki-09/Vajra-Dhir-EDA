use std::collections::BTreeMap;
use vd_ir::model::*;
use vd_pcb_diff::*;

#[allow(clippy::too_many_arguments)]
fn make_comp_ex(
    refdes: &str,
    val: &str,
    fp: &str,
    x: Nm,
    y: Nm,
    rot_mdeg: i32,
    side: &str,
    w_nm: Nm,
    h_nm: Nm,
    deleted: bool,
) -> HardwareEntity {
    HardwareEntity::Component {
        meta: HardwareEntityMeta {
            id: uuid::Uuid::now_v7().to_string(),
            board_id: "board-deep".into(),
            lock: LockGuard {
                locked: false,
                provenance: Provenance::Human,
                lock_owner: None,
                lock_reason: None,
            },
            rev_lamport: 1,
            deleted,
        },
        refdes: refdes.into(),
        value_str: val.into(),
        mpn: None,
        package_name: fp.into(),
        footprint_ref: format!("Lib:{fp}"),
        symbol_ref: "Device:R".into(),
        functional_group: "signal".into(),
        x_nm: x,
        y_nm: y,
        rot_mdeg,
        side: side.into(),
        courtyard_w_nm: w_nm,
        courtyard_h_nm: h_nm,
        height_nm: 600_000,
        power_diss_mw: 0.0,
        params: BTreeMap::new(),
        datasheet_citation_id: None,
    }
}

#[test]
fn test_real_courtyard_area_side_flip_and_tombstone_filtering() {
    let rev_a = vec![
        make_comp_ex("R1", "10k", "0603", 0, 0, 0, "top", 2_000_000, 1_200_000, false),
        make_comp_ex("R_DEAD", "1k", "0402", 5_000_000, 0, 0, "top", 1_000_000, 1_000_000, true),
        make_comp_ex("C_KEEP", "100n", "0603", 10_000_000, 0, 0, "top", 2_000_000, 1_000_000, false),
    ];
    let rev_b = vec![
        // R1 flipped top -> bottom at identical coords
        make_comp_ex("R1", "10k", "0603", 0, 0, 0, "bottom", 2_000_000, 1_200_000, false),
        // C_KEEP unchanged
        make_comp_ex("C_KEEP", "100n", "0603", 10_000_000, 0, 0, "top", 2_000_000, 1_000_000, false),
        // U1 added on top: 4mm x 3mm = 12_000_000_000_000 nm^2
        make_comp_ex("U1", "MCU", "QFN", 20_000_000, 20_000_000, 90_000, "top", 4_000_000, 3_000_000, false),
        // Tombstoned addition must be ignored
        make_comp_ex("GHOST", "0R", "0402", 0, 0, 0, "top", 1_000_000, 1_000_000, true),
    ];

    let rep = PcbDiffEngine::compute_diff("A", &rev_a, "B", &rev_b);
    assert!(rep.component_changes.iter().any(|c| {
        c.refdes == "R1"
            && matches!(
                &c.kind,
                ComponentChangeKind::SideChanged { old_side, new_side }
                if old_side == "top" && new_side == "bottom"
            )
    }));
    assert!(!rep.component_changes.iter().any(|c| c.refdes == "R_DEAD"));
    assert!(!rep.component_changes.iter().any(|c| c.refdes == "GHOST"));
    assert!(!rep.component_changes.iter().any(|c| c.refdes == "C_KEEP"));

    let f_cu = rep.layer_summaries.iter().find(|l| l.layer_name == "F.Cu").expect("F.Cu summary");
    let b_cu = rep.layer_summaries.iter().find(|l| l.layer_name == "B.Cu").expect("B.Cu summary");
    assert_eq!(f_cu.unchanged_features_count, 1);
    assert_eq!(f_cu.added_features_count, 1);
    assert_eq!(f_cu.removed_features_count, 1);
    // F.Cu delta: +12e12 (U1) - 2.4e12 (R1 flipped out) = +9.6e12 nm^2
    assert_eq!(f_cu.net_area_change_nm2, 9_600_000_000_000);
    // B.Cu delta: +2.4e12 nm^2 (R1 flipped in)
    assert_eq!(b_cu.added_features_count, 1);
    assert_eq!(b_cu.net_area_change_nm2, 2_400_000_000_000);
}

#[test]
fn test_trace_layer_swap_and_exact_diagonal_area_delta() {
    // Trace t1 swaps F.Cu -> B.Cu with IDENTICAL geometry (3-4-5 triangle -> 5mm len * 0.2mm width = 1e12 nm^2)
    let rev_a = vec![
        ("t1".into(), "F.Cu".into(), 0, 0, 3_000_000, 4_000_000, 200_000),
    ];
    let rev_b = vec![
        ("t1".into(), "B.Cu".into(), 0, 0, 3_000_000, 4_000_000, 200_000),
    ];
    let rep = PcbDiffEngine::compute_trace_and_layer_diff("r1", &rev_a, "r2", &rev_b);
    assert_eq!(rep.component_changes.len(), 1);
    assert!(matches!(
        &rep.component_changes[0].kind,
        ComponentChangeKind::SideChanged { old_side, new_side }
        if old_side == "F.Cu" && new_side == "B.Cu"
    ));

    let f_cu = rep.layer_summaries.iter().find(|l| l.layer_name == "F.Cu").expect("F.Cu");
    let b_cu = rep.layer_summaries.iter().find(|l| l.layer_name == "B.Cu").expect("B.Cu");
    assert_eq!(f_cu.removed_features_count, 1);
    assert_eq!(f_cu.unchanged_features_count, 0);
    assert_eq!(f_cu.net_area_change_nm2, -1_000_000_000_000);
    assert_eq!(b_cu.added_features_count, 1);
    assert_eq!(b_cu.net_area_change_nm2, 1_000_000_000_000);
}

#[test]
fn test_svg_xml_escaping_and_overflow_indicator() {
    let rev_a = vec![];
    let rev_b: Vec<HardwareEntity> = (0..15)
        .map(|i| {
            make_comp_ex(
                &format!("R{i}<x>"),
                "10k&\"'",
                "0603",
                i * 1_000_000,
                0,
                0,
                "top",
                1_000_000,
                1_000_000,
                false,
            )
        })
        .collect();
    let rep = PcbDiffEngine::compute_diff("<script>", &rev_a, "B&\"'C", &rev_b);
    assert!(!rep.svg_diff_markup.contains("<script>"));
    assert!(rep.svg_diff_markup.contains("&lt;script&gt;"));
    assert!(rep.svg_diff_markup.contains("B&amp;&quot;&apos;C"));
    assert!(rep.svg_diff_markup.contains("R0&lt;x&gt;"));
    assert!(rep.svg_diff_markup.contains("... and 5 more changes"));
}

#[test]
fn test_unchanged_revision_zero_delta() {
    let comps = vec![make_comp_ex("U1", "MCU", "QFP", 10_000_000, 10_000_000, 0, "top", 5_000_000, 5_000_000, false)];
    let rep = PcbDiffEngine::compute_diff("v1", &comps, "v1", &comps);
    assert!(rep.component_changes.is_empty());
    assert_eq!(rep.layer_summaries[0].net_area_change_nm2, 0);
    assert_eq!(rep.layer_summaries[0].unchanged_features_count, 1);
}
