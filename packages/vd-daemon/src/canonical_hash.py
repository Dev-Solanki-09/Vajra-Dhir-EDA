"""Canonical 100 nm-quantized semantic SHA-256 hashing preventing false gate resets."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Mapping

_GEOM_KEYS = frozenset({
    "x_nm",
    "y_nm",
    "x1_nm",
    "y1_nm",
    "x2_nm",
    "y2_nm",
    "width_nm",
    "height_nm",
    "drill_nm",
    "diameter_nm",
    "courtyard_w_nm",
    "courtyard_h_nm",
})

_NON_SEMANTIC_KEYS = frozenset({
    "updated_at",
    "updated_at_utc",
    "created_at",
    "created_at_utc",
    "comment_whitespace",
    "raw_sexpr",
})


def quantize_nm(value_nm: int | float, *, grid_nm: int = 100) -> int:
    """Round signed nanometer coordinate to nearest `grid_nm` (default 100 nm)."""
    g = int(grid_nm)
    if g <= 1:
        return int(round(value_nm))
    return int(round(float(value_nm) / g)) * g


def _canonicalize_value(obj: Any, *, grid_nm: int) -> Any:
    if isinstance(obj, Mapping):
        out: Dict[str, Any] = {}
        for k in sorted(obj.keys(), key=lambda x: str(x)):
            ks = str(k)
            if ks in _NON_SEMANTIC_KEYS:
                continue
            v = obj[k]
            if ks in _GEOM_KEYS and isinstance(v, (int, float)):
                out[ks] = quantize_nm(v, grid_nm=grid_nm)
            else:
                out[ks] = _canonicalize_value(v, grid_nm=grid_nm)
        return out
    if isinstance(obj, list):
        items = [_canonicalize_value(x, grid_nm=grid_nm) for x in obj]
        return sorted(items, key=lambda x: json.dumps(x, sort_keys=True, separators=(",", ":")))
    return obj


def canonical_semantic_sha256(board_state: Mapping[str, Any], *, grid_nm: int = 100) -> str:
    """
    Compute deterministic SHA-256 over a `grid_nm`-quantized semantic board projection.

    Strips non-semantic metadata (timestamps, formatting) and sorts entities so
    harmless KiCad decimal-mm round-trip jitter never invalidates G2..G8 receipts.
    """
    canon = _canonicalize_value(dict(board_state), grid_nm=grid_nm)
    encoded = json.dumps(canon, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
