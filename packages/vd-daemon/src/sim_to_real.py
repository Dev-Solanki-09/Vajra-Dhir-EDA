"""Sim-to-Real Closed-Loop Calibration comparing Oscilloscope CSV Telemetry vs ngspice Metrics (<200 LOC)."""

from __future__ import annotations

import csv
import io
import statistics
from typing import Any, Dict, List


def calibrate_sim_to_real(
    *,
    sim_metrics: Dict[str, Any],
    scope_csv_text: str = "",
    measured_samples_v: List[float] | None = None,
    load_current_a: float = 1.0,
) -> Dict[str, Any]:
    """Compares bench scope/DMM captures against ngspice output & estimates real parasitic deltas."""
    samples: List[float] = list(measured_samples_v or [])
    if scope_csv_text.strip():
        reader = csv.reader(io.StringIO(scope_csv_text.strip()))
        for row in reader:
            if not row:
                continue
            try:
                val = float(row[-1])
                samples.append(val)
            except ValueError:
                continue

    if len(samples) < 2:
        return {
            "ok": False,
            "error_code": "INSUFFICIENT_MEASURED_SAMPLES",
            "epistemic_class": "UNKNOWN",
            "message": "Provide at least 2 measured voltage samples or oscilloscope CSV rows.",
        }

    meas_mean = statistics.fmean(samples)
    meas_min = min(samples)
    meas_max = max(samples)
    meas_ripple_mv = round((meas_max - meas_min) * 1000.0, 2)

    sim_mean = float(sim_metrics.get("mean_v", meas_mean))
    sim_ripple = float(sim_metrics.get("ripple_mv_pp", meas_ripple_mv))

    dc_err_pct = round(abs(meas_mean - sim_mean) / max(0.1, abs(sim_mean)) * 100.0, 2)
    ripple_delta_mv = round(meas_ripple_mv - sim_ripple, 2)
    est_extra_esr_mohm = round(max(0.0, ripple_delta_mv / max(0.05, load_current_a)), 2)

    return {
        "ok": True,
        "epistemic_class": "EMPIRICALLY_MEASURED",
        "sample_count": len(samples),
        "measured": {
            "mean_v": round(meas_mean, 4),
            "min_v": round(meas_min, 4),
            "max_v": round(meas_max, 4),
            "ripple_mv_pp": meas_ripple_mv,
        },
        "simulated": {
            "mean_v": round(sim_mean, 4),
            "ripple_mv_pp": round(sim_ripple, 2),
        },
        "calibration_delta": {
            "dc_error_pct": dc_err_pct,
            "ripple_delta_mv_pp": ripple_delta_mv,
            "estimated_unmodeled_esr_mohm": est_extra_esr_mohm,
        },
        "within_10pct_tolerance": dc_err_pct <= 10.0,
    }
