use std::collections::BTreeMap;
use vd_bom_analytics::{
    AssemblyVariant, BomLineItem, BomRiskAnalyzer, FeederFeeType, LifecycleState,
};

#[allow(clippy::too_many_arguments)]
fn item(
    refdes: &str,
    mpn: &str,
    feeder: FeederFeeType,
    stock: u32,
    price: f64,
    lifecycle: LifecycleState,
    qty: u32,
    alts: Vec<&str>,
) -> BomLineItem {
    BomLineItem {
        refdes: refdes.to_string(),
        mpn: mpn.to_string(),
        package: "0603".to_string(),
        feeder_fee_type: feeder,
        stock_qty: stock,
        unit_price_usd: price,
        lifecycle,
        qty,
        alternate_mpns: alts.into_iter().map(String::from).collect(),
    }
}

#[test]
fn test_exact_cost_feeder_dedup_and_variant_override() {
    let items = vec![
        item("U1", "EXT-A", FeederFeeType::Extended, 100, 1.25, LifecycleState::Active, 1, vec!["ALT1"]),
        item("U2", "EXT-A", FeederFeeType::Extended, 100, 1.25, LifecycleState::Active, 1, vec!["ALT1"]),
        item("R1", "EXT-B", FeederFeeType::Extended, 500, 0.05, LifecycleState::Nrnd, 2, vec!["ALT2"]),
        item("C1", "EXT-C", FeederFeeType::Extended, 0, 9.99, LifecycleState::Obsolete, 1, vec![]),
    ];
    let mut overrides = BTreeMap::new();
    overrides.insert("U2".to_string(), "EXT-A-OVERRIDE".to_string());
    let variant = AssemblyVariant {
        name: "REV_B".to_string(),
        dnp_refdes: vec!["C1".to_string()],
        overrides,
    };

    // 10 boards: U1(10*1.25=12.50) + U2(10*1.25=12.50) + R1(20*0.05=1.00) = 26.00
    // Extended unique effective MPNs: EXT-A, EXT-A-OVERRIDE, EXT-B = 3 * $3 = $9.00 (C1 is DNP!)
    // Score: 100 - 10 (NRND on R1) = 90
    let rep = BomRiskAnalyzer::analyze(&items, Some(&variant), 10);
    assert_eq!(rep.variant_name, "REV_B");
    assert_eq!(rep.active_line_count, 3);
    assert_eq!(rep.dnp_excluded_count, 1);
    assert!((rep.total_part_cost_usd - 26.0).abs() < 1e-9);
    assert!((rep.extended_feeder_fees_usd - 9.0).abs() < 1e-9);
    assert_eq!(rep.supply_readiness_score, 90);
    assert!(!rep.risks.iter().any(|r| r.refdes == "C1"));

    // Without override, U1 and U2 share EXT-A -> only 2 unique extended MPNs ($6.00) for active non-DNP
    let rep_no_ov = BomRiskAnalyzer::analyze(&items[..3], None, 10);
    assert_eq!(rep_no_ov.variant_name, "DEFAULT");
    assert!((rep_no_ov.extended_feeder_fees_usd - 6.0).abs() < 1e-9);
}

#[test]
fn test_aggregate_shared_mpn_stock_exhaustion() {
    let items = vec![
        item("R1", "RC0603-10K", FeederFeeType::Basic, 40, 0.01, LifecycleState::Active, 30, vec!["ALT"]),
        item("R2", "RC0603-10K", FeederFeeType::Basic, 40, 0.01, LifecycleState::Active, 30, vec!["ALT"]),
    ];
    let rep = BomRiskAnalyzer::analyze(&items, None, 1);
    // Neither line individually exceeds 40, yet combined demand is 60 > 40!
    assert!(!rep.risks.iter().any(|r| r.kind == "LOW_STOCK"));
    assert!(rep.risks.iter().any(|r| r.kind == "AGGREGATE_LOW_STOCK" && r.mpn == "RC0603-10K"));
    assert_eq!(rep.supply_readiness_score, 80);
}

#[test]
fn test_adversarial_nan_price_overflow_qty_and_zero_boards() {
    let items = vec![
        item("U1", "BAD-NAN", FeederFeeType::Basic, 10, f64::NAN, LifecycleState::Active, 1, vec!["ALT"]),
        item("U2", "BAD-INF", FeederFeeType::Basic, 10, f64::INFINITY, LifecycleState::Active, 1, vec!["ALT"]),
        item("U3", "BAD-NEG", FeederFeeType::Basic, 10, -2.5, LifecycleState::Active, 1, vec!["ALT"]),
        item("U4", "ZERO-QTY", FeederFeeType::Basic, 10, 1.0, LifecycleState::Active, 0, vec!["ALT"]),
    ];
    let rep = BomRiskAnalyzer::analyze(&items, None, 0);
    assert_eq!(rep.board_count, 1);
    assert!(rep.total_part_cost_usd.is_finite());
    assert_eq!(rep.total_part_cost_usd, 0.0);
    assert_eq!(rep.risks.iter().filter(|r| r.kind == "PRICING_INVALID").count(), 3);
    assert!(rep.risks.iter().any(|r| r.kind == "ZERO_QTY_LINE" && r.refdes == "U4"));
    assert_eq!(rep.supply_readiness_score, 65); // 100 - 3*10 - 5

    // Huge qty * board_count overflowing u32 must still trigger LOW_STOCK
    let overflow_items = vec![item("U9", "OVF", FeederFeeType::Basic, 1_000_000, 0.0, LifecycleState::Active, 100_000, vec!["ALT"])];
    let ovf_rep = BomRiskAnalyzer::analyze(&overflow_items, None, 100_000);
    assert!(ovf_rep.risks.iter().any(|r| r.kind == "LOW_STOCK" && r.refdes == "U9"));
}

#[test]
fn test_score_clamps_to_zero_under_compound_risks() {
    let items: Vec<BomLineItem> = (0..5)
        .map(|i| item(&format!("U{i}"), &format!("OBS{i}"), FeederFeeType::Extended, 0, 1.0, LifecycleState::Obsolete, 1, vec![]))
        .collect();
    let rep = BomRiskAnalyzer::analyze(&items, None, 2);
    assert_eq!(rep.supply_readiness_score, 0);
    assert!((rep.extended_feeder_fees_usd - 15.0).abs() < 1e-9);
    assert!((rep.total_part_cost_usd - 10.0).abs() < 1e-9);
}
