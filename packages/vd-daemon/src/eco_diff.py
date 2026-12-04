"""
Semantic/Visual ECO Diffing & Hardware Bring-Up Runbook Generator (Phase 18 M-ACT-32).
"""

from __future__ import annotations

from typing import Any, Dict, List


def compute_semantic_eco_diff(
    before_entities: List[Dict[str, Any]],
    after_entities: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute semantic hardware diff (added, removed, moved_nm, lock_changes) + SVG overlay."""
    b_map = {str(e["refdes"]): e for e in before_entities}
    a_map = {str(e["refdes"]): e for e in after_entities}

    added = sorted(set(a_map) - set(b_map))
    removed = sorted(set(b_map) - set(a_map))
    moved: List[Dict[str, Any]] = []
    lock_changes: List[Dict[str, Any]] = []

    for ref in sorted(set(a_map) & set(b_map)):
        be, ae = b_map[ref], a_map[ref]
        dx = int(ae.get("x_nm", 0)) - int(be.get("x_nm", 0))
        dy = int(ae.get("y_nm", 0)) - int(be.get("y_nm", 0))
        drot = int(ae.get("rot_mdeg", 0)) - int(be.get("rot_mdeg", 0))
        if dx != 0 or dy != 0 or drot != 0:
            moved.append({"refdes": ref, "dx_nm": dx, "dy_nm": dy, "drot_mdeg": drot})
        if bool(be.get("locked", False)) != bool(ae.get("locked", False)):
            lock_changes.append({"refdes": ref, "before": bool(be.get("locked", False)), "after": bool(ae.get("locked", False))})

    svg_rects = [
        f'<rect x="{int(a_map[r].get("x_nm", 0)) / 1e6:.2f}" y="{int(a_map[r].get("y_nm", 0)) / 1e6:.2f}" width="2" height="2" fill="#3D7EC7"/>'
        for r in added
    ]
    svg_overlay = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{"".join(svg_rects)}</svg>'
    return {
        "has_changes": bool(added or removed or moved or lock_changes),
        "added": added,
        "removed": removed,
        "moved": moved,
        "lock_changes": lock_changes,
        "svg_overlay": svg_overlay,
    }


def generate_bringup_runbook(rails: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Generate smoke-free lab bring-up checklist (rail short checks, current-limited PSU ramp)."""
    steps: List[Dict[str, Any]] = []
    for idx, r in enumerate(rails, start=1):
        v_nom = float(r["nominal_v"])
        i_lim_a = float(r.get("current_limit_a", 0.25))
        steps.append(
            {
                "step": idx,
                "rail": str(r["name"]),
                "dmm_short_min_ohm": float(r.get("min_cold_ohm", 10.0)),
                "psu_current_limit_a": i_lim_a,
                "expected_v_min": round(v_nom * 0.95, 3),
                "expected_v_max": round(v_nom * 1.05, 3),
                "max_ripple_mvpp": float(r.get("max_ripple_mvpp", 50.0)),
            }
        )
    return {"schema_version": "vd.bringup_runbook.v1", "rail_count": len(steps), "steps": steps}
