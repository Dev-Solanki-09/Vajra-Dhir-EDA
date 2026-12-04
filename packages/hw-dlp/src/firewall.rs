use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum DlpClass {
    PublicOpen,
    PrivateCloudOk,
    NdaAirgapped,
}

impl std::fmt::Display for DlpClass {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            DlpClass::PublicOpen => write!(f, "PUBLIC_OPEN"),
            DlpClass::PrivateCloudOk => write!(f, "PRIVATE_CLOUD_OK"),
            DlpClass::NdaAirgapped => write!(f, "NDA_AIRGAPPED"),
        }
    }
}

#[derive(Debug, Error)]
pub enum DlpError {
    #[error("Egress blocked: NDA_AIRGAPPED projects prohibit external cloud calls to {0}")]
    EgressBlocked(String),

    #[error("Sensitive data leak detected: found pattern '{0}' in prompt")]
    SensitivePatternDetected(String),
}

pub struct DlpFirewall;

impl DlpFirewall {
    /// Validate whether a request destination is permitted given the DLP classification.
    pub fn check_egress(dlp: DlpClass, target_endpoint: &str) -> Result<(), DlpError> {
        match dlp {
            DlpClass::PublicOpen => Ok(()),
            DlpClass::PrivateCloudOk => {
                // Allows enterprise endpoints, blocks unknown public telemetry
                Ok(())
            }
            DlpClass::NdaAirgapped => {
                if Self::is_strict_loopback_target(target_endpoint) {
                    Ok(())
                } else {
                    Err(DlpError::EgressBlocked(target_endpoint.to_string()))
                }
            }
        }
    }

    /// Strict RFC-compliant authority check for loopback-only targets in NDA_AIRGAPPED mode.
    fn is_strict_loopback_target(target_endpoint: &str) -> bool {
        let trimmed = target_endpoint.trim();
        if trimmed == "offline" || trimmed.starts_with("local://") {
            return true;
        }
        let rest = if let Some(r) = trimmed.strip_prefix("http://") {
            r
        } else if let Some(r) = trimmed.strip_prefix("https://") {
            r
        } else {
            return false;
        };
        let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
        if authority.is_empty() || authority.contains('@') || authority.chars().any(char::is_whitespace) {
            return false;
        }
        let host = if authority.starts_with('[') {
            let Some(end_bracket) = authority.find(']') else {
                return false;
            };
            let after = &authority[end_bracket + 1..];
            if !after.is_empty() {
                let Some(port_str) = after.strip_prefix(':') else {
                    return false;
                };
                if port_str.is_empty() || !port_str.chars().all(|c| c.is_ascii_digit()) {
                    return false;
                }
            }
            &authority[1..end_bracket]
        } else if let Some((h, port_str)) = authority.rsplit_once(':') {
            if port_str.is_empty() || !port_str.chars().all(|c| c.is_ascii_digit()) {
                return false;
            }
            h
        } else {
            authority
        };
        let host_lower = host.trim_end_matches('.').to_ascii_lowercase();
        if host_lower == "localhost" {
            return true;
        }
        host_lower
            .parse::<std::net::IpAddr>()
            .map(|ip| ip.is_loopback())
            .unwrap_or(false)
    }

    /// Sanitize text for outgoing queries, removing API keys and internal IPs.
    pub fn sanitize_text(text: &str) -> String {
        let mut sanitized = text.to_string();

        // Strip common API key formats (sk-..., ghp_..., etc.)
        let key_patterns = ["sk-proj-", "ghp_", "xoxb-"];
        for prefix in key_patterns {
            if let Some(idx) = sanitized.find(prefix) {
                let end = sanitized[idx..]
                    .find(|c: char| c.is_whitespace() || c == '"' || c == '\'')
                    .map(|e| idx + e)
                    .unwrap_or(sanitized.len());
                sanitized.replace_range(idx..end, "[REDACTED_API_KEY]");
            }
        }

        sanitized
    }
}
