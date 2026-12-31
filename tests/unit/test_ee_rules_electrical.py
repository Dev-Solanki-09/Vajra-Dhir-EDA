"""Strict, zero-mock S7.02.a unit tests for Pint electrical & MLCC DC-bias rules."""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from ee_rules.electrical import (  # noqa: E402
    check_digital_driver_conflicts,
    check_i2c_pullup_rise_time,
    check_mlcc_dc_bias,
    check_resistor_power_derating,
    check_series_passive_voltage_propagation,
    mlcc_effective_ratio,
)


def test_series_passive_voltage_propagation_and_derating() -> None:
    # 5.0V source - 0.3V drop = 4.7V into 3.6V AbsMax pin -> ERROR
    errs = check_series_passive_voltage_propagation(5.0, 0.3, 3.6, "U1.PA0")
    assert [f.code for f in errs] == ["ERR_OVERVOLTAGE_PIN"]
    # 3.45V into 3.6V AbsMax -> exceeds 90% derating (3.24V) -> WARNING
    warns = check_series_passive_voltage_propagation(3.45, 0.0, 3.6, "U1.PA1")
    assert [f.code for f in warns] == ["VOLTAGE_DERATING_MARGIN"]
    # Clean 3.3V - 0.2V = 3.1V <= 3.24V -> PASS
    assert check_series_passive_voltage_propagation(3.3, 0.2, 3.6, "U1.PA2") == []


def test_mlcc_dc_bias_collapse_and_overvoltage() -> None:
    assert mlcc_effective_ratio("C0G", 9.0, 10.0) == pytest.approx(0.99)
    assert mlcc_effective_ratio("X5R", 8.0, 10.0) < mlcc_effective_ratio("X7R", 8.0, 10.0)

    # X5R 10 uF rated 6.3V biased at 5.0V (79% bias!) collapses below 5 uF
    bad = check_mlcc_dc_bias("C1", "X5R", 10.0, 5.0, 6.3, min_effective_uf=5.0)
    codes = {f.code for f in bad}
    assert "MLCC_VOLTAGE_DERATING" in codes
    assert "MLCC_DC_BIAS_COLLAPSE" in codes

    # Overvoltage
    ov = check_mlcc_dc_bias("C2", "X7R", 10.0, 12.0, 10.0, min_effective_uf=2.0)
    assert any(f.code == "MLCC_OVERVOLTAGE" for f in ov)

    # Clean 10 uF X7R rated 25V @ 5.0V (20% bias) retains > 8 uF
    assert check_mlcc_dc_bias("C3", "X7R", 10.0, 5.0, 25.0, min_effective_uf=5.0) == []


def test_resistor_power_i2c_risetime_and_driver_conflicts() -> None:
    # 12V across 100 ohm = 1.44W >> 0.125W derated limit
    assert [f.code for f in check_resistor_power_derating("R1", 100.0, 12.0, 0.25)] == ["RESISTOR_POWER_EXCEEDED"]
    # 3.3V across 10k = 1.09 mW << 0.0625W
    assert check_resistor_power_derating("R2", 10_000.0, 3.3, 0.125) == []

    # I2C 10k pull-up * 100 pF * 0.8473 = 847.3 ns > 300 ns Fast-Mode
    assert [f.code for f in check_i2c_pullup_rise_time("I2C_SDA", 10_000.0, 100.0)] == ["I2C_RISE_TIME_TOO_SLOW"]
    # 2.2k pull-up * 100 pF * 0.8473 = 186.4 ns <= 300 ns
    assert check_i2c_pullup_rise_time("I2C_SDA", 2_200.0, 100.0) == []

    # Multi-driver, PWR_OUT short, floating input
    conflicts = check_digital_driver_conflicts(
        {
            "+3V3": [("U1.OUT", "PWR_OUT"), ("U2.OUT", "PWR_OUT")],
            "BUS": [("U3.TX", "OUTPUT"), ("U4.TX", "OUTPUT")],
            "RST": [("U5.NRST", "INPUT")],
            "OK": [("U6.TX", "OUTPUT"), ("U7.RX", "INPUT")],
        }
    )
    assert {f.code for f in conflicts} == {"PWR_OUT_CONFLICT", "MULTI_DRIVER_CONFLICT", "FLOATING_INPUT_PIN"}
