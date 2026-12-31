"""Strict, zero-mock S7.01 tests for atopile (>=0.15.9) adapter & unidirectional pinmap.json reconciler."""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.atopile import (  # noqa: E402
    AtopileAdapter,
    parse_ato_dag_and_beautify,
    probe_atopile,
    reconcile_pinmap_unidirectional,
)
from adapters.common import AdapterError  # noqa: E402


def _sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_probe_atopile_is_honest_and_disables_telemetry() -> None:
    info = probe_atopile(allow_path_fallback=False)
    assert info["telemetry_disabled"] is True
    if not info["available"]:
        assert info["error_code"] in {"ENGINE_UNAVAILABLE", "ENGINE_CRASHED", "ENGINE_TIMEOUT", "TOOL_VERSION_MISMATCH"}
        with pytest.raises(AdapterError) as exc:
            AtopileAdapter(allow_path_fallback=False)
        assert exc.value.error_code == info["error_code"]
    else:
        adapter = AtopileAdapter(allow_path_fallback=False)
        env = adapter.build_env({"ATO_TELEMETRY": "1"})
        assert env["ATO_TELEMETRY"] == "0"


def test_reverse_gui_pin_swap_never_modifies_ato_source_and_enforces_guards(tmp_path: pathlib.Path) -> None:
    ato_src = tmp_path / "design.ato"
    ato_content = (
        'from "generics/resistors.ato" import Resistor\n'
        "module App:\n"
        "    mcu = new MCU\n"
        "    r_pull = new Resistor\n"
        "    mcu.i2c_sda ~ r_pull.p1\n"
    )
    ato_src.write_text(ato_content, encoding="utf-8")
    original_sha = _sha256(ato_src)

    pinmap = tmp_path / "pinmap.json"
    pinmap.write_text(
        json.dumps(
            {
                "rev": 3,
                "pins": [
                    {"pin": "GPIO4", "signal": "I2C_SDA", "bank": "IO_A", "is_power": False, "locked": False},
                    {"pin": "GPIO5", "signal": "I2C_SCL", "bank": "IO_A", "is_power": False, "locked": False},
                    {"pin": "GPIO18", "signal": "SPI_MOSI", "bank": "IO_B", "is_power": False, "locked": False},
                    {"pin": "VDD3V3", "signal": "+3V3", "bank": "IO_A", "is_power": True, "locked": False},
                    {"pin": "GPIO0", "signal": "BOOT", "bank": "IO_A", "is_power": False, "locked": True},
                ],
            }
        ),
        encoding="utf-8",
    )

    # Valid same-bank swap updates pinmap.json ONLY; .ato stays byte-identical!
    res = reconcile_pinmap_unidirectional(ato_src, pinmap, [("GPIO4", "GPIO5")])
    assert res["ok"] is True
    assert res["ato_untouched"] is True
    assert res["ato_sha256_before"] == original_sha
    assert res["ato_sha256_after"] == original_sha
    assert _sha256(ato_src) == original_sha
    assert ato_src.read_text(encoding="utf-8") == ato_content
    assert res["pinmap_rev"] == 4

    updated = json.loads(pinmap.read_text(encoding="utf-8"))
    by_pin = {p["pin"]: p["signal"] for p in updated["pins"]}
    assert by_pin["GPIO4"] == "I2C_SCL"
    assert by_pin["GPIO5"] == "I2C_SDA"
    assert updated["ato_source_sha256"] == original_sha

    # Human-locked pin swap rejected with KERNEL_LOCK_VIOLATION (pinmap unchanged!)
    with pytest.raises(AdapterError) as exc_lock:
        reconcile_pinmap_unidirectional(ato_src, pinmap, [("GPIO4", "GPIO0")])
    assert exc_lock.value.error_code == "KERNEL_LOCK_VIOLATION"

    # Cross-bank swap rejected fail-closed
    with pytest.raises(AdapterError) as exc_bank:
        reconcile_pinmap_unidirectional(ato_src, pinmap, [("GPIO4", "GPIO18")])
    assert "PIN_SWAP_FORBIDDEN" in exc_bank.value.message

    # Power pin swap rejected fail-closed
    with pytest.raises(AdapterError) as exc_pwr:
        reconcile_pinmap_unidirectional(ato_src, pinmap, [("GPIO4", "VDD3V3")])
    assert "PIN_SWAP_FORBIDDEN" in exc_pwr.value.message

    # .ato STILL byte-for-byte untouched after every rejected attempt!
    assert _sha256(ato_src) == original_sha


def test_ato_sugiyama_beautifier_layout_and_cycle_rejection() -> None:
    ato = (
        'from "power/buck.ato" import Buck3V3\n'
        "module Top:\n"
        "    psu = new Buck3V3\n"
        "    mcu = new ESP32\n"
        "    led = new Led\n"
        "    psu.out ~ mcu.vdd\n"
        "    mcu.gpio ~ led.anode\n"
    )
    layout = parse_ato_dag_and_beautify(ato)
    pos = {p["id"]: p for p in layout["positions"]}
    assert pos["psu"]["layer"] < pos["mcu"]["layer"] < pos["led"]["layer"]
    assert pos["psu"]["x_px"] < pos["mcu"]["x_px"] < pos["led"]["x_px"]
    assert len(layout["edges"]) == 2

    # Cycle rejected strictly
    cyc = "module C:\n    a = new X\n    b = new Y\n    a.p ~ b.p\n    b.q ~ a.q\n"
    with pytest.raises(AdapterError) as exc_cyc:
        parse_ato_dag_and_beautify(cyc)
    assert "CYCLE_DETECTED" in exc_cyc.value.message
