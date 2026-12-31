//! Cross-OS Tauri v2 host primitives for Vajra-Dhīr EDA (`S4.01`).
//! Pure Rust library with zero `.unwrap()` in `src/`:
//! - GPU backend probe & Linux NVIDIA/Wayland `DMABUF` guard
//! - Per-window/channel `emit_to` 30 FPS coalescing throttler with trailing flush
//! - OS Keychain descriptor, constant-time loopback auth, and `SecretStore` trait
//! - Workspace path jail & port-pinned loopback Origin validator

pub mod emit_throttle;
pub mod gpu_probe;
pub mod keychain;
pub mod process_guard;

pub use emit_throttle::{EmitDecision, EmitThrottle};
pub use gpu_probe::{GpuBackend, GpuProbeInput, GpuProbeReport, probe_gpu_policy};
pub use keychain::{
    KeychainBackend, KeychainError, MemoryKeychain, SecretStore, constant_time_eq,
    os_keychain_backend,
};
pub use process_guard::{is_allowed_loopback_origin, jail_workspace_dir, resolve_child_env};
