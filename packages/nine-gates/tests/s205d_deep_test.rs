use vd_nine_gates::*;

const FULL_PASS_REPORTS: &str = r#"{
  "G2_SCHEMATIC_FORMAL": true,
  "G3_PHYSICS_SANITY": true,
  "G4_PLACEMENT_SOLVED": true,
  "G5_ROUTING_COMPLETE": true,
  "G6_PHYSICAL_DRC": true,
  "G7_SIGNAL_POWER_INTEGRITY": true
}"#;

fn pass_all(p: &mut NineGatePipeline) {
    p.evaluate_g1("human", true, 25.0, 50.0, 4).expect("g1");
    p.evaluate_g2("aud2", 0, false, 0).expect("g2");
    p.evaluate_g3("aud3", &[]).expect("g3");
    p.evaluate_g4("aud4", 0, 1.5, true).expect("g4");
    p.evaluate_g5("aud5", 0, 2.5, 5.0).expect("g5");
    p.evaluate_g6("aud6", 0, 0, 0).expect("g6");
    p.evaluate_g7("aud7", 1.8, 4.5).expect("g7");
    p.evaluate_g8("aud8", 8, 8, true).expect("g8");
    p.evaluate_g9("aud9", true, true).expect("g9");
}

#[test]
fn test_nan_negative_and_empty_auditor_bypasses_are_blocked() {
    let mut p = NineGatePipeline::new("board-nan");
    assert!(p.evaluate_g1("", true, 25.0, 50.0, 4).is_err());
    assert!(p.evaluate_g1("h", true, f64::NAN, 50.0, 4).is_err());
    assert!(p.evaluate_g1("h", true, -1.0, 50.0, 4).is_err());
    assert!(p.evaluate_g1("h", true, 25.0, f64::NAN, 4).is_err());
    assert!(p.evaluate_g1("h", true, 25.0, 50.0, 3).is_err());
    assert!(p.evaluate_g1("h", true, 25.0, 50.0, 0).is_err());
    p.evaluate_g1("h", true, 25.0, 50.0, 4).expect("g1");

    p.evaluate_g2("a2", 0, false, 0).expect("g2");
    p.evaluate_g3("a3", &[]).expect("g3");

    assert!(p.evaluate_g4("a4", 0, f64::NAN, true).is_err());
    assert!(p.evaluate_g4("a4", 0, -0.1, true).is_err());
    assert!(p.evaluate_g4("a4", 0, 2.001, true).is_err());
    p.evaluate_g4("a4", 0, 2.0, true).expect("g4 exact 2.0");

    assert!(p.evaluate_g5("a5", 0, f64::NAN, 5.0).is_err());
    assert!(p.evaluate_g5("a5", 0, -0.5, 5.0).is_err());
    assert!(p.evaluate_g5("a5", 0, 1.0, f64::NAN).is_err());
    p.evaluate_g5("a5", 0, 5.0, 5.0).expect("g5 exact 5.0");

    assert!(p.evaluate_g6("a6", 0, 0, 1).is_err());
    p.evaluate_g6("a6", 0, 0, 0).expect("g6");

    assert!(p.evaluate_g7("a7", f64::NAN, 4.0).is_err());
    assert!(p.evaluate_g7("a7", -0.1, 4.0).is_err());
    assert!(p.evaluate_g7("a7", 3.01, 4.0).is_err());
    assert!(p.evaluate_g7("a7", 1.0, f64::NAN).is_err());
    assert!(p.evaluate_g7("a7", 1.0, 10.01).is_err());
    p.evaluate_g7("a7", 3.0, 10.0).expect("g7 exact limits");

    assert!(p.evaluate_g8("a8", 0, 0, true).is_err(), "expected_layers=0 must fail");
    assert!(p.evaluate_g8("a8", 7, 8, true).is_err());
    assert!(p.evaluate_g8("a8", 8, 8, false).is_err());
    p.evaluate_g8("a8", 8, 8, true).expect("g8");
    assert!(p.evaluate_g9("a9", false, true).is_err());
    assert!(p.evaluate_g9("a9", true, false).is_err());
}

#[test]
fn test_failed_reevaluation_invalidates_stale_downstream_verdicts() {
    let mut p = NineGatePipeline::new("board-reval");
    pass_all(&mut p);
    assert_eq!(p.highest_passed_gate(), Some(GateStage::G9BenchHil));

    // Re-evaluating G2 with a short circuit must wipe G2..G9
    assert!(p.evaluate_g2("aud2", 0, true, 0).is_err());
    assert!(p.is_gate_passed(GateStage::G1SpecLock));
    for g in [
        GateStage::G2SchematicFormal,
        GateStage::G3PhysicsSanity,
        GateStage::G4PlacementSolved,
        GateStage::G5RoutingComplete,
        GateStage::G6PhysicalDrc,
        GateStage::G7SignalPowerIntegrity,
        GateStage::G8ManufacturingCam,
        GateStage::G9BenchHil,
    ] {
        assert!(!p.is_gate_passed(g), "{g:?} must be invalidated after G2 failed");
    }
    assert!(matches!(
        p.evaluate_g9("aud9", true, true),
        Err(GatePipelineError::PreconditionUnmet { .. })
    ));
}

#[test]
fn test_evidence_hash_binds_metrics_auditor_and_upstream_hash() {
    let mut p1 = NineGatePipeline::new("b-hash");
    let mut p2 = NineGatePipeline::new("b-hash");
    let mut p3 = NineGatePipeline::new("b-hash");
    let h1 = p1.evaluate_g1("human-a", true, 25.0, 50.0, 4).unwrap().evidence_hash.clone();
    let h2 = p2.evaluate_g1("human-a", true, 26.0, 50.0, 4).unwrap().evidence_hash.clone();
    let h3 = p3.evaluate_g1("human-b", true, 25.0, 50.0, 4).unwrap().evidence_hash.clone();
    assert_eq!(h1.len(), 64);
    assert_ne!(h1, h2, "changing budget metric must change evidence_hash");
    assert_ne!(h1, h3, "changing auditor_id must change evidence_hash");
}

#[test]
fn test_dual_context_auditor_fails_closed() {
    let valid_token = "a1b2c3d4e5f60718293a4b5c6d7e8f90f1e2d3c4b5a69788796a5b4c3d2e1f00";

    // Contaminated solver CoT -> Err
    let cot_ctx = AuditorInputContext {
        board_id: "b1".into(),
        spec_contract_json: "{\"locked\":true}".into(),
        hwir_netlist_json: "{\"nets\":[\"GND\"]}".into(),
        verification_reports_json: FULL_PASS_REPORTS.into(),
        datasheet_crop_uris: vec![],
        human_signoff_token: Some(valid_token.into()),
        actor_role: "human".into(),
        has_solver_cot: true,
    };
    assert!(matches!(
        DualContextAuditor::execute_independent_audit(&cot_ctx),
        Err(AuditorError::ContextContaminated)
    ));

    // Malformed spec JSON -> Err
    let bad_spec = AuditorInputContext {
        spec_contract_json: "not-json".into(),
        has_solver_cot: false,
        ..cot_ctx.clone()
    };
    assert!(matches!(
        DualContextAuditor::execute_independent_audit(&bad_spec),
        Err(AuditorError::MissingArtifact(_))
    ));

    // Empty verification_reports_json -> G2..G7 and G8 MUST all fail!
    let empty_reports = AuditorInputContext {
        verification_reports_json: String::new(),
        has_solver_cot: false,
        ..cot_ctx.clone()
    };
    let v_empty = DualContextAuditor::execute_independent_audit(&empty_reports).expect("verdict");
    assert!(!v_empty.gate8_signed);
    assert!(v_empty.failed_gates.contains(&GateStage::G2SchematicFormal));
    assert!(v_empty.failed_gates.contains(&GateStage::G6PhysicalDrc));
    assert!(v_empty.failed_gates.contains(&GateStage::G8ManufacturingCam));

    // Single failed upstream gate (G6=false) blocks Gate 8 even with valid human token
    let g6_fail_reports = FULL_PASS_REPORTS.replace("\"G6_PHYSICAL_DRC\": true", "\"G6_PHYSICAL_DRC\": false");
    let v_g6 = DualContextAuditor::execute_independent_audit(&AuditorInputContext {
        verification_reports_json: g6_fail_reports,
        has_solver_cot: false,
        ..cot_ctx.clone()
    })
    .expect("verdict");
    assert!(!v_g6.gate8_signed);
    assert!(v_g6.failed_gates.contains(&GateStage::G6PhysicalDrc));
    assert!(v_g6.failed_gates.contains(&GateStage::G8ManufacturingCam));

    // Low-entropy repeated token rejected
    let v_weak = DualContextAuditor::execute_independent_audit(&AuditorInputContext {
        human_signoff_token: Some("a".repeat(40)),
        has_solver_cot: false,
        ..cot_ctx.clone()
    })
    .expect("verdict");
    assert!(!v_weak.gate8_signed);

    // Agent actor rejected for Gate 8
    let v_agent = DualContextAuditor::execute_independent_audit(&AuditorInputContext {
        actor_role: "agent".into(),
        has_solver_cot: false,
        ..cot_ctx.clone()
    })
    .expect("verdict");
    assert!(!v_agent.gate8_signed);

    // Full clean pass with strong human token
    let v_ok = DualContextAuditor::execute_independent_audit(&AuditorInputContext {
        has_solver_cot: false,
        ..cot_ctx
    })
    .expect("verdict");
    assert!(v_ok.gate8_signed);
    assert!(v_ok.failed_gates.is_empty());
    assert_eq!(v_ok.passed_gates.len(), 8);
    assert_ne!(v_ok.audit_evidence_hash, v_agent.audit_evidence_hash);
    assert_ne!(v_ok.audit_evidence_hash, v_g6.audit_evidence_hash);
}

#[test]
fn test_hwir_failed_receipt_and_stale_sha_trigger_invalidation() {
    let mut store = vd_ir::HwIrStore::open_in_memory().expect("open hw-ir");
    let pid = "01900000-0000-7000-8000-0000000000bb";
    store
        .connection()
        .execute(
            "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc)
             VALUES (?1, 'DeepGateTest', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK', 'jlcpcb_4l', '{}', 1, '2026-12-10T00:00:00Z', '2026-12-10T00:00:00Z')",
            [pid],
        )
        .expect("insert project");

    // Failing verdict records receipt with passed=0 and does NOT advance current_gate
    let fail_verdict = GateVerdict {
        gate: GateStage::G2SchematicFormal,
        passed: false,
        timestamp_utc: "2026-12-10T00:00:00Z".into(),
        auditor_id: "kicode-erc".into(),
        evidence_hash: "0".repeat(64),
        metrics: Default::default(),
        findings: vec!["power short".into()],
        recovery_recommendations: vec![],
    };
    let fail_r = persist_verdict_to_hwir(&mut store, pid, "sha-v1", &fail_verdict).expect("record fail receipt");
    assert!(!fail_r.passed);
    assert_eq!(fail_r.error_count, 1);
    let gate_after_fail: String = store
        .connection()
        .query_row("SELECT current_gate FROM projects WHERE id = ?1", [pid], |r| r.get(0))
        .expect("query gate");
    assert_eq!(gate_after_fail, "G1_SPEC_LOCK");

    // Passing G2 advances gate to G2_SCHEMATIC_FORMAL
    let mut pipeline = NineGatePipeline::new("board-hwir-deep");
    let _ = pipeline.evaluate_g1("human", true, 20.0, 50.0, 4).expect("g1");
    let g2 = pipeline.evaluate_g2("kicode-erc", 0, false, 0).expect("g2").clone();
    persist_verdict_to_hwir(&mut store, pid, "sha-v1", &g2).expect("persist pass g2");
    let gate_after_pass: String = store
        .connection()
        .query_row("SELECT current_gate FROM projects WHERE id = ?1", [pid], |r| r.get(0))
        .expect("query gate");
    assert_eq!(gate_after_pass, "G2_SCHEMATIC_FORMAL");

    // Mutating artifact SHA triggers SQLite reset back to G1_SPEC_LOCK
    let reset_gate = store
        .update_project_artifact_sha256(pid, "sha-v2-mutated")
        .expect("update sha");
    assert_eq!(reset_gate, "G1_SPEC_LOCK");
}
