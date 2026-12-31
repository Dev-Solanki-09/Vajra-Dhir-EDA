//! Cross-OS Keychain backend selection, secret validation, and constant-time token compare.

use std::collections::BTreeMap;

pub const MAX_SECRET_BYTES: usize = 16 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KeychainBackend {
    WindowsCredentialManager,
    MacOsKeychain,
    LinuxSecretService,
    Unsupported,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum KeychainError {
    InvalidIdentifier(String),
    InvalidSecret(String),
    NotFound,
}

pub fn os_keychain_backend(os: &str) -> KeychainBackend {
    match os.trim().to_ascii_lowercase().as_str() {
        "windows" => KeychainBackend::WindowsCredentialManager,
        "macos" => KeychainBackend::MacOsKeychain,
        "linux" => KeychainBackend::LinuxSecretService,
        _ => KeychainBackend::Unsupported,
    }
}

pub fn validate_secret_entry(service: &str, account: &str, secret: &str) -> Result<(), KeychainError> {
    if service.trim().is_empty() || service.contains('\0') {
        return Err(KeychainError::InvalidIdentifier("service must be non-empty without NUL".into()));
    }
    if account.trim().is_empty() || account.contains('\0') {
        return Err(KeychainError::InvalidIdentifier("account must be non-empty without NUL".into()));
    }
    if secret.is_empty() || secret.contains('\0') || secret.len() > MAX_SECRET_BYTES {
        return Err(KeychainError::InvalidSecret("secret must be 1..=16384 bytes without NUL".into()));
    }
    Ok(())
}

/// Constant-time byte comparison to prevent timing side channels on loopback bearer tokens.
pub fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    let max_len = a.len().max(b.len());
    let mut diff: u8 = (a.len() ^ b.len()) as u8;
    for i in 0..max_len {
        let ba = a.get(i).copied().unwrap_or(0);
        let bb = b.get(i).copied().unwrap_or(0);
        diff |= ba ^ bb;
    }
    // Fold length mismatch >= 256 bytes safely too
    diff == 0 && a.len() == b.len()
}

pub trait SecretStore {
    fn set_secret(&mut self, service: &str, account: &str, secret: &str) -> Result<(), KeychainError>;
    fn get_secret(&self, service: &str, account: &str) -> Result<String, KeychainError>;
    fn delete_secret(&mut self, service: &str, account: &str) -> Result<(), KeychainError>;
}

/// Deterministic in-memory `SecretStore` for unit/integration testing without host keychain mutation.
#[derive(Debug, Default)]
pub struct MemoryKeychain {
    entries: BTreeMap<(String, String), String>,
}

impl SecretStore for MemoryKeychain {
    fn set_secret(&mut self, service: &str, account: &str, secret: &str) -> Result<(), KeychainError> {
        validate_secret_entry(service, account, secret)?;
        self.entries
            .insert((service.trim().to_string(), account.trim().to_string()), secret.to_string());
        Ok(())
    }

    fn get_secret(&self, service: &str, account: &str) -> Result<String, KeychainError> {
        if service.trim().is_empty() || account.trim().is_empty() {
            return Err(KeychainError::InvalidIdentifier("empty service/account".into()));
        }
        self.entries
            .get(&(service.trim().to_string(), account.trim().to_string()))
            .cloned()
            .ok_or(KeychainError::NotFound)
    }

    fn delete_secret(&mut self, service: &str, account: &str) -> Result<(), KeychainError> {
        if self
            .entries
            .remove(&(service.trim().to_string(), account.trim().to_string()))
            .is_some()
        {
            Ok(())
        } else {
            Err(KeychainError::NotFound)
        }
    }
}
