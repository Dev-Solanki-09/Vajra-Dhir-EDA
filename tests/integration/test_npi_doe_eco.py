"""Strict, zero-mock S9.02.a tests: DOE A-D matrix, tamper-evident ECO hash chain, SPC/Cpk & FA pinning."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from npi_doe_eco import (  # noqa: E402
    EcoLedger,
    compute_spc_cpk,
    create_doe_build_matrix,
    pin_fa_photo_marker,
)


def test_doe_matrix_eco_hash_chain_tamper_detection_spc_and_fa() -> None:
    mat = create_doe_build_matrix(
        [{"leg": "A", "qty": 5}, {"leg": "B", "qty": 5}, {"leg": "C", "qty": 10}, {"leg": "D", "qty": 10}]
    )
    assert mat["total_units"] == 30
    with pytest.raises(AdapterError):
        create_doe_build_matrix([{"leg": "A", "qty": 5}, {"leg": "A", "qty": 3}])

    ledger = EcoLedger()
    ledger.append("ECO-001", "Swap R12 to 0.1% resistor", "engineer")
    ledger.append("ECO-002", "Add ESD TVS on USB-C", "engineer", gate8_approved=True)
    assert ledger.verify_chain() == (True, None)

    # Silent tampering inside internal entry MUST break chain verification!
    ledger._entries[0]["summary"] = "sneaky edit"
    ok, reason = ledger.verify_chain()
    assert ok is False and reason == "TAMPERED_ENTRY_AT_SEQ_1"

    # SPC/Cpk: tight centered distribution -> Cpk >= 1.33
    tight = compute_spc_cpk([3.30, 3.31, 3.29, 3.30, 3.305, 3.295], lsl=3.20, usl=3.40)
    assert tight["passed"] is True and tight["cpk"] > 3.0
    # Off-center drifting process -> fails Cpk >= 1.33
    drift = compute_spc_cpk([3.37, 3.39, 3.41, 3.38, 3.40], lsl=3.20, usl=3.40)
    assert drift["passed"] is False and drift["cpk"] < 1.33

    # FA photo marker pinning bounds check
    marker = pin_fa_photo_marker("a" * 64, "U1", 10_000_000, 12_000_000, 65_000_000, 56_000_000, "solder_bridge")
    assert marker["refdes"] == "U1"
    with pytest.raises(AdapterError):
        pin_fa_photo_marker("a" * 64, "U1", 70_000_000, 12_000_000, 65_000_000, 56_000_000, "solder_bridge")
