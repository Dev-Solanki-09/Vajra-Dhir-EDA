use std::collections::BTreeMap;
use vd_ir::model::*;
use vd_merge::{classify_hw_bump, ConflictKind, HwChangeFlags, HwMergeDriver, HwSemVer};

#[allow(clippy::too_many_arguments)]
fn comp(
    id: &str,
    board_id: &str,
    side: &str,
    x_nm: i64,
    y_nm: i64,
    w_nm: i64,
    h_nm: i64,
    rot_mdeg: i32,
    locked: bool,
    prov: Provenance,
) -> HardwareEntity {
    HardwareEntity::Component {
        meta: HardwareEntityMeta {
            id: id.into(),
            board_id: board_id.into(),
            lock: LockGuard {
                locked,
                provenance: prov,
                lock_owner: if locked { Some("human:lead".into()) } else { None },
                lock_reason: None,
            },
            rev_lamport: 1,
            deleted: false,
        },
        refdes: id.into(),
        value_str: "10k".into(),
        mpn: None,
        package_name: "0402".into(),
        footprint_ref: "R_0402".into(),
        symbol_ref: "Device:R".into(),
        functional_group: "grp".into(),
        x_nm,
        y_nm,
        rot_mdeg,
        side: side.into(),
        courtyard_w_nm: w_nm,
        courtyard_h_nm: h_nm,
        height_nm: 400_000,
        power_diss_mw: 1.0,
        params: BTreeMap::new(),
        datasheet_citation_id: None,
    }
}

#[test]
fn unnormalized_rotation_and_odd_nm_courtyard_are_exact() -> Result<(), vd_merge::MergeError> {
    // Component A: 4mm x 1mm rotated -90 deg -> effective 1mm x 4mm
    // Component B: 1mm x 1mm at (0, 2mm) -> overlaps vertically (2.0mm < 2.5mm)!
    let a = comp("A", "b1", "top", 0, 0, 4_000_000, 1_000_000, -90_000, false, Provenance::Human);
    let b = comp("B", "b1", "top", 0, 2_000_000, 1_000_000, 1_000_000, 0, false, Provenance::Human);
    let res = HwMergeDriver::merge_3way(&[], std::slice::from_ref(&a), &[b])?;
    assert!(
        res.conflicts.iter().any(|c| c.kind == ConflictKind::SpatialCourtyardCollision),
        "expected collision after -90 deg courtyard swap"
    );

    // Opposite side ('bottom') at identical XY MUST NOT collide!
    let b_bot = comp("B", "b1", "bottom", 0, 0, 4_000_000, 4_000_000, 450_000, false, Provenance::Human);
    assert!(HwMergeDriver::merge_3way(&[], std::slice::from_ref(&a), &[b_bot])?.is_clean());

    // Different board_id MUST NOT collide!
    let b_other_board = comp("B", "b2", "top", 0, 0, 4_000_000, 4_000_000, 0, false, Provenance::Human);
    assert!(HwMergeDriver::merge_3way(&[], &[a], &[b_other_board])?.is_clean());

    // Odd-nanometer precision: w1=1_000_001, w2=1_000_001 -> exact sum=2_000_002 -> touching at dx=1_000_001
    // At dx=1_000_000 -> OVERLAP; at dx=1_000_001 -> CLEAN (no truncation bug!)
    let o1 = comp("O1", "b1", "top", 0, 0, 1_000_001, 1_000_000, 0, false, Provenance::Human);
    let o2_hit = comp("O2", "b1", "top", 1_000_000, 0, 1_000_001, 1_000_000, 0, false, Provenance::Human);
    let o2_ok = comp("O2", "b1", "top", 1_000_001, 0, 1_000_001, 1_000_000, 0, false, Provenance::Human);
    assert!(!HwMergeDriver::merge_3way(&[], std::slice::from_ref(&o1), &[o2_hit])?.is_clean());
    assert!(HwMergeDriver::merge_3way(&[], &[o1], &[o2_ok])?.is_clean());
    Ok(())
}

#[test]
fn human_locked_modify_beats_delete_and_unlocked_conflicts() -> Result<(), vd_merge::MergeError> {
    let base = comp("U1", "b1", "top", 0, 0, 1_000_000, 1_000_000, 0, false, Provenance::Agent);
    let ours_locked = comp("U1", "b1", "top", 5_000_000, 0, 1_000_000, 1_000_000, 0, true, Provenance::Human);
    let res_locked = HwMergeDriver::merge_3way(std::slice::from_ref(&base), std::slice::from_ref(&ours_locked), &[])?;
    assert!(res_locked.is_clean());
    assert_eq!(res_locked.merged_entities.len(), 1);

    let ours_unlocked = comp("U1", "b1", "top", 5_000_000, 0, 1_000_000, 1_000_000, 0, false, Provenance::Agent);
    let res_conflict = HwMergeDriver::merge_3way(&[base], &[ours_unlocked], &[])?;
    assert_eq!(res_conflict.conflicts.len(), 1);
    assert_eq!(res_conflict.conflicts[0].kind, ConflictKind::DeleteModifyConflict);
    Ok(())
}

#[test]
fn permutation_invariance_and_hw_semver_bump_rules() -> Result<(), vd_merge::MergeError> {
    let a = comp("A", "b1", "top", 0, 0, 1_000_000, 1_000_000, 0, false, Provenance::Human);
    let b = comp("B", "b1", "top", 10_000_000, 0, 1_000_000, 1_000_000, 0, false, Provenance::Human);
    let c = comp("C", "b1", "top", 20_000_000, 0, 1_000_000, 1_000_000, 0, false, Provenance::Human);
    let r1 = HwMergeDriver::merge_3way(&[], &[a.clone(), b.clone()], std::slice::from_ref(&c))?;
    let r2 = HwMergeDriver::merge_3way(&[], &[b, a], &[c])?;
    assert_eq!(r1.merged_entities, r2.merged_entities);
    assert_eq!(r1.conflicts, r2.conflicts);

    let v = HwSemVer::new(1, 2, 3);
    assert_eq!(v.bump(classify_hw_bump(HwChangeFlags::default())).to_string(), "v1.2.3");
    assert_eq!(
        v.bump(classify_hw_bump(HwChangeFlags { docs_or_silkscreen_only: true, ..Default::default() })).to_string(),
        "v1.2.4"
    );
    assert_eq!(
        v.bump(classify_hw_bump(HwChangeFlags { non_breaking_feature_added: true, docs_or_silkscreen_only: true, ..Default::default() })).to_string(),
        "v1.3.0"
    );
    assert_eq!(
        v.bump(classify_hw_bump(HwChangeFlags { copper_or_fab_respin_required: true, non_breaking_feature_added: true, ..Default::default() })).to_string(),
        "v2.0.0"
    );
    Ok(())
}
