"""
Strict 7-Layer `.vd-board/` Digital Twin Validator.
Bans bare-pad footprints (requires F.CrtYd, F.SilkS, F.Fab) and enforces 1:1 pin-pad bijection.
"""

from __future__ import annotations

from typing import Any, Dict, Set

_REQUIRED_FOOTPRINT_LAYERS = frozenset({"F.CrtYd", "F.SilkS", "F.Fab"})


def validate_board_pack(pack: Dict[str, Any]) -> Dict[str, Any]:
    bid = str(pack.get("board_id") or "").strip()
    if not bid:
        raise ValueError("INVALID_BOARD_PACK: missing board_id")
    outline = pack.get("outline_mm")
    if not isinstance(outline, (list, tuple)) or len(outline) != 2 or outline[0] <= 0 or outline[1] <= 0:
        raise ValueError(f"INVALID_BOARD_PACK: '{bid}' invalid outline_mm")

    rails = pack.get("electrical_rails")
    if not isinstance(rails, list) or not rails:
        raise ValueError(f"INVALID_BOARD_PACK: '{bid}' missing electrical_rails")

    pins = pack.get("pins") or []
    pads = pack.get("pads") or []
    if not pins or not pads:
        raise ValueError(f"INVALID_BOARD_PACK: '{bid}' missing pins or pads")

    pin_nums: Set[str] = {str(p.get("number")) for p in pins}
    pad_nums: Set[str] = {str(p.get("number")) for p in pads}
    if len(pins) != len(pads) or pin_nums != pad_nums:
        raise ValueError(
            f"PIN_PAD_BIJECTION: '{bid}' has {len(pins)} pins vs {len(pads)} pads (must be 1:1 bijection)"
        )

    pack_layers = set(pack.get("layers") or [])
    for pad in pads:
        pad_layers = set(pad.get("layers") or []) | pack_layers
        missing = _REQUIRED_FOOTPRINT_LAYERS - pad_layers
        if missing:
            raise ValueError(
                f"BARE_PAD_FORBIDDEN: '{bid}' pad {pad.get('number')} missing required layers {sorted(missing)}"
            )

    if not str(pack.get("firmware_target") or "").strip():
        raise ValueError(f"INVALID_BOARD_PACK: '{bid}' missing firmware_target")

    return {
        "valid": True,
        "board_id": bid,
        "pin_count": len(pins),
        "pad_count": len(pads),
        "rails_count": len(rails),
    }
