//! Cross-OS GPU backend probe and Linux NVIDIA/Wayland `DMABUF` guard.

use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GpuBackend {
    DirectX12,
    Metal,
    Vulkan,
    OpenGl,
    Software2D,
}

#[derive(Debug, Clone)]
pub struct GpuProbeInput {
    pub os: String,
    pub session_type: String,
    pub gpu_vendor: String,
    pub ultra_light_mode: bool,
    pub has_vulkan: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GpuProbeReport {
    pub backend: GpuBackend,
    pub wayland_dmabuf_disabled: bool,
    pub ultra_light_mode: bool,
    pub webgl_contexts_cap: u8,
    pub env_overrides: BTreeMap<String, String>,
    pub notes: Vec<String>,
}

/// Computes deterministic GPU backend policy and required WebView env overrides.
pub fn probe_gpu_policy(input: &GpuProbeInput) -> GpuProbeReport {
    let os = input.os.trim().to_ascii_lowercase();
    let session = input.session_type.trim().to_ascii_lowercase();
    let vendor = input.gpu_vendor.trim().to_ascii_lowercase();

    let mut env_overrides = BTreeMap::new();
    let mut notes = Vec::new();
    let mut wayland_dmabuf_disabled = false;

    if os == "linux" && session == "wayland" && vendor.contains("nvidia") {
        env_overrides.insert("WEBKIT_DISABLE_DMABUF_RENDERER".to_string(), "1".to_string());
        env_overrides.insert("GSK_RENDERER".to_string(), "gl".to_string());
        wayland_dmabuf_disabled = true;
        notes.push("Disabled WebKitGTK DMABUF renderer for Linux NVIDIA+Wayland stability.".to_string());
    }

    if input.ultra_light_mode {
        notes.push("ULTRA_LIGHT tier active: forcing 2D software canvas and 0 WebGL contexts.".to_string());
        return GpuProbeReport {
            backend: GpuBackend::Software2D,
            wayland_dmabuf_disabled,
            ultra_light_mode: true,
            webgl_contexts_cap: 0,
            env_overrides,
            notes,
        };
    }

    let backend = match os.as_str() {
        "macos" => GpuBackend::Metal,
        "windows" => {
            if input.has_vulkan {
                GpuBackend::Vulkan
            } else {
                GpuBackend::DirectX12
            }
        }
        "linux" => {
            if input.has_vulkan {
                GpuBackend::Vulkan
            } else {
                GpuBackend::OpenGl
            }
        }
        _ => GpuBackend::Software2D,
    };

    let webgl_contexts_cap = match backend {
        GpuBackend::Software2D => 0,
        _ => 3,
    };

    GpuProbeReport {
        backend,
        wayland_dmabuf_disabled,
        ultra_light_mode: false,
        webgl_contexts_cap,
        env_overrides,
        notes,
    }
}
