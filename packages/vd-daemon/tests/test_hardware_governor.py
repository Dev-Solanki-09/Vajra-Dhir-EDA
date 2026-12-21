"""TDD tests for Task 3.5B: Cross-OS Hardware-Adaptive Resource Governor."""

from __future__ import annotations

import pathlib
import sys

_DAEMON_SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))


def test_ultra_light_triggered_on_legacy_4gb_geforce210() -> None:
    from hardware_governor import HostProfile, probe_host_profile

    prof = probe_host_profile(
        total_ram_gb=4.0,
        available_ram_gb=2.1,
        gpu_name="NVIDIA GeForce 210",
        gpu_vram_gb=0.5,
        software_gl=True,
        platform_name="win32",
    )
    assert prof["profile"] == HostProfile.ULTRA_LIGHT.value
    assert prof["webgl_max_contexts"] == 0
    assert prof["threejs_enabled"] is False
    assert prof["duckdb_memory_mb"] == 64
    assert prof["worker_slots"] == 1
    assert prof["cargo_build_jobs"] == 2
    assert prof["lsps_enabled"] is False
    assert prof["llm_mode"] == "deterministic_offline"
    assert "3D" in prof["ui_banner"] or "Ultra-Light" in prof["ui_banner"]


def test_standard_profile_on_16gb_rx9060xt_and_macos_metal() -> None:
    from hardware_governor import HostProfile, probe_host_profile, recommended_env

    win_amd = probe_host_profile(
        total_ram_gb=16.0,
        available_ram_gb=9.5,
        gpu_name="AMD Radeon RX 9060 XT",
        gpu_vram_gb=16.0,
        software_gl=False,
        platform_name="win32",
    )
    assert win_amd["profile"] == HostProfile.STANDARD.value
    assert win_amd["webgl_max_contexts"] == 2
    assert win_amd["cargo_build_jobs"] <= 4
    assert win_amd["max_heavy_solvers"] == 1
    assert win_amd["llm_backend_hint"] in ("vulkan", "rocm")
    assert recommended_env(win_amd)["CARGO_BUILD_JOBS"] == str(win_amd["cargo_build_jobs"])

    mac = probe_host_profile(
        total_ram_gb=16.0,
        available_ram_gb=10.0,
        gpu_name="Apple M3 Pro",
        gpu_vram_gb=12.0,
        software_gl=False,
        platform_name="darwin",
    )
    assert mac["profile"] == HostProfile.STANDARD.value
    assert mac["llm_backend_hint"] == "metal"


def test_light_and_heavy_lab_profiles_and_live_probe() -> None:
    from hardware_governor import HostProfile, probe_host_profile

    light = probe_host_profile(
        total_ram_gb=8.0,
        available_ram_gb=5.0,
        gpu_name="Intel Iris Xe",
        gpu_vram_gb=2.0,
        software_gl=False,
        platform_name="linux",
    )
    assert light["profile"] == HostProfile.LIGHT.value
    assert light["webgl_max_contexts"] == 1
    assert light["duckdb_memory_mb"] == 128

    heavy = probe_host_profile(
        total_ram_gb=64.0,
        available_ram_gb=48.0,
        gpu_name="AMD Radeon RX 7900 XTX",
        gpu_vram_gb=24.0,
        software_gl=False,
        platform_name="linux",
    )
    assert heavy["profile"] == HostProfile.HEAVY_LAB.value
    assert heavy["webgl_max_contexts"] == 3
    assert heavy["llm_mode"] == "full_6_role"

    # Real live host probe never crashes
    live = probe_host_profile()
    assert live["profile"] in {p.value for p in HostProfile}
    assert live["cargo_build_jobs"] >= 1
