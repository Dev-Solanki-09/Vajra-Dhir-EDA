use crate::gates::*;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum AuditorError {
    #[error("Auditor context contamination: solver conversation history found in auditor context")]
    ContextContaminated,

    #[error("Missing verification artifact: {0}")]
    MissingArtifact(String),

    #[error("Signoff error: {0}")]
    SignoffError(String),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuditorInputContext {
    pub board_id: String,
    pub spec_contract_json: String,
    pub hwir_netlist_json: String,
    pub verification_reports_json: String,
    pub datasheet_crop_uris: Vec<String>,
    pub human_signoff_token: Option<String>,
    pub actor_role: String,
    pub has_solver_cot: bool, // Must be FALSE
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuditorVerdict {
    pub board_id: String,
    pub isolation_verified: bool,
    pub gates_audited: Vec<GateStage>,
    pub passed_gates: Vec<GateStage>,
    pub failed_gates: Vec<GateStage>,
    pub gate8_signed: bool,
    pub audit_evidence_hash: String,
    pub findings: Vec<String>,
}

pub struct DualContextAuditor;

impl DualContextAuditor {
    fn report_gate_passed(reports: Option<&serde_json::Map<String, serde_json::Value>>, short_key: &str, full_key: &str) -> bool {
        let Some(map) = reports else {
            return false;
        };
        match map.get(full_key).or_else(|| map.get(short_key)) {
            Some(serde_json::Value::Bool(v)) => *v,
            Some(serde_json::Value::Object(obj)) => obj
                .get("passed")
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false),
            _ => false,
        }
    }

    fn is_strong_signoff_token(token: &str) -> bool {
        let trimmed = token.trim();
        if trimmed.len() < 32 {
            return false;
        }
        let mut chars: Vec<char> = trimmed.chars().collect();
        chars.sort_unstable();
        chars.dedup();
        // Reject trivial repeated/low-entropy placeholders (e.g. "a".repeat(32)).
        chars.len() >= 8
    }

    /// Executes adversarial independent audit in a fresh zero-history context.
    /// Fails closed on contaminated context, malformed artifacts, missing/failed
    /// verification report entries, or weak/unauthorized Gate 8 signoff tokens.
    pub fn execute_independent_audit(ctx: &AuditorInputContext) -> Result<AuditorVerdict, AuditorError> {
        // Invariant: Zero solver history permitted in Auditor Context
        if ctx.has_solver_cot {
            return Err(AuditorError::ContextContaminated);
        }

        // 1. Validate Spec & Netlist are parseable non-empty JSON objects
        let spec_val: serde_json::Value = serde_json::from_str(&ctx.spec_contract_json)
            .map_err(|e| AuditorError::MissingArtifact(format!("Invalid spec_contract_json: {e}")))?;
        let spec_obj = spec_val
            .as_object()
            .filter(|m| !m.is_empty())
            .ok_or_else(|| AuditorError::MissingArtifact("spec_contract_json must be a non-empty JSON object".into()))?;

        let netlist_val: serde_json::Value = serde_json::from_str(&ctx.hwir_netlist_json)
            .map_err(|e| AuditorError::MissingArtifact(format!("Invalid hwir_netlist_json: {e}")))?;
        if !netlist_val.as_object().is_some_and(|m| !m.is_empty()) {
            return Err(AuditorError::MissingArtifact("hwir_netlist_json must be a non-empty JSON object".into()));
        }

        let reports_val: Option<serde_json::Value> = if ctx.verification_reports_json.trim().is_empty() {
            None
        } else {
            serde_json::from_str(&ctx.verification_reports_json).ok()
        };
        let reports_obj = reports_val.as_ref().and_then(serde_json::Value::as_object);

        let mut passed = Vec::new();
        let mut failed = Vec::new();
        let mut findings = Vec::new();

        // G1: spec contract valid and not explicitly unlocked
        if spec_obj.get("locked").and_then(serde_json::Value::as_bool) == Some(false) {
            failed.push(GateStage::G1SpecLock);
            findings.push("G1_SPEC_LOCK failed: spec_contract_json marks locked=false.".into());
        } else {
            passed.push(GateStage::G1SpecLock);
        }

        // G2..G7: fail closed unless explicitly marked passed in verification_reports_json
        if reports_obj.is_none() {
            findings.push("verification_reports_json is missing or invalid JSON; failing G2..G7 closed.".into());
        }
        for (stage, short_k, full_k) in [
            (GateStage::G2SchematicFormal, "G2", "G2_SCHEMATIC_FORMAL"),
            (GateStage::G3PhysicsSanity, "G3", "G3_PHYSICS_SANITY"),
            (GateStage::G4PlacementSolved, "G4", "G4_PLACEMENT_SOLVED"),
            (GateStage::G5RoutingComplete, "G5", "G5_ROUTING_COMPLETE"),
            (GateStage::G6PhysicalDrc, "G6", "G6_PHYSICAL_DRC"),
            (GateStage::G7SignalPowerIntegrity, "G7", "G7_SIGNAL_POWER_INTEGRITY"),
        ] {
            if Self::report_gate_passed(reports_obj, short_k, full_k) {
                passed.push(stage);
            } else {
                failed.push(stage);
                findings.push(format!("{full_k} missing or failed in verification_reports_json."));
            }
        }

        let upstream_all_passed = failed.is_empty();
        let role = ctx.actor_role.trim();

        // Gate 8: Mandatory strong human signoff token + authorized role + clean G1..G7
        let gate8_signed = match &ctx.human_signoff_token {
            Some(token) if Self::is_strong_signoff_token(token) => {
                if role != "human" && role != "architect" {
                    failed.push(GateStage::G8ManufacturingCam);
                    findings.push("Gate 8 token exists but signoff actor is not human/architect.".into());
                    false
                } else if !upstream_all_passed {
                    failed.push(GateStage::G8ManufacturingCam);
                    findings.push("Gate 8 signoff blocked: one or more upstream gates (G1..G7) failed.".into());
                    false
                } else {
                    passed.push(GateStage::G8ManufacturingCam);
                    true
                }
            }
            Some(_) => {
                failed.push(GateStage::G8ManufacturingCam);
                findings.push("VD-GATE-SIGN_INVALID: human_signoff_token must be >= 32 chars with sufficient entropy.".into());
                false
            }
            None => {
                failed.push(GateStage::G8ManufacturingCam);
                findings.push("VD-GATE-SIGN_REQUIRED: Gate 8 requires cryptographic human_signoff_token (>= 32 chars).".into());
                false
            }
        };

        // Length-prefixed SHA-256 over all audit inputs including verification reports and role
        let mut hasher = Sha256::new();
        let feed = |h: &mut Sha256, tag: &str, data: &[u8]| {
            h.update(tag.as_bytes());
            h.update((data.len() as u64).to_le_bytes());
            h.update(data);
        };
        feed(&mut hasher, "board_id:", ctx.board_id.as_bytes());
        feed(&mut hasher, "spec:", ctx.spec_contract_json.as_bytes());
        feed(&mut hasher, "netlist:", ctx.hwir_netlist_json.as_bytes());
        feed(&mut hasher, "reports:", ctx.verification_reports_json.as_bytes());
        feed(&mut hasher, "role:", role.as_bytes());
        for crop in &ctx.datasheet_crop_uris {
            feed(&mut hasher, "crop:", crop.as_bytes());
        }
        if let Some(tok) = &ctx.human_signoff_token {
            feed(&mut hasher, "token:", tok.as_bytes());
        }
        let evidence_hash = format!("{:x}", hasher.finalize());

        let audited_gates = vec![
            GateStage::G1SpecLock,
            GateStage::G2SchematicFormal,
            GateStage::G3PhysicsSanity,
            GateStage::G4PlacementSolved,
            GateStage::G5RoutingComplete,
            GateStage::G6PhysicalDrc,
            GateStage::G7SignalPowerIntegrity,
            GateStage::G8ManufacturingCam,
        ];

        Ok(AuditorVerdict {
            board_id: ctx.board_id.clone(),
            isolation_verified: true,
            gates_audited: audited_gates,
            passed_gates: passed,
            failed_gates: failed,
            gate8_signed,
            audit_evidence_hash: evidence_hash,
            findings,
        })
    }
}
