"""
Worst-Case Circuit Analysis (WCCA): EVA + RSS + Monte Carlo (Phase 13 M-ACT-27).
"""

from __future__ import annotations

import math
import random
from typing import Any, Callable, Dict, List


def run_wcca(
    eval_fn: Callable[[Dict[str, float]], float],
    params: List[Dict[str, Any]],
    *,
    spec_min: float,
    spec_max: float,
    delta_t_c: float = 0.0,
    mc_trials: int = 500,
    seed: int = 20261204,
) -> Dict[str, Any]:
    """
    Execute Extreme Value Analysis (EVA), Root-Sum-Square (RSS), and seeded
    Monte Carlo (MC) over `eval_fn(values)`.
    Each param dict: {name, nominal, tol_pct, tempco_ppm_c?, aging_pct?}.
    """
    nom_map = {p["name"]: float(p["nominal"]) for p in params}
    nom_out = float(eval_fn(nom_map))

    # Effective fractional tolerance per parameter
    frac_tol: Dict[str, float] = {}
    for p in params:
        base_tol = abs(float(p.get("tol_pct", 0.0))) / 100.0
        temp_tol = abs(float(p.get("tempco_ppm_c", 0.0))) * 1e-6 * abs(delta_t_c)
        aging_tol = abs(float(p.get("aging_pct", 0.0))) / 100.0
        frac_tol[p["name"]] = base_tol + temp_tol + aging_tol

    # 1. Extreme Value Analysis (all 2^N corners for N <= 10, else coordinate extremes)
    n = len(params)
    eva_min = nom_out
    eva_max = nom_out
    if n <= 10:
        for mask in range(1 << n):
            sample = {}
            for idx, p in enumerate(params):
                nm = p["name"]
                sign = 1.0 if (mask & (1 << idx)) else -1.0
                sample[nm] = nom_map[nm] * (1.0 + sign * frac_tol[nm])
            val = float(eval_fn(sample))
            eva_min = min(eva_min, val)
            eva_max = max(eva_max, val)
    else:
        for p in params:
            nm = p["name"]
            for sign in (-1.0, 1.0):
                sample = dict(nom_map)
                sample[nm] = nom_map[nm] * (1.0 + sign * frac_tol[nm])
                val = float(eval_fn(sample))
                eva_min = min(eva_min, val)
                eva_max = max(eva_max, val)

    # 2. Root-Sum-Square (RSS) via central finite differences
    rss_sq = 0.0
    for p in params:
        nm = p["name"]
        dx = nom_map[nm] * frac_tol[nm]
        if dx == 0.0:
            continue
        hi = dict(nom_map)
        lo = dict(nom_map)
        hi[nm] += dx
        lo[nm] -= dx
        half_swing = 0.5 * (float(eval_fn(hi)) - float(eval_fn(lo)))
        rss_sq += half_swing * half_swing
    rss_delta = math.sqrt(rss_sq)

    # 3. Monte Carlo (3-sigma = frac_tol)
    rng = random.Random(seed)
    mc_samples: List[float] = []
    for _ in range(max(10, mc_trials)):
        sample = {}
        for p in params:
            nm = p["name"]
            sigma = (nom_map[nm] * frac_tol[nm]) / 3.0
            sample[nm] = nom_map[nm] + (rng.gauss(0.0, sigma) if sigma > 0 else 0.0)
        mc_samples.append(float(eval_fn(sample)))
    mc_samples.sort()
    mc_mean = sum(mc_samples) / len(mc_samples)
    mc_var = sum((x - mc_mean) ** 2 for x in mc_samples) / max(1, len(mc_samples) - 1)
    mc_std = math.sqrt(mc_var)
    p01 = mc_samples[max(0, int(0.01 * (len(mc_samples) - 1)))]
    p99 = mc_samples[min(len(mc_samples) - 1, int(0.99 * (len(mc_samples) - 1)))]
    cpk = (
        min((spec_max - mc_mean) / (3.0 * mc_std), (mc_mean - spec_min) / (3.0 * mc_std))
        if mc_std > 0
        else (99.0 if spec_min <= mc_mean <= spec_max else 0.0)
    )

    return {
        "nominal": nom_out,
        "spec_min": spec_min,
        "spec_max": spec_max,
        "eva": {
            "min": eva_min,
            "max": eva_max,
            "passed": spec_min <= eva_min and eva_max <= spec_max,
        },
        "rss": {
            "min": nom_out - rss_delta,
            "max": nom_out + rss_delta,
            "delta": rss_delta,
            "passed": spec_min <= (nom_out - rss_delta) and (nom_out + rss_delta) <= spec_max,
        },
        "monte_carlo": {
            "trials": len(mc_samples),
            "mean": mc_mean,
            "std": mc_std,
            "p01": p01,
            "p99": p99,
            "cpk": round(cpk, 3),
            "passed": spec_min <= p01 and p99 <= spec_max and cpk >= 1.33,
        },
    }
