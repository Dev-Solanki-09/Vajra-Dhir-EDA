use std::collections::BTreeMap;
use vd_types::{canonical_semantic_hash, CanonicalEntity, EntityId, ErrorCode, Mdeg, Nm, PointNm};

fn make_component(uuid: &str, x_nm: i64, y_nm: i64, ui_selected: &str) -> CanonicalEntity {
    let mut coords_nm = BTreeMap::new();
    coords_nm.insert("x_nm".to_string(), x_nm);
    coords_nm.insert("y_nm".to_string(), y_nm);
    let mut attrs = BTreeMap::new();
    attrs.insert("refdes".to_string(), "U1".to_string());
    attrs.insert("ui_selected".to_string(), ui_selected.to_string());
    CanonicalEntity {
        table: "components".to_string(),
        uuid: uuid.to_string(),
        deleted: false,
        coords_nm,
        attrs,
    }
}

#[test]
fn canonical_hash_quantizes_to_100nm_grid() -> Result<(), serde_json::Error> {
    let a = vec![make_component("0190-a", 12_345_600, -12_345_600, "false")];
    let b = vec![make_component("0190-a", 12_345_640, -12_345_640, "true")];
    let c = vec![make_component("0190-a", 12_345_700, -12_345_600, "false")];

    let ha = canonical_semantic_hash(&a)?;
    let hb = canonical_semantic_hash(&b)?;
    let hc = canonical_semantic_hash(&c)?;

    assert_eq!(ha, hb);
    assert_ne!(ha, hc);
    assert_eq!(ha.len(), 64);
    Ok(())
}

#[test]
fn canonical_hash_ignores_order_and_deleted_rows() -> Result<(), serde_json::Error> {
    let e1 = make_component("0190-1", 1_000_000, 2_000_000, "0");
    let e2 = make_component("0190-2", 3_000_000, 4_000_000, "0");
    let mut deleted = make_component("0190-del", 9_999_900, 0, "0");
    deleted.deleted = true;

    let h1 = canonical_semantic_hash(&[e1.clone(), e2.clone(), deleted])?;
    let h2 = canonical_semantic_hash(&[e2, e1])?;
    assert_eq!(h1, h2);
    Ok(())
}

#[test]
fn error_code_enum_has_all_23_canonical_codes() {
    assert_eq!(ErrorCode::ALL.len(), 23);
    assert_eq!(ErrorCode::KernelLockViolation.http_status(), 423);
    assert_eq!(ErrorCode::StaleBaseRev.http_status(), 409);
    assert_eq!(ErrorCode::InvalidJson.http_status(), 400);
    assert_eq!(ErrorCode::Gate8HumanOnly.http_status(), 403);
}

#[test]
fn i128_geometry_and_mdeg_do_not_overflow() {
    let p1 = PointNm::new(0, 0);
    let p2 = PointNm::new(1_000_000_000_000, 0);
    assert_eq!(p1.dist_sq_i128(p2), 1_000_000_000_000_000_000_000_000_i128);
    assert_eq!(Nm::from_mm(10), Some(Nm(10_000_000)));
    assert_eq!(Mdeg::from_mdeg(-90_000).get(), 270_000);
    assert_eq!(Mdeg::from_deg(450).get(), 90_000);
    let id = EntityId::new_v7();
    assert_eq!(id.as_uuid().get_version_num(), 7);
}
