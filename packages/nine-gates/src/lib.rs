//! # Vajra-Dhīr EDA — Nine Gates Verification Pipeline
//!
//! Exposes the 9-Gate deterministic hardware signoff state machine,
//! sequential precondition checking, evidence hashing, and isolated
//! Dual-Context Adversarial Auditor.

pub mod auditor;
pub mod gates;
pub mod pipeline;

pub use auditor::{AuditorError, AuditorInputContext, AuditorVerdict, DualContextAuditor};
pub use gates::{GateStage, GateVerdict};
pub use pipeline::{GatePipelineError, NineGatePipeline};

use serde::{Deserialize, Serialize};
use vd_ir::HwIrStore;

/// Receipt persisted to SQLite `gate_receipts` binding a `GateStage` verdict to `artifact_sha256`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GateReceipt {
    pub receipt_id: String,
    pub project_id: String,
    pub gate_id: String,
    pub artifact_sha256: String,
    pub solver_tool: String,
    pub passed: bool,
    pub error_count: usize,
}

/// Persist a `GateVerdict` receipt into `gate_receipts` and advance `projects.current_gate`
/// when `verdict.passed` is true (fail-closed via SQLite 006 triggers).
pub fn persist_verdict_to_hwir(
    store: &mut HwIrStore,
    project_id: &str,
    artifact_sha256: &str,
    verdict: &GateVerdict,
) -> Result<GateReceipt, GatePipelineError> {
    let report_json =
        serde_json::to_string(verdict).unwrap_or_else(|_| "{\"error\":\"serialize\"}".into());
    let error_count = if verdict.passed {
        0_i64
    } else {
        verdict.findings.len().max(1) as i64
    };
    let gate_id = verdict.gate.name().to_string();
    let receipt_id = store
        .record_gate_receipt(
            project_id,
            &gate_id,
            artifact_sha256,
            &verdict.auditor_id,
            verdict.passed,
            error_count,
            &report_json,
        )
        .map_err(|e| GatePipelineError::GateFailed {
            gate: verdict.gate,
            reason: format!("HW-IR receipt write failed: {}", e),
            recommendations: verdict.recovery_recommendations.clone(),
        })?;

    if verdict.passed && verdict.gate >= GateStage::G2SchematicFormal {
        store
            .advance_project_gate(project_id, &gate_id, artifact_sha256)
            .map_err(|e| GatePipelineError::GateFailed {
                gate: verdict.gate,
                reason: format!("HW-IR gate advance rejected: {}", e),
                recommendations: verdict.recovery_recommendations.clone(),
            })?;
    }

    Ok(GateReceipt {
        receipt_id,
        project_id: project_id.to_string(),
        gate_id,
        artifact_sha256: artifact_sha256.to_string(),
        solver_tool: verdict.auditor_id.clone(),
        passed: verdict.passed,
        error_count: error_count as usize,
    })
}
