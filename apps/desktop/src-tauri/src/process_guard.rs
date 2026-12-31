//! Workspace path jail, port-pinned loopback Origin guard, and deterministic child env.

use crate::gpu_probe::GpuProbeReport;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

/// Canonicalizes `requested` and rejects any path escaping `workspace_root`.
pub fn jail_workspace_dir(requested: Option<&str>, workspace_root: &Path) -> Result<PathBuf, String> {
    let canon_root = workspace_root
        .canonicalize()
        .map_err(|e| format!("WORKSPACE_JAIL_VIOLATION: invalid root '{}': {e}", workspace_root.display()))?;
    let cand = match requested {
        Some(raw) if !raw.trim().is_empty() => {
            if raw.contains('\0') {
                return Err("WORKSPACE_JAIL_VIOLATION: NUL byte in path".to_string());
            }
            let p = Path::new(raw);
            if p.is_absolute() {
                p.to_path_buf()
            } else {
                canon_root.join(p)
            }
        }
        _ => return Ok(canon_root),
    };
    let canon_cand = cand
        .canonicalize()
        .map_err(|e| format!("WORKSPACE_JAIL_VIOLATION: invalid path '{}': {e}", cand.display()))?;
    if !canon_cand.starts_with(&canon_root) {
        return Err(format!(
            "WORKSPACE_JAIL_VIOLATION: '{}' escapes '{}'",
            canon_cand.display(),
            canon_root.display()
        ));
    }
    Ok(canon_cand)
}

/// Strictly validates an HTTP Origin against `http://127.0.0.1:<port>` or `http://localhost:<port>`.
pub fn is_allowed_loopback_origin(origin: &str, expected_port: u16) -> bool {
    if expected_port == 0 {
        return false;
    }
    let trimmed = origin.trim();
    let expected_ip = format!("http://127.0.0.1:{expected_port}");
    let expected_lh = format!("http://localhost:{expected_port}");
    trimmed == expected_ip || trimmed == expected_lh
}

/// Builds deterministic, telemetry-free child subprocess environment merged with GPU policy overrides.
pub fn resolve_child_env(gpu_policy: &GpuProbeReport) -> BTreeMap<String, String> {
    let mut env = BTreeMap::new();
    env.insert("LC_NUMERIC".to_string(), "C".to_string());
    env.insert("PYTHONUTF8".to_string(), "1".to_string());
    env.insert("ATO_TELEMETRY".to_string(), "0".to_string());
    for (k, v) in &gpu_policy.env_overrides {
        env.insert(k.clone(), v.clone());
    }
    env
}
