use std::fs;
use vajra_desktop_tauri::{
    EmitDecision, EmitThrottle, GpuBackend, GpuProbeInput, KeychainBackend, KeychainError,
    MemoryKeychain, SecretStore, constant_time_eq, is_allowed_loopback_origin, jail_workspace_dir,
    os_keychain_backend, probe_gpu_policy, resolve_child_env,
};

#[test]
fn test_emit_throttle_exact_30fps_boundary_and_trailing_flush() {
    let mut th = EmitThrottle::fps_30();
    assert_eq!(th.min_interval_us(), 33_333);

    // Cold channel emits immediately
    assert_eq!(
        th.submit("main", "hud-ghost", 1_i32, 0),
        Some(EmitDecision::EmitNow {
            window_label: "main".into(),
            event: "hud-ghost".into(),
            payload: 1,
        })
    );

    // Off-by-1 us boundary: 33_332 us must coalesce, 33_333 us must emit
    assert_eq!(
        th.submit("main", "hud-ghost", 2, 33_332),
        Some(EmitDecision::Coalesced)
    );
    assert_eq!(
        th.submit("main", "hud-ghost", 3, 33_333),
        Some(EmitDecision::EmitNow {
            window_label: "main".into(),
            event: "hud-ghost".into(),
            payload: 3,
        })
    );

    // Backward timestamp must saturate safely (coalesce, no underflow panic)
    assert_eq!(
        th.submit("main", "hud-ghost", 4, 10_000),
        Some(EmitDecision::Coalesced)
    );

    // Independent channel is unaffected by `main` throttle state
    assert_eq!(
        th.submit("popout-pcb", "hud-ghost", 10, 10_000),
        Some(EmitDecision::EmitNow {
            window_label: "popout-pcb".into(),
            event: "hud-ghost".into(),
            payload: 10,
        })
    );

    // Invalid targets / FPS fail closed
    assert!(th.submit("", "hud-ghost", 0, 100_000).is_none());
    assert!(th.submit("main", "   ", 0, 100_000).is_none());
    assert!(EmitThrottle::<i32>::with_max_fps(0).is_none());
    assert!(EmitThrottle::<i32>::with_max_fps(241).is_none());
}

#[test]
fn test_emit_throttle_1000_event_burst_never_loses_final_payload() {
    let mut th = EmitThrottle::fps_30();
    let mut emitted = Vec::new();
    for i in 0..1000_u32 {
        let now_us = (i as u64) * 100; // 100 ms burst at 10 kHz
        if let Some(EmitDecision::EmitNow { payload, .. }) =
            th.submit("main", "cursor", i, now_us)
        {
            emitted.push(payload);
        }
    }
    // Over 0..=99_900 us at 33_333 us interval, exactly 3 immediate frames: 0, 33400, 66800
    assert_eq!(emitted.len(), 3, "emitted={emitted:?}");
    assert!(th.coalesced_drops() > 990);

    // Before interval elapses, nothing flushes
    assert!(th.flush_due(100_132).is_empty());
    // At exact trailing boundary, final payload 999 MUST flush
    let flushed = th.flush_due(100_133);
    assert_eq!(flushed, vec![("main".into(), "cursor".into(), 999)]);
    // Second flush is empty (no duplicate trailing emit)
    assert!(th.flush_due(200_000).is_empty());
}

#[test]
fn test_gpu_probe_nvidia_wayland_dmabuf_and_ultra_light() {
    let linux_nv_wayland = probe_gpu_policy(&GpuProbeInput {
        os: "linux".into(),
        session_type: "wayland".into(),
        gpu_vendor: "NVIDIA Corporation".into(),
        ultra_light_mode: false,
        has_vulkan: true,
    });
    assert_eq!(linux_nv_wayland.backend, GpuBackend::Vulkan);
    assert!(linux_nv_wayland.wayland_dmabuf_disabled);
    assert_eq!(
        linux_nv_wayland.env_overrides.get("WEBKIT_DISABLE_DMABUF_RENDERER").map(String::as_str),
        Some("1")
    );
    assert_eq!(
        linux_nv_wayland.env_overrides.get("GSK_RENDERER").map(String::as_str),
        Some("gl")
    );

    let child_env = resolve_child_env(&linux_nv_wayland);
    assert_eq!(child_env.get("LC_NUMERIC").map(String::as_str), Some("C"));
    assert_eq!(child_env.get("PYTHONUTF8").map(String::as_str), Some("1"));
    assert_eq!(child_env.get("ATO_TELEMETRY").map(String::as_str), Some("0"));
    assert_eq!(
        child_env.get("WEBKIT_DISABLE_DMABUF_RENDERER").map(String::as_str),
        Some("1")
    );

    // X11 + NVIDIA and Wayland + AMD must NOT disable DMABUF
    let linux_nv_x11 = probe_gpu_policy(&GpuProbeInput {
        os: "linux".into(),
        session_type: "x11".into(),
        gpu_vendor: "NVIDIA".into(),
        ultra_light_mode: false,
        has_vulkan: false,
    });
    assert!(!linux_nv_x11.wayland_dmabuf_disabled);
    assert_eq!(linux_nv_x11.backend, GpuBackend::OpenGl);

    let linux_amd_wl = probe_gpu_policy(&GpuProbeInput {
        os: "linux".into(),
        session_type: "wayland".into(),
        gpu_vendor: "AMD Radeon".into(),
        ultra_light_mode: false,
        has_vulkan: true,
    });
    assert!(!linux_amd_wl.wayland_dmabuf_disabled);

    // ULTRA_LIGHT forces Software2D & 0 WebGL contexts on every OS
    let ultra = probe_gpu_policy(&GpuProbeInput {
        os: "macos".into(),
        session_type: "aqua".into(),
        gpu_vendor: "Apple M4".into(),
        ultra_light_mode: true,
        has_vulkan: false,
    });
    assert_eq!(ultra.backend, GpuBackend::Software2D);
    assert_eq!(ultra.webgl_contexts_cap, 0);

    let mac = probe_gpu_policy(&GpuProbeInput {
        os: "macos".into(),
        session_type: "aqua".into(),
        gpu_vendor: "Apple M4".into(),
        ultra_light_mode: false,
        has_vulkan: false,
    });
    assert_eq!(mac.backend, GpuBackend::Metal);

    let win = probe_gpu_policy(&GpuProbeInput {
        os: "windows".into(),
        session_type: "win32".into(),
        gpu_vendor: "Intel".into(),
        ultra_light_mode: false,
        has_vulkan: false,
    });
    assert_eq!(win.backend, GpuBackend::DirectX12);
}

#[test]
fn test_keychain_validation_isolation_and_constant_time_compare() {
    assert_eq!(os_keychain_backend("windows"), KeychainBackend::WindowsCredentialManager);
    assert_eq!(os_keychain_backend("macos"), KeychainBackend::MacOsKeychain);
    assert_eq!(os_keychain_backend("linux"), KeychainBackend::LinuxSecretService);
    assert_eq!(os_keychain_backend("freebsd"), KeychainBackend::Unsupported);

    let mut kc = MemoryKeychain::default();
    assert!(matches!(kc.set_secret("", "acct", "tok"), Err(KeychainError::InvalidIdentifier(_))));
    assert!(matches!(kc.set_secret("svc", "ac\0ct", "tok"), Err(KeychainError::InvalidIdentifier(_))));
    assert!(matches!(kc.set_secret("svc", "acct", ""), Err(KeychainError::InvalidSecret(_))));
    assert!(matches!(
        kc.set_secret("svc", "acct", &"x".repeat(16 * 1024 + 1)),
        Err(KeychainError::InvalidSecret(_))
    ));

    kc.set_secret("vajra", "openai", "sk-first").expect("store first");
    kc.set_secret("vajra", "anthropic", "sk-second").expect("store second");
    assert_eq!(kc.get_secret("vajra", "openai").expect("get"), "sk-first");
    assert_eq!(kc.get_secret("vajra", "anthropic").expect("get"), "sk-second");
    kc.delete_secret("vajra", "openai").expect("delete");
    assert_eq!(kc.get_secret("vajra", "openai"), Err(KeychainError::NotFound));
    assert_eq!(kc.delete_secret("vajra", "openai"), Err(KeychainError::NotFound));
    assert_eq!(kc.get_secret("vajra", "anthropic").expect("isolated"), "sk-second");

    // Constant-time token comparison including >=256 byte length mismatch
    assert!(constant_time_eq(b"secret-token", b"secret-token"));
    assert!(!constant_time_eq(b"secret-token", b"secret-tokeo"));
    assert!(!constant_time_eq(b"a", &vec![b'a'; 257]));
    assert!(constant_time_eq(b"", b""));
}

#[test]
fn test_workspace_jail_and_port_pinned_loopback_origin() {
    let base = std::env::temp_dir().join("vd_s401_jail_test");
    let sub = base.join("proj");
    let _ = fs::remove_dir_all(&base);
    fs::create_dir_all(&sub).expect("create temp sub");

    assert!(jail_workspace_dir(Some("proj"), &base).is_ok());
    assert!(jail_workspace_dir(None, &base).is_ok());
    assert!(jail_workspace_dir(Some(".."), &base).is_err());
    assert!(jail_workspace_dir(Some("proj\0bad"), &base).is_err());
    assert!(jail_workspace_dir(Some("missing_dir"), &base).is_err());

    let _ = fs::remove_dir_all(&base);

    assert!(is_allowed_loopback_origin("http://127.0.0.1:41900", 41900));
    assert!(is_allowed_loopback_origin("http://localhost:41900", 41900));
    assert!(!is_allowed_loopback_origin("http://127.0.0.1:41901", 41900));
    assert!(!is_allowed_loopback_origin("https://127.0.0.1:41900", 41900));
    assert!(!is_allowed_loopback_origin("http://127.0.0.1.evil.com:41900", 41900));
    assert!(!is_allowed_loopback_origin("http://127.0.0.1@evil.com:41900", 41900));
    assert!(!is_allowed_loopback_origin("http://127.0.0.1:41900/", 41900));
    assert!(!is_allowed_loopback_origin("http://127.0.0.1:0", 0));
}
