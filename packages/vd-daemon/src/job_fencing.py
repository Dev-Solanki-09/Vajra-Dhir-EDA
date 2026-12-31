"""Generation-token (`base_rev`) fencing for async solvers, routers, SPICE & FEM jobs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class AsyncJobFence:
    job_id: str
    base_rev: int


def evaluate_job_result(
    fence: AsyncJobFence,
    *,
    current_rev: int,
    payload: Any,
) -> Dict[str, Any]:
    """
    Accept an async job result ONLY when `fence.base_rev == current_rev`.

    Otherwise drop cleanly with `STALE_JOB_DROPPED` so background workers never
    paint stale heatmaps or routing onto moved/undone copper.
    """
    if int(fence.base_rev) != int(current_rev):
        return {
            "accepted": False,
            "status": "stale_dropped",
            "error_code": "STALE_JOB_DROPPED",
            "job_id": fence.job_id,
            "job_base_rev": int(fence.base_rev),
            "current_rev": int(current_rev),
        }
    return {
        "accepted": True,
        "status": "applied",
        "job_id": fence.job_id,
        "job_base_rev": int(fence.base_rev),
        "current_rev": int(current_rev),
        "payload": payload,
    }
