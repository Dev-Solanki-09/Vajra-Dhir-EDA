use vd_nine_gates::*;
use vd_symbolic_verifier::{FindingSeverity, FootgunFinding, FootgunKind};

#[test]
fn test_precondition_unmet_fails_closed() {
    let mut pipeline = NineGatePipeline::new("board-uuid-123");
    // Trying to evaluate G2 without G1 passing must fail closed
    let res = pipeline.evaluate_g2("auditor-agent", 0, false, 0);
    assert!(res.is_err());
    match res.unwrap_err() {
        GatePipelineError::PreconditionUnmet { required, target } => {
            assert_eq!(required, GateStage::G1SpecLock);
            assert_eq!(target, GateStage::G2SchematicFormal);
        }
        _ => panic!("Expected PreconditionUnmet error"),
    }
}

#[test]
fn test_g1_fails_when_not_locked_by_human() {
    let mut pipeline = NineGatePipeline::new("board-uuid-123");
    let res = pipeline.evaluate_g1("auditor-agent", false, 50.0, 100.0, 4);
    assert!(res.is_err());
    assert!(!pipeline.is_gate_passed(GateStage::G1SpecLock));
}

#[test]
fn test_g3_fails_when_fatal_footgun_present() {
    let mut pipeline = NineGatePipeline::new("board-uuid-123");
    // Pass G1
    let g1 = pipeline.evaluate_g1("human-architect", true, 45.0, 100.0, 4);
    assert!(g1.is_ok());

    // Pass G2
    let g2 = pipeline.evaluate_g2("auditor-formal", 0, false, 0);
    assert!(g2.is_ok());

    // Evaluate G3 with a fatal inductor saturation footgun
    let footguns = vec![FootgunFinding {
        kind: FootgunKind::Fg02InductorSaturation,
        severity: FindingSeverity::Fatal,
        title: "Inductor Core Saturation".into(),
        affected_entities: vec!["L1".into()],
        explanation: "Peak current 3A > Isat 2A".into(),
        remedy: "Upgrade inductor to 4A Isat".into(),
        mathematical_proof: "3.0A > 2.0A".into(),
    }];

    let g3 = pipeline.evaluate_g3("auditor-physics", &footguns);
    assert!(g3.is_err());
    assert!(!pipeline.is_gate_passed(GateStage::G3PhysicsSanity));

    // Progression to G4 must be blocked
    let g4 = pipeline.evaluate_g4("auditor-placer", 0, 1.2, true);
    assert!(g4.is_err());
}

#[test]
fn test_full_9_gate_progression_clean_pass() {
    let mut pipeline = NineGatePipeline::new("board-uuid-clean");

    // G1
    assert!(pipeline.evaluate_g1("human", true, 25.0, 50.0, 4).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G1SpecLock));

    // G2
    assert!(pipeline.evaluate_g2("auditor-2", 0, false, 0).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G2SchematicFormal));

    // G3 (empty footguns)
    assert!(pipeline.evaluate_g3("auditor-3", &[]).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G3PhysicsSanity));

    // G4
    assert!(pipeline.evaluate_g4("auditor-4", 0, 1.5, true).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G4PlacementSolved));

    // G5
    assert!(pipeline.evaluate_g5("auditor-5", 0, 2.5, 5.0).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G5RoutingComplete));

    // G6
    assert!(pipeline.evaluate_g6("auditor-6", 0, 0, 0).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G6PhysicalDrc));

    // G7
    assert!(pipeline.evaluate_g7("auditor-7", 1.8, 4.5).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G7SignalPowerIntegrity));

    // G8
    assert!(pipeline.evaluate_g8("auditor-8", 8, 8, true).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G8ManufacturingCam));

    // G9
    assert!(pipeline.evaluate_g9("auditor-9", true, true).is_ok());
    assert!(pipeline.is_gate_passed(GateStage::G9BenchHil));

    assert_eq!(pipeline.highest_passed_gate(), Some(GateStage::G9BenchHil));
    assert_eq!(pipeline.all_verdicts().len(), 9);
}

#[test]
fn test_upstream_hash_change_invalidates_downstream_gates() {
    let mut pipeline = NineGatePipeline::new("board-uuid-inval");
    assert!(pipeline.record_upstream_hash("schematic", "sha-sch-v1").is_empty());
    assert!(pipeline.evaluate_g1("human", true, 25.0, 50.0, 4).is_ok());
    assert!(pipeline.evaluate_g2("auditor-2", 0, false, 0).is_ok());
    assert!(pipeline.evaluate_g3("auditor-3", &[]).is_ok());
    assert!(pipeline.evaluate_g4("auditor-4", 0, 1.5, true).is_ok());

    let invalidated = pipeline.record_upstream_hash("schematic", "sha-sch-v2");
    assert!(invalidated.contains(&GateStage::G2SchematicFormal));
    assert!(invalidated.contains(&GateStage::G4PlacementSolved));
    assert!(pipeline.is_gate_passed(GateStage::G1SpecLock));
    assert!(!pipeline.is_gate_passed(GateStage::G2SchematicFormal));
    assert!(!pipeline.is_gate_passed(GateStage::G4PlacementSolved));
    // Re-evaluating G8 directly fails closed with PreconditionUnmet
    assert!(matches!(
        pipeline.evaluate_g8("auditor-8", 8, 8, true),
        Err(GatePipelineError::PreconditionUnmet { .. })
    ));
}

#[test]
fn test_persist_verdict_to_hwir_enforces_receipt_ledger() {
    let mut store = vd_ir::HwIrStore::open_in_memory().expect("open hw-ir");
    let pid = "01900000-0000-7000-8000-0000000000aa";
    store
        .connection()
        .execute(
            "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc)
             VALUES (?1, 'RustGateTest', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK', 'jlcpcb_4l', '{}', 1, '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z')",
            [pid],
        )
        .expect("insert G1 project");

    let mut pipeline = NineGatePipeline::new("board-hwir-1");
    let _ = pipeline.evaluate_g1("human", true, 20.0, 50.0, 4).expect("g1");
    let g2 = pipeline.evaluate_g2("kicode-erc", 0, false, 0).expect("g2").clone();
    let receipt = persist_verdict_to_hwir(&mut store, pid, "deadbeef", &g2).expect("persist g2");
    assert_eq!(receipt.gate_id, "G2_SCHEMATIC_FORMAL");
    let cur_gate: String = store
        .connection()
        .query_row("SELECT current_gate FROM projects WHERE id = ?1", [pid], |r| r.get(0))
        .expect("select gate");
    assert_eq!(cur_gate, "G2_SCHEMATIC_FORMAL");
}
