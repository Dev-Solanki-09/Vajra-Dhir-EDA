"""
Multi-Variant AVL Resolver & Fab CPL Rotation Normalizer (Phase 17 M-ACT-31).
"""

from __future__ import annotations

from typing import Any, Dict, List


def resolve_variant_bom(
    base_bom: List[Dict[str, Any]],
    variant_overrides: Dict[str, Dict[str, Any]],
    *,
    variant_name: str,
) -> Dict[str, Any]:
    """Resolve multi-variant BOM with DNP handling and AVL alternate selection."""
    resolved: List[Dict[str, Any]] = []
    dnp_refs: List[str] = []
    for item in base_bom:
        ref = str(item["refdes"])
        ov = variant_overrides.get(ref, {})
        dnp = bool(ov.get("dnp", item.get("dnp", False)))
        if dnp:
            dnp_refs.append(ref)
        mpn = str(ov.get("mpn", item["mpn"]))
        lcsc = str(ov.get("lcsc_id", item.get("lcsc_id", "")))
        avl = list(item.get("avl_alternates", []))
        if mpn != item["mpn"] and mpn not in [a.get("mpn") for a in avl]:
            raise ValueError(f"Unapproved variant MPN '{mpn}' for {ref} (not in AVL)")
        resolved.append({**item, "mpn": mpn, "lcsc_id": lcsc, "dnp": dnp})
    return {"variant": variant_name, "items": resolved, "dnp_refs": dnp_refs, "populated_count": len(resolved) - len(dnp_refs)}


def normalize_cpl_rotations(
    placements: List[Dict[str, Any]],
    *,
    package_offsets_mdeg: Dict[str, int] | None = None,
) -> List[Dict[str, Any]]:
    """Normalize pick-and-place CPL rotations into [0, 360000) mdeg with EMS Pin-1 offsets."""
    offsets = package_offsets_mdeg or {}
    out: List[Dict[str, Any]] = []
    for p in placements:
        pkg = str(p.get("package", ""))
        raw_mdeg = int(p.get("rot_mdeg", 0))
        offset = int(offsets.get(pkg, 0))
        norm_mdeg = (raw_mdeg + offset) % 360_000
        out.append({**p, "cpl_rot_mdeg": norm_mdeg, "cpl_rot_deg": round(norm_mdeg / 1000.0, 3)})
    return out
