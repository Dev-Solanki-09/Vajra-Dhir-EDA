"""Strict, zero-mock S8.01 tests: honest solver probes + Touchstone SVD passivity & reciprocity."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.circuit_rf import (  # noqa: E402
    check_sparam_passivity_and_reciprocity,
    parse_touchstone_snp,
    probe_circuit_rf_solvers,
)
from adapters.common import AdapterError  # noqa: E402


def test_circuit_rf_probes_are_honest() -> None:
    probes = probe_circuit_rf_solvers(allow_path_fallback=False)
    assert set(probes.keys()) == {"eecircuit_wasm", "xyce", "vacask", "qucs_s", "snp2le"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"


def test_touchstone_parser_svd_passivity_and_adversarial_rejections() -> None:
    s2p_ok = (
        "! Real passive lossy channel\n"
        "# GHZ S DB R 50\n"
        "1.0  -20.0 0.0  -3.0 -45.0  -3.0 -45.0  -20.0 0.0\n"
        "2.0  -18.0 0.0  -4.0 -90.0  -4.0 -90.0  -18.0 0.0\n"
    )
    parsed = parse_touchstone_snp(s2p_ok, n_ports=2)
    assert parsed["z0_ohm"] == 50.0
    assert parsed["freqs_hz"].tolist() == [1e9, 2e9]
    pr = check_sparam_passivity_and_reciprocity(parsed["s_params"])
    assert pr["passive"] is True
    assert pr["reciprocal"] is True
    assert pr["max_singular_value"] < 1.0

    # Active non-passive (+3 dB gain!) AND non-reciprocal MUST fail!
    s2p_bad = "# GHZ S DB R 50\n1.0  -20.0 0.0  3.0 0.0  -10.0 0.0  -20.0 0.0\n"
    bad = parse_touchstone_snp(s2p_bad, n_ports=2)
    pr_bad = check_sparam_passivity_and_reciprocity(bad["s_params"])
    assert pr_bad["passive"] is False
    assert pr_bad["reciprocal"] is False

    # Missing header, non-monotonic freq, NaN fail closed
    with pytest.raises(AdapterError):
        parse_touchstone_snp("1.0 0 0 0 0 0 0 0 0\n", n_ports=2)
    with pytest.raises(AdapterError):
        parse_touchstone_snp("# GHZ S RI R 50\n2.0 0 0 1 0 1 0 0 0\n1.0 0 0 1 0 1 0 0 0\n", n_ports=2)
    with pytest.raises(AdapterError):
        parse_touchstone_snp("# GHZ S RI R 50\n1.0 nan 0 1 0 1 0 0 0\n", n_ports=2)
