"""S8.04 — OSS-CAD-Suite Verilator / Yosys / SymbiYosys RTL adapter (honest probes)."""

from __future__ import annotations

from typing import Any

from adapters.circuit_rf import probe_external_engine


def probe_rtl_toolchain(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        "verilator": probe_external_engine("verilator", (".vd-runtime/oss-cad-suite/bin/verilator.exe", ".vd-runtime/oss-cad-suite/bin/verilator"), allow_path_fallback=allow_path_fallback, path_name="verilator"),
        "yosys": probe_external_engine("yosys", (".vd-runtime/oss-cad-suite/bin/yosys.exe", ".vd-runtime/oss-cad-suite/bin/yosys"), allow_path_fallback=allow_path_fallback, path_name="yosys"),
        "sby": probe_external_engine("sby", (".vd-runtime/oss-cad-suite/bin/sby.exe", ".vd-runtime/oss-cad-suite/bin/sby"), allow_path_fallback=allow_path_fallback, path_name="sby"),
    }
