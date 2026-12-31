"""Pytest entrypoints for golden determinism checks under tests/golden/."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_golden_module():
    target = Path(__file__).with_name("golden_determinism.py")
    spec = importlib.util.spec_from_file_location("golden_determinism", target)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_golden_canonical_sha256_order_independent() -> None:
    mod = _load_golden_module()
    mod.test_canonical_sha256_is_order_independent_for_dicts()


def test_golden_canonical_bytes_repeatable_for_hwir_i64_nm() -> None:
    mod = _load_golden_module()
    payload_a = {"rev": 1, "coords_nm": {"x": 1_000_000, "y": -2_500_000}, "angle_mdeg": 90000}
    payload_b = {"angle_mdeg": 90000, "coords_nm": {"y": -2_500_000, "x": 1_000_000}, "rev": 1}
    assert mod.canonical_json_bytes(payload_a) == mod.canonical_json_bytes(payload_b)
    assert mod.canonical_sha256(payload_a) == mod.canonical_sha256(payload_b)
