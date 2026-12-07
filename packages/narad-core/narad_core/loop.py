"""
Bounded Tool Loop for Narad v0.0.1:
  - Max turn limit & mid-loop cancellation event
  - Oscillation detector (identical or ping-pong tool call loops)
  - Durable pre-call budget.json cost cap enforcement
"""

from __future__ import annotations

import json
import pathlib
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: Dict[str, Any] = field(default_factory=dict)

    def fingerprint(self) -> str:
        return f"{self.name}:{json.dumps(self.args, sort_keys=True)}"


class NaradLoop:
    def __init__(
        self,
        *,
        max_turns: int = 12,
        oscillation_threshold: int = 3,
        budget_path: Optional[pathlib.Path] = None,
    ) -> None:
        self.max_turns = max(1, int(max_turns))
        self.oscillation_threshold = max(2, int(oscillation_threshold))
        self.budget_path = pathlib.Path(budget_path) if budget_path else None
        self.spent_usd: float = 0.0

    def _read_caps(self) -> tuple[float, float]:
        if not self.budget_path or not self.budget_path.is_file():
            return (5.0, 0.5)
        try:
            data = json.loads(self.budget_path.read_text(encoding="utf-8"))
            limits = data.get("limits") or {}
            return (
                float(limits.get("session_cost_cap_usd", 5.0)),
                float(limits.get("per_turn_cost_cap_usd", 0.5)),
            )
        except Exception:
            return (5.0, 0.5)

    def run_tool_sequence(
        self,
        calls: List[ToolCall],
        *,
        executor: Callable[[ToolCall], Dict[str, Any]],
        cancel_event: Optional[threading.Event] = None,
        estimated_cost_usd: float = 0.0,
    ) -> Dict[str, Any]:
        session_cap, turn_cap = self._read_caps()
        if estimated_cost_usd > turn_cap or (self.spent_usd + estimated_cost_usd) > session_cap:
            return {
                "status": "BUDGET_EXCEEDED",
                "spent_usd": self.spent_usd,
                "session_cap_usd": session_cap,
                "per_turn_cap_usd": turn_cap,
                "results": [],
            }

        results: List[Dict[str, Any]] = []
        recent_fps: List[str] = []

        for idx, tc in enumerate(calls[: self.max_turns]):
            if cancel_event is not None and cancel_event.is_set():
                return {"status": "CANCELLED", "turns_executed": idx, "results": results}

            fp = tc.fingerprint()
            recent_fps.append(fp)
            if recent_fps.count(fp) >= self.oscillation_threshold:
                return {
                    "status": "OSCILLATION_DETECTED",
                    "turns_executed": idx,
                    "oscillating_tool": tc.name,
                    "results": results,
                }

            res = executor(tc)
            results.append({"tool": tc.name, "result": res})
            self.spent_usd += estimated_cost_usd / max(1, len(calls))

        return {"status": "COMPLETED", "turns_executed": len(results), "results": results}
