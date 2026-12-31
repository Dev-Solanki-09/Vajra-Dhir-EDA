"""S8.03.c — Remote OpenFOAM v2612 chtMultiRegion adapter (strict SSH/key-only guard)."""

from __future__ import annotations

import re
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError

_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def probe_openfoam(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        "openfoam_v2612": probe_external_engine(
            "openfoam_v2612",
            (".vd-runtime/openfoam/foamRun.exe", ".vd-runtime/openfoam/bin/foamRun"),
            allow_path_fallback=allow_path_fallback,
            path_name="foamRun",
        )
    }


def validate_remote_openfoam_job(
    host: str,
    regions: list[str],
    *,
    key_only_auth: bool = True,
    target_version: str = "v2612",
) -> dict[str, Any]:
    """Validate remote OpenFOAM v2612 chtMultiRegion burst job contract fail-closed."""
    if not key_only_auth:
        raise AdapterError("EGRESS_BLOCKED_NDA", "Remote CFD burst requires key-only SSH/Tailscale authentication")
    if not _SAFE_HOST_RE.match(host.strip()):
        raise AdapterError("INVALID_SCHEMA", f"Invalid remote CFD hostname {host!r}")
    if target_version != "v2612":
        raise AdapterError("TOOL_VERSION_MISMATCH", f"Expected OpenFOAM v2612, got {target_version!r}")
    if len(regions) < 2 or not all(re.match(r"^[A-Za-z0-9_]+$", r) for r in regions):
        raise AdapterError("INVALID_SCHEMA", "chtMultiRegion requires >= 2 valid region names (e.g. fluid + solid)")
    return {"ok": True, "host": host.strip(), "solver": "chtMultiRegionFoam", "version": target_version, "regions": regions}
