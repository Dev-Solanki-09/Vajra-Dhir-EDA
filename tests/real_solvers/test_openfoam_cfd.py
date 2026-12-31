"""Strict, zero-mock S8.03.c tests: OpenFOAM v2612 probe + key-only remote burst contract."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.openfoam_cfd import probe_openfoam, validate_remote_openfoam_job  # noqa: E402


def test_openfoam_probe_and_remote_job_guards() -> None:
    info = probe_openfoam(allow_path_fallback=False)["openfoam_v2612"]
    if not info["available"]:
        assert info["error_code"] == "ENGINE_UNAVAILABLE"

    ok = validate_remote_openfoam_job("cfd-node-01.tailnet", ["fluid", "pcb_solid"], key_only_auth=True, target_version="v2612")
    assert ok["solver"] == "chtMultiRegionFoam"

    with pytest.raises(AdapterError) as exc_auth:
        validate_remote_openfoam_job("cfd-node-01", ["fluid", "solid"], key_only_auth=False)
    assert exc_auth.value.error_code == "EGRESS_BLOCKED_NDA"

    with pytest.raises(AdapterError) as exc_ver:
        validate_remote_openfoam_job("cfd-node-01", ["fluid", "solid"], target_version="v2406")
    assert exc_ver.value.error_code == "TOOL_VERSION_MISMATCH"

    with pytest.raises(AdapterError):
        validate_remote_openfoam_job("bad host; rm -rf /", ["fluid", "solid"])
