"""Golden determinism utilities for Vajra-Dhir EDA v0.0.9 frontier execution."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize any JSON-compatible object deterministically."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    """Return the SHA-256 hex digest of a deterministically serialized object."""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def test_canonical_sha256_is_order_independent_for_dicts():
    a = {"z": 1, "a": {"y": 2, "x": 3}}
    b = {"a": {"x": 3, "y": 2}, "z": 1}
    assert canonical_sha256(a) == canonical_sha256(b)
