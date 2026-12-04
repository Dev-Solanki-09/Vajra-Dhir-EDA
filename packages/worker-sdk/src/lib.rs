use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use thiserror::Error;

#[derive(Error, Debug)]
pub enum WorkerError {
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("Serialization error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("Contract validation error: {0}")]
    Contract(String),
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "kebab-case")]
pub enum WorkerPack {
    Pack2a,
    Pack2b,
    Pack2c,
    Pack2cVlsi,
    Pack2d,
    Pack2e,
}

impl WorkerPack {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Pack2a => "pack-2a",
            Self::Pack2b => "pack-2b",
            Self::Pack2c => "pack-2c",
            Self::Pack2cVlsi => "pack-2c-vlsi",
            Self::Pack2d => "pack-2d",
            Self::Pack2e => "pack-2e",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WorkerInputs {
    pub board_id: String,
    pub input_files: Vec<String>,
    #[serde(default)]
    pub parameters: HashMap<String, serde_json::Value>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WorkerJob {
    pub job_id: String,
    pub pack_id: String,
    pub image_digest_sha256: String,
    pub network_mode: String,
    pub timeout_sec: u32,
    pub inputs: WorkerInputs,
    pub expected_outputs: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ArtifactInfo {
    pub name: String,
    pub hash: String,
    pub size_bytes: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WorkerResult {
    pub job_id: String,
    pub pack_id: String,
    pub status: String,
    pub error_message: String,
    pub started_at: String,
    pub completed_at: String,
    pub artifacts: Vec<ArtifactInfo>,
}

pub struct WorkerDispatcher;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub enum Ring2IsolationBackend {
    LinuxGvisorRunsc,
    LinuxOciZeroEgress,
    VmBackedOciZeroEgress,
}

impl WorkerDispatcher {
    pub fn verify_ring2_isolation(
        host_os: &str,
        has_container_runtime: bool,
        has_gvisor_runsc: bool,
        require_gvisor: bool,
    ) -> Result<Ring2IsolationBackend, WorkerError> {
        let os_norm = host_os.trim().to_ascii_lowercase();
        if require_gvisor {
            if os_norm == "linux" && has_container_runtime && has_gvisor_runsc {
                return Ok(Ring2IsolationBackend::LinuxGvisorRunsc);
            }
            return Err(WorkerError::Contract(format!(
                "ERR_UNSUPPORTED_RING2_ISOLATION: gVisor (runsc) requires Linux with runsc configured (host_os={}, runtime={}, runsc={})",
                host_os, has_container_runtime, has_gvisor_runsc
            )));
        }
        if !has_container_runtime {
            return Err(WorkerError::Contract(format!(
                "ERR_UNSUPPORTED_RING2_ISOLATION: zero-egress OCI container runtime unavailable on host_os={}; refusing unsandboxed Ring-2 fallback",
                host_os
            )));
        }
        match os_norm.as_str() {
            "linux" if has_gvisor_runsc => Ok(Ring2IsolationBackend::LinuxGvisorRunsc),
            "linux" => Ok(Ring2IsolationBackend::LinuxOciZeroEgress),
            "windows" | "macos" | "darwin" => Ok(Ring2IsolationBackend::VmBackedOciZeroEgress),
            other => Err(WorkerError::Contract(format!(
                "ERR_UNSUPPORTED_RING2_ISOLATION: unsupported host_os={other}"
            ))),
        }
    }

    pub fn validate_contract(job: &WorkerJob) -> Result<(), WorkerError> {
        if job.network_mode != "none" {
            return Err(WorkerError::Contract(
                "Violation: network_mode must be 'none' for Ring 2 worker isolation".to_string(),
            ));
        }
        if job.timeout_sec == 0 || job.timeout_sec > 7200 {
            return Err(WorkerError::Contract(
                "Violation: timeout_sec must be between 1 and 7200 seconds".to_string(),
            ));
        }
        if !job.image_digest_sha256.starts_with("sha256:") || job.image_digest_sha256.len() != 71 {
            return Err(WorkerError::Contract(
                "Violation: image_digest_sha256 must match ^sha256:[a-f0-9]{64}$".to_string(),
            ));
        }
        Ok(())
    }

    pub fn stage_job(work_dir: &Path, job: &WorkerJob) -> Result<PathBuf, WorkerError> {
        Self::validate_contract(job)?;
        let job_dir = work_dir.join(&job.job_id);
        fs::create_dir_all(&job_dir)?;
        let inputs_dir = job_dir.join("inputs");
        let outputs_dir = job_dir.join("outputs");
        fs::create_dir_all(&inputs_dir)?;
        fs::create_dir_all(&outputs_dir)?;

        let job_file = job_dir.join("job.json");
        let content = serde_json::to_string_pretty(job)?;
        fs::write(job_file, content)?;

        Ok(job_dir)
    }

    pub fn execute_job_fallback(_job_dir: &Path, job: &WorkerJob) -> Result<WorkerResult, WorkerError> {
        Self::validate_contract(job)?;
        Err(WorkerError::Contract(format!(
            "ERR_UNSUPPORTED_RING2_ISOLATION: Ring-2 pack '{}' requires an isolated zero-egress container runtime; synthetic fallback outputs are forbidden",
            job.pack_id
        )))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_worker_contract_validation() {
        let job = WorkerJob {
            job_id: "018f6c34-7b40-7004-a000-000000000001".to_string(),
            pack_id: "pack-2a".to_string(),
            image_digest_sha256: "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855".to_string(),
            network_mode: "none".to_string(),
            timeout_sec: 300,
            inputs: WorkerInputs {
                board_id: "VD-BRD-001".to_string(),
                input_files: vec!["board.kicad_pcb".to_string()],
                parameters: HashMap::new(),
            },
            expected_outputs: vec!["drc_report.json".to_string()],
        };

        assert!(WorkerDispatcher::validate_contract(&job).is_ok());

        // Test network violation
        let mut bad_job = job.clone();
        bad_job.network_mode = "bridge".to_string();
        assert!(WorkerDispatcher::validate_contract(&bad_job).is_err());

        // Test fail-closed isolation checks
        assert!(WorkerDispatcher::verify_ring2_isolation("windows", false, false, false).is_err());
        assert!(WorkerDispatcher::verify_ring2_isolation("macos", true, false, true).is_err());
        assert_eq!(
            WorkerDispatcher::verify_ring2_isolation("linux", true, true, true).unwrap(),
            Ring2IsolationBackend::LinuxGvisorRunsc
        );
        assert!(WorkerDispatcher::execute_job_fallback(Path::new("."), &job).is_err());
    }
}
