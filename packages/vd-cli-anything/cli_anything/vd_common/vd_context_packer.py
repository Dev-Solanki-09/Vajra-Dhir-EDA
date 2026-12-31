"""Token-bounded (~200-450 tokens) hardware context packers for agent harnesses."""

from __future__ import annotations

import json
import math
from typing import Any, Dict, Iterable, List, Tuple

DEFAULT_MAX_TOKENS = 450


def estimate_tokens(text: str) -> int:
    """Conservative token estimator matching both whitespace words and ~4 chars/token."""
    if not text:
        return 0
    return max(len(text.split()), (len(text) + 3) // 4)


def _trim_items_to_budget(
    header: Dict[str, Any],
    list_key: str,
    items: List[Any],
    *,
    max_tokens: int,
) -> Dict[str, Any]:
    budget = max(64, int(max_tokens))
    total = len(items)
    lo, hi = 0, len(items)
    best: List[Any] = []
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = dict(header)
        candidate[list_key] = items[:mid]
        candidate["total_count"] = total
        if mid < total:
            candidate["truncated"] = True
        tok = estimate_tokens(json.dumps(candidate, sort_keys=True))
        if tok <= budget:
            best = items[:mid]
            lo = mid + 1
        else:
            hi = mid - 1

    out = dict(header)
    out[list_key] = best
    out["total_count"] = total
    if len(best) < total:
        out["truncated"] = True
    return out


def pack_board_summary(board_state: Dict[str, Any], *, max_tokens: int = DEFAULT_MAX_TOKENS) -> Dict[str, Any]:
    nets = list(board_state.get("nets", []))
    comps = list(board_state.get("components", []))
    compact_nets = [
        {"name": n.get("name"), "mv": n.get("voltage_mv")} if isinstance(n, dict) else n
        for n in nets
    ]
    header = {
        "kind": "board_summary",
        "board": board_state.get("board", "unknown"),
        "rev_id": board_state.get("rev_id", 0),
        "component_count": len(comps),
        "net_count": len(nets),
    }
    return _trim_items_to_budget(header, "nets", compact_nets, max_tokens=max_tokens)


def pack_subsystem(
    board_state: Dict[str, Any],
    subsystem_id: str,
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> Dict[str, Any]:
    comps = [
        {"ref": c.get("ref"), "x_nm": c.get("x_nm"), "y_nm": c.get("y_nm")}
        for c in board_state.get("components", [])
        if isinstance(c, dict) and str(c.get("subsystem", "")).lower() == subsystem_id.lower()
    ]
    header = {
        "kind": "subsystem",
        "board": board_state.get("board", "unknown"),
        "rev_id": board_state.get("rev_id", 0),
        "subsystem": subsystem_id,
    }
    return _trim_items_to_budget(header, "components", comps, max_tokens=max_tokens)


def pack_neighborhood_5mm(
    board_state: Dict[str, Any],
    center: Tuple[int, int] | str,
    *,
    radius_nm: int = 5_000_000,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> Dict[str, Any]:
    comps_all = [c for c in board_state.get("components", []) if isinstance(c, dict)]
    if isinstance(center, str):
        match = next((c for c in comps_all if str(c.get("ref", "")) == center), None)
        cx, cy = (int(match.get("x_nm", 0)), int(match.get("y_nm", 0))) if match else (0, 0)
    else:
        cx, cy = int(center[0]), int(center[1])

    neighbors: List[Dict[str, Any]] = []
    for c in comps_all:
        x_nm = int(c.get("x_nm", 0))
        y_nm = int(c.get("y_nm", 0))
        dist_nm = math.hypot(x_nm - cx, y_nm - cy)
        if dist_nm <= float(radius_nm):
            neighbors.append({"ref": c.get("ref"), "x_nm": x_nm, "y_nm": y_nm, "d_nm": int(dist_nm)})
    neighbors.sort(key=lambda item: int(item["d_nm"]))

    header = {
        "kind": "neighborhood_5mm",
        "center_nm": [cx, cy],
        "radius_nm": int(radius_nm),
        "rev_id": board_state.get("rev_id", 0),
    }
    return _trim_items_to_budget(header, "neighbors", neighbors, max_tokens=max_tokens)


def pack_rev_diff(diff_payload: Iterable[Dict[str, Any]], *, max_tokens: int = DEFAULT_MAX_TOKENS) -> Dict[str, Any]:
    ops = [dict(op) for op in diff_payload]
    header = {"kind": "rev_diff"}
    return _trim_items_to_budget(header, "ops", ops, max_tokens=max_tokens)
