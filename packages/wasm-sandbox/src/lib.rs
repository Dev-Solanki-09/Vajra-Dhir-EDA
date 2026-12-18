//! # Vajra-Dhīr EDA — Wasmtime 51+ Component Model Code Mode Sandbox
//!
//! Provides isolated, deterministic in-memory execution for AI agent script synthesis,
//! atopile parsing, and parametric calculations with strict fuel, memory (256 MiB),
//! wall-clock timeout (5.0s), and output capping (16 KiB).

pub mod runner;

pub use runner::{
    ExecutionLimits, ExecutionOutput, SandboxError, WasmSandboxRunner,
    DEFAULT_FUEL_UNITS, DEFAULT_MAX_MEMORY_BYTES, DEFAULT_MAX_OUTPUT_BYTES,
    DEFAULT_TIMEOUT_MS,
};

/// Compute effective capability grant: `requested ∩ policy_granted`.
pub fn intersect_capabilities(requested: &[&str], policy_granted: &[&str]) -> Vec<String> {
    requested
        .iter()
        .filter(|cap| policy_granted.contains(cap))
        .map(|cap| (*cap).to_string())
        .collect()
}

#[cfg(test)]
mod cap_tests {
    use super::*;

    #[test]
    fn test_intersect_capabilities_drops_ungranted() {
        let granted = intersect_capabilities(
            &["calc.pure", "hw.inspect", "net.egress"],
            &["calc.pure", "hw.inspect", "ui.panel"],
        );
        assert_eq!(granted, vec!["calc.pure".to_string(), "hw.inspect".to_string()]);
    }
}
