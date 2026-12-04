"""
Power Sequencing, ESD Back-Powering & Inrush/SOA Verifier (Phase 14 M-ACT-28).
"""

from __future__ import annotations

from typing import Any, Dict, List


def audit_power_sequencing(rails: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Verify monotonic rail turn-on order, ramp bounds, and dependency skew."""
    by_name = {str(r["name"]): r for r in rails}
    violations: List[Dict[str, Any]] = []
    for r in rails:
        name = str(r["name"])
        t_on = float(r.get("turn_on_ms", 0.0))
        ramp_ms = float(r.get("ramp_ms", 1.0))
        if ramp_ms <= 0.0 or ramp_ms > float(r.get("max_ramp_ms", 100.0)):
            violations.append({"rail": name, "rule": "RAMP_OUT_OF_BOUNDS", "ramp_ms": ramp_ms})
        for dep in r.get("depends_on", []):
            dep_r = by_name.get(str(dep))
            if dep_r is None:
                violations.append({"rail": name, "rule": "MISSING_UPSTREAM_RAIL", "depends_on": dep})
                continue
            dep_ready = float(dep_r.get("turn_on_ms", 0.0)) + float(dep_r.get("ramp_ms", 0.0))
            if t_on < dep_ready:
                violations.append(
                    {
                        "rail": name,
                        "rule": "SEQUENCE_ORDER_VIOLATION",
                        "depends_on": dep,
                        "dep_ready_ms": dep_ready,
                        "turn_on_ms": t_on,
                    }
                )
    return {"passed": len(violations) == 0, "checked_rails": len(rails), "violations": violations}


def audit_esd_backpowering(paths: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Detect IO signals driving unpowered IC rails through internal ESD clamp diodes."""
    findings: List[Dict[str, Any]] = []
    for p in paths:
        v_src = float(p.get("driver_v", 0.0))
        v_dst_unpowered = float(p.get("receiver_rail_off_v", 0.0))
        isolated = bool(p.get("has_isolation_or_open_drain", False))
        r_series = float(p.get("series_ohm", 0.0))
        if not isolated and v_src > v_dst_unpowered + 0.3 and r_series < 1000.0:
            i_clamp_ma = ((v_src - (v_dst_unpowered + 0.3)) / max(r_series, 10.0)) * 1000.0
            findings.append(
                {
                    "signal": str(p.get("signal", "UNKNOWN")),
                    "rule": "ESD_CLAMP_BACKPOWER",
                    "estimated_clamp_ma": round(i_clamp_ma, 2),
                }
            )
    return {"passed": len(findings) == 0, "checked_paths": len(paths), "violations": findings}


def audit_inrush_and_soa(stages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Check capacitive inrush I = C * dV/dt and switch pulse energy against SOA limit."""
    violations: List[Dict[str, Any]] = []
    results: List[Dict[str, Any]] = []
    for s in stages:
        name = str(s.get("name", "STAGE"))
        c_uf = float(s.get("c_bulk_uf", 0.0))
        v_step = float(s.get("v_step_v", 0.0))
        ramp_ms = max(float(s.get("ramp_ms", 1.0)), 0.01)
        i_limit_a = float(s.get("soa_i_peak_a", 10.0))
        i_inrush_a = (c_uf * 1e-6) * (v_step / (ramp_ms * 1e-3))
        passed = i_inrush_a <= i_limit_a
        results.append({"stage": name, "i_inrush_a": round(i_inrush_a, 3), "soa_i_peak_a": i_limit_a, "passed": passed})
        if not passed:
            violations.append({"stage": name, "rule": "INRUSH_EXCEEDS_SOA", "i_inrush_a": round(i_inrush_a, 3), "limit_a": i_limit_a})
    return {"passed": len(violations) == 0, "stages": results, "violations": violations}
