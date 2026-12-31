"""S8.05 — HIL probes (`probe-rs`/RTT, `PyVISA`, `libsigrok`, `OpenOCD` BSDL) & pogo Test-Jig PCB generator."""

from __future__ import annotations

import importlib.metadata
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError


def probe_hil_tools(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    out = {
        "probe_rs": probe_external_engine("probe_rs", (".vd-runtime/probe-rs/probe-rs.exe", ".vd-runtime/probe-rs/probe-rs"), allow_path_fallback=allow_path_fallback, path_name="probe-rs"),
        "sigrok_cli": probe_external_engine("sigrok_cli", (".vd-runtime/sigrok/sigrok-cli.exe", ".vd-runtime/sigrok/sigrok-cli"), allow_path_fallback=allow_path_fallback, path_name="sigrok-cli"),
        "openocd": probe_external_engine("openocd", (".vd-runtime/openocd/bin/openocd.exe", ".vd-runtime/openocd/bin/openocd"), allow_path_fallback=allow_path_fallback, path_name="openocd"),
    }
    try:
        ver = importlib.metadata.version("pyvisa")
        out["pyvisa"] = {"engine_id": "pyvisa", "available": True, "error_code": None, "version": ver}
    except importlib.metadata.PackageNotFoundError:
        out["pyvisa"] = {"engine_id": "pyvisa", "available": False, "error_code": "ENGINE_UNAVAILABLE", "version": None}
    return out


def generate_pogo_test_jig_spec(
    test_points: list[dict[str, Any]],  # {id, net, x_nm, y_nm, diameter_nm}
    *,
    min_pitch_nm: int = 1_270_000,  # 50 mil pogo pin minimum pitch
) -> dict[str, Any]:
    """Validate test-point pitch & emit deterministic pogo-pin Test-Jig PCB fixture spec."""
    if not test_points:
        raise AdapterError("INVALID_SCHEMA", "At least one test point required for pogo jig")
    seen_ids: set[str] = set()
    for i, tp in enumerate(test_points):
        tid = str(tp["id"])
        if tid in seen_ids:
            raise AdapterError("INVALID_SCHEMA", f"Duplicate test point id {tid!r}")
        seen_ids.add(tid)
        for j in range(i + 1, len(test_points)):
            other = test_points[j]
            dx = int(tp["x_nm"]) - int(other["x_nm"])
            dy = int(tp["y_nm"]) - int(other["y_nm"])
            if dx * dx + dy * dy < min_pitch_nm * min_pitch_nm:
                raise AdapterError(
                    "INVALID_SCHEMA",
                    f"POGO_PITCH_TOO_TIGHT: {tid} <-> {other['id']} below {min_pitch_nm} nm",
                )
    return {
        "ok": True,
        "fixture_kind": "pogo_bed_of_nails",
        "pin_count": len(test_points),
        "min_pitch_nm": min_pitch_nm,
        "pins": [
            {
                "id": str(tp["id"]),
                "net": str(tp["net"]),
                "x_nm": int(tp["x_nm"]),
                "y_nm": int(tp["y_nm"]),
                "drill_nm": max(700_000, int(tp.get("diameter_nm", 900_000))),
            }
            for tp in sorted(test_points, key=lambda t: str(t["id"]))
        ],
    }
