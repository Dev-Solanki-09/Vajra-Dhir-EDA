"""Strict, zero-mock S8.04 tests: honest Renode/Verilator probes + .resc validation."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.renode import REQUIRED_COSIM_SCENARIOS, probe_renode, validate_renode_script  # noqa: E402
from adapters.verilator import probe_rtl_toolchain  # noqa: E402


def test_renode_and_verilator_probes_honest_and_script_validation(tmp_path: pathlib.Path) -> None:
    assert len(REQUIRED_COSIM_SCENARIOS) == 8
    r = probe_renode(allow_path_fallback=False)
    if not r["available"]:
        assert r["error_code"] == "ENGINE_UNAVAILABLE"

    rtl = probe_rtl_toolchain(allow_path_fallback=False)
    assert set(rtl.keys()) == {"verilator", "yosys", "sby"}
    for info in rtl.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"

    good = tmp_path / "board.resc"
    good.write_text('mach create "esp32"\n', encoding="utf-8")
    assert validate_renode_script(good)["has_machine"] is True

    bad = tmp_path / "empty.resc"
    bad.write_text("# missing machine\n", encoding="utf-8")
    with pytest.raises(AdapterError):
        validate_renode_script(bad)
