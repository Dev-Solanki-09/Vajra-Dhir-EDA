"""Cross-OS Hardware-Adaptive Resource Governor (Windows + Linux + macOS)."""

from __future__ import annotations
import logging

import ctypes
import enum
import os
import subprocess
import sys
from typing import Any, Dict, Optional, Tuple


class HostProfile(str, enum.Enum):
    ULTRA_LIGHT = "ULTRA_LIGHT"
    LIGHT = "LIGHT"
    STANDARD = "STANDARD"
    HEAVY_LAB = "HEAVY_LAB"


def _detect_ram_gb() -> Tuple[float, float]:
    try:
        import psutil  # type: ignore[import-not-found]

        vm = psutil.virtual_memory()
        return round(vm.total / (1024**3), 2), round(vm.available / (1024**3), 2)
    except Exception:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 27)

    if sys.platform == "win32":
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        ms = _MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(ms)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            return round(ms.ullTotalPhys / (1024**3), 2), round(ms.ullAvailPhys / (1024**3), 2)

    if sys.platform.startswith("linux") and os.path.isfile("/proc/meminfo"):
        total_kb = 0
        avail_kb = 0
        with open("/proc/meminfo", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail_kb = int(line.split()[1])
        if total_kb > 0:
            return round(total_kb / (1024**2), 2), round((avail_kb or total_kb // 2) / (1024**2), 2)

    if sys.platform == "darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=2).strip()
            tot = int(out) / (1024**3)
            return round(tot, 2), round(tot * 0.5, 2)
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 66)

    return 8.0, 4.0


def _detect_gpu_info(platform_name: str) -> Tuple[str, float, bool]:
    if platform_name == "darwin":
        return "Apple Silicon / Metal", 8.0, False
    if platform_name == "win32":
        try:
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object -First 1 Name,AdapterRAM | ConvertTo-Json -Compress",
                ],
                text=True,
                timeout=3,
            ).strip()
            import json

            info = json.loads(out)
            if isinstance(info, list) and info:
                info = info[0]
            name = str(info.get("Name") or "Unknown GPU")
            vram_gb = round(float(info.get("AdapterRAM") or 0) / (1024**3), 2)
            soft = vram_gb < 1.0 or "microsoft basic" in name.lower() or "geforce 210" in name.lower()
            return name, vram_gb, soft
        except Exception:
            return "Unknown Windows GPU", 1.0, False
    return "Generic GPU", 2.0, False


def _select_llm_backend_hint(platform_name: str, gpu_name: str, profile: HostProfile) -> str:
    if profile is HostProfile.ULTRA_LIGHT:
        return "none"
    if platform_name == "darwin":
        return "metal"
    low = gpu_name.lower()
    if "amd" in low or "radeon" in low or "intel" in low or "iris" in low or "arc" in low:
        return "vulkan" if platform_name == "win32" else "rocm"
    if "nvidia" in low or "geforce" in low or "rtx" in low:
        return "cuda"
    return "vulkan"


def probe_host_profile(
    *,
    total_ram_gb: Optional[float] = None,
    available_ram_gb: Optional[float] = None,
    gpu_name: Optional[str] = None,
    gpu_vram_gb: Optional[float] = None,
    software_gl: Optional[bool] = None,
    platform_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Probe host hardware and compute enforceable runtime resource limits."""
    plat = platform_name if platform_name is not None else sys.platform
    if total_ram_gb is None or available_ram_gb is None:
        det_tot, det_avail = _detect_ram_gb()
        tot = det_tot if total_ram_gb is None else float(total_ram_gb)
        avail = det_avail if available_ram_gb is None else float(available_ram_gb)
    else:
        tot = float(total_ram_gb)
        avail = float(available_ram_gb)

    if gpu_name is None or gpu_vram_gb is None or software_gl is None:
        det_name, det_vram, det_soft = _detect_gpu_info(plat)
        gname = det_name if gpu_name is None else str(gpu_name)
        gvram = det_vram if gpu_vram_gb is None else float(gpu_vram_gb)
        gsoft = det_soft if software_gl is None else bool(software_gl)
    else:
        gname = str(gpu_name)
        gvram = float(gpu_vram_gb)
        gsoft = bool(software_gl)

    if tot <= 6.0 or gvram < 1.0 or gsoft:
        prof = HostProfile.ULTRA_LIGHT
        limits: Dict[str, Any] = {
            "webgl_max_contexts": 0,
            "threejs_enabled": False,
            "duckdb_memory_mb": 64,
            "worker_slots": 1,
            "cargo_build_jobs": 2,
            "lsps_enabled": False,
            "lsp_idle_kill_sec": 0,
            "max_heavy_solvers": 1,
            "llm_mode": "deterministic_offline",
            "ui_banner": "Mode Ultra-Light: 3D WebGL disabled on low-RAM or pre-DX11/software-GL GPU.",
        }
    elif tot < 12.0:
        prof = HostProfile.LIGHT
        limits = {
            "webgl_max_contexts": 1,
            "threejs_enabled": True,
            "duckdb_memory_mb": 128,
            "worker_slots": 2,
            "cargo_build_jobs": 2,
            "lsps_enabled": True,
            "lsp_idle_kill_sec": 60,
            "max_heavy_solvers": 1,
            "llm_mode": "manual_or_local",
            "ui_banner": "",
        }
    elif tot < 32.0:
        prof = HostProfile.STANDARD
        limits = {
            "webgl_max_contexts": 2,
            "threejs_enabled": True,
            "duckdb_memory_mb": 256,
            "worker_slots": 4,
            "cargo_build_jobs": 4,
            "lsps_enabled": True,
            "lsp_idle_kill_sec": 60,
            "max_heavy_solvers": 1,
            "llm_mode": "airgap_compact_mode",
            "ui_banner": "",
        }
    else:
        prof = HostProfile.HEAVY_LAB
        limits = {
            "webgl_max_contexts": 3,
            "threejs_enabled": True,
            "duckdb_memory_mb": 256,
            "worker_slots": 8,
            "cargo_build_jobs": 8,
            "lsps_enabled": True,
            "lsp_idle_kill_sec": 120,
            "max_heavy_solvers": 4,
            "llm_mode": "full_6_role",
            "ui_banner": "",
        }

    return {
        "profile": prof.value,
        "platform": plat,
        "total_ram_gb": tot,
        "available_ram_gb": avail,
        "gpu_name": gname,
        "gpu_vram_gb": gvram,
        "software_gl": gsoft,
        "llm_backend_hint": _select_llm_backend_hint(plat, gname, prof),
        **limits,
    }


def recommended_env(profile_info: Dict[str, Any]) -> Dict[str, str]:
    """Return environment variable overrides enforcing the probed Resource Governor limits."""
    return {
        "CARGO_BUILD_JOBS": str(int(profile_info["cargo_build_jobs"])),
        "VD_HOST_PROFILE": str(profile_info["profile"]),
        "VD_DUCKDB_MEMORY_MB": str(int(profile_info["duckdb_memory_mb"])),
        "VD_MAX_HEAVY_SOLVERS": str(int(profile_info["max_heavy_solvers"])),
    }
