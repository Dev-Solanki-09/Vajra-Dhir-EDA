"""Strict, zero-mock S8.05 tests: real Z3 pinmux -> C/Rust HAL sync, pogo Test-Jig pitch & HIL probes."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.common import AdapterError  # noqa: E402
from adapters.hil import generate_pogo_test_jig_spec, probe_hil_tools  # noqa: E402
from ee_rules.pinmux_codegen import (  # noqa: E402
    generate_board_pins_c_header,
    generate_board_pins_rust,
    solve_pinmux_z3,
)


def test_z3_pinmux_bijection_and_synced_c_rust_codegen() -> None:
    signals = {
        "I2C_SDA": ["GPIO4", "GPIO5"],
        "I2C_SCL": ["GPIO4", "GPIO5"],
        "SPI_MOSI": ["GPIO11", "GPIO12"],
        "SPI_SCK": ["GPIO11", "GPIO12"],
    }
    assign = solve_pinmux_z3(signals, locked_pins={"I2C_SDA": "GPIO4"})
    assert assign["I2C_SDA"] == "GPIO4"
    assert assign["I2C_SCL"] == "GPIO5"
    assert len(set(assign.values())) == 4  # Strictly conflict-free!

    c_hdr = generate_board_pins_c_header(assign, project_tag="ESP32_PROD")
    rs_mod = generate_board_pins_rust(assign)
    for sig, pin in assign.items():
        assert f'#define PIN_{sig} "{pin}"' in c_hdr
        assert f'pub const PIN_{sig}: &str = "{pin}";' in rs_mod

    # UNSAT: 3 signals fighting over 2 pins MUST fail closed!
    with pytest.raises(AdapterError) as exc:
        solve_pinmux_z3({"A": ["P1", "P2"], "B": ["P1", "P2"], "C": ["P1", "P2"]})
    assert "PINMUX_UNSAT" in exc.value.message


def test_pogo_test_jig_pitch_and_hil_probes() -> None:
    probes = probe_hil_tools(allow_path_fallback=False)
    assert set(probes.keys()) == {"probe_rs", "sigrok_cli", "openocd", "pyvisa"}
    for info in probes.values():
        if not info["available"]:
            assert info["error_code"] == "ENGINE_UNAVAILABLE"

    spec = generate_pogo_test_jig_spec(
        [
            {"id": "TP1", "net": "+3V3", "x_nm": 0, "y_nm": 0},
            {"id": "TP2", "net": "GND", "x_nm": 2_540_000, "y_nm": 0},
        ]
    )
    assert spec["ok"] is True and spec["pin_count"] == 2

    # Too close (< 1.27 mm / 50 mil) MUST fail closed!
    with pytest.raises(AdapterError) as exc:
        generate_pogo_test_jig_spec(
            [
                {"id": "TP1", "net": "+3V3", "x_nm": 0, "y_nm": 0},
                {"id": "TP2", "net": "GND", "x_nm": 1_000_000, "y_nm": 0},
            ]
        )
    assert "POGO_PITCH_TOO_TIGHT" in exc.value.message
