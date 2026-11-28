"""Pareto Multi-Candidate Design Space Exploration (Cost vs Efficiency vs Thermal vs BOM Risk) (<250 LOC)."""

from __future__ import annotations

from typing import Any, Dict, List


def _dominates(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """True if candidate `a` is strictly no worse in all objectives and strictly better in at least one."""
    # Objectives: minimize bom_cost_usd, minimize temp_rise_c, minimize bom_risk_score, maximize efficiency_pct
    no_worse = (
        a["bom_cost_usd"] <= b["bom_cost_usd"]
        and a["temp_rise_c"] <= b["temp_rise_c"]
        and a["bom_risk_score"] <= b["bom_risk_score"]
        and a["efficiency_pct"] >= b["efficiency_pct"]
    )
    strictly_better = (
        a["bom_cost_usd"] < b["bom_cost_usd"]
        or a["temp_rise_c"] < b["temp_rise_c"]
        or a["bom_risk_score"] < b["bom_risk_score"]
        or a["efficiency_pct"] > b["efficiency_pct"]
    )
    return no_worse and strictly_better


def evaluate_pareto_candidates(candidates: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    """Computes the exact non-dominated Pareto front over hardware architecture/component candidates."""
    if not candidates:
        candidates = [
            {"id": "cand-ldo-basic", "topology": "Linear LDO (AMS1117)", "bom_cost_usd": 0.28, "efficiency_pct": 66.0, "temp_rise_c": 42.5, "bom_risk_score": 1},
            {"id": "cand-buck-400k-x5r", "topology": "Sync Buck 400kHz + X5R Basic", "bom_cost_usd": 1.15, "efficiency_pct": 91.2, "temp_rise_c": 14.0, "bom_risk_score": 2},
            {"id": "cand-buck-500k-x7r", "topology": "Sync Buck 500kHz + X7R Automotive", "bom_cost_usd": 1.68, "efficiency_pct": 93.4, "temp_rise_c": 9.8, "bom_risk_score": 1},
            {"id": "cand-buck-slow-heavy", "topology": "Sync Buck Oversized Core", "bom_cost_usd": 2.40, "efficiency_pct": 92.8, "temp_rise_c": 10.5, "bom_risk_score": 3},
        ]

    normalized: List[Dict[str, Any]] = []
    for c in candidates:
        normalized.append({
            "id": str(c.get("id") or "cand"),
            "topology": str(c.get("topology") or "Candidate"),
            "bom_cost_usd": float(c.get("bom_cost_usd", 0.0)),
            "efficiency_pct": float(c.get("efficiency_pct", 0.0)),
            "temp_rise_c": float(c.get("temp_rise_c", 0.0)),
            "bom_risk_score": float(c.get("bom_risk_score", 0.0)),
        })

    pareto_front: List[Dict[str, Any]] = []
    dominated: List[Dict[str, Any]] = []
    for cand in normalized:
        if any(_dominates(other, cand) for other in normalized if other is not cand):
            dominated.append({**cand, "pareto_optimal": False})
        else:
            pareto_front.append({**cand, "pareto_optimal": True})

    return {
        "ok": True,
        "epistemic_class": "MATHEMATICALLY_PROVEN",
        "total_candidates": len(normalized),
        "pareto_optimal_count": len(pareto_front),
        "pareto_front": pareto_front,
        "dominated": dominated,
    }
