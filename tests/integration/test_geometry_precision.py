#!/usr/bin/env python3
"""
Phase 2.3.1 property/boundary tests for deterministic i64 nm <-> mm geometry conversion.
"""

from __future__ import annotations

import math
import pathlib
import random
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "vd-daemon" / "src"))

from kicad_bridge import MAX_BOARD_COORD_NM, deg_to_mdeg, mdeg_to_deg_str, mm_to_nm, nm_to_mm_str  # noqa: E402


def test_nm_mm_roundtrip_exact_and_property_samples() -> None:
    rng = random.Random(20261201)
    edge_nms = [
        0,
        1,
        -1,
        5,
        -5,
        123_456,
        -987_654,
        1_000_000,
        -1_000_000,
        50_000_001,
        10_000_000_000,     # +10 meters
        -10_000_000_000,    # -10 meters
        MAX_BOARD_COORD_NM,
        -MAX_BOARD_COORD_NM,
    ]
    for _ in range(500):
        edge_nms.append(rng.randint(-10_000_000_000, 10_000_000_000))

    for nm in edge_nms:
        s = nm_to_mm_str(nm)
        rt = mm_to_nm(s)
        assert rt == nm, f"Roundtrip drift for {nm} nm -> {s!r} -> {rt} nm"


def test_decimal_precision_no_ieee754_drift() -> None:
    # Classic float drift numbers stay exact at 1 nm resolution
    assert mm_to_nm("0.1") == 100_000
    assert mm_to_nm("1.000001") == 1_000_001
    assert mm_to_nm("2.345678") == 2_345_678
    assert mm_to_nm("-42.000009") == -42_000_009
    assert deg_to_mdeg(45.125) == 45_125
    assert deg_to_mdeg(float(mdeg_to_deg_str(123456))) == 123456


def test_geometry_overflow_and_non_finite_guards() -> None:
    for bad in (float("nan"), float("inf"), float("-inf"), "NaN", "inf", True, "abc"):
        with pytest.raises(ValueError):
            mm_to_nm(bad)  # type: ignore[arg-type]

    with pytest.raises(OverflowError):
        mm_to_nm((MAX_BOARD_COORD_NM // 1_000_000) + 1)
    with pytest.raises(OverflowError):
        mm_to_nm(-((MAX_BOARD_COORD_NM // 1_000_000) + 1))
    assert math.isfinite(float(nm_to_mm_str(10_000_000_000)))
