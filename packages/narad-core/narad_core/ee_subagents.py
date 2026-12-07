"""
6 Specialized EE Subagents for Narad v0.0.1:
  - Narad-Architect (datasheet_researcher)
  - Narad-Circuit (circuit_architect)
  - Narad-Layout (placement_agent / PCBRouteAgent)
  - Narad-Physics (verification_agent)
  - Narad-Auditor (verification_agent, ADR-005 isolated)
  - Narad-BringUp (firmware_agent)
All operate strictly over structured HW-IR & live 12+4 MCP v2 dispatch.
"""

from __future__ import annotations

import pathlib
import sqlite3
import sys
from typing import Any, Dict, List, Optional

from .subagents import delegate_task

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _REPO_ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

EE_SUBAGENT_SPECS = (
    ("Narad-Architect", "datasheet_researcher", "hw_inspect", "Architecture & BOM/datasheet inspection"),
    ("Narad-Circuit", "circuit_architect", "hw_compile", "Schematic & netlist compilation"),
    ("Narad-Layout", "placement_agent", "hw_layout", "PCB placement, courtyards, and routing check"),
    ("Narad-Physics", "verification_agent", "hw_simulate", "SPICE/PDN/thermal physics verification"),
    ("Narad-Auditor", "verification_agent", "hw_verify", "ADR-005 isolated DRC/ERC audit"),
    ("Narad-BringUp", "firmware_agent", "hw_firmware", "HAL pinmux & firmware co-sim verification"),
)

EE_SUBAGENT_NAMES = tuple(s[0] for s in EE_SUBAGENT_SPECS)


def run_6_ee_subagents(
    *,
    con: Optional[sqlite3.Connection],
    goal: str = "Verify hardware design",
) -> Dict[str, Any]:
    import mcp_live_server

    agent_results: List[Dict[str, Any]] = []
    for name, role, verb, desc in EE_SUBAGENT_SPECS:
        def _run_one(r: str, t: str, _v: str = verb, _n: str = name) -> Dict[str, Any]:
            # ADR-005: Narad-Auditor runs strictly isolated read-only verification without shared scratchpad
            res = mcp_live_server.dispatch_mcp_tool(
                _v,
                {"agent_role": r, "isolated_auditor": _n == "Narad-Auditor"},
                con=con,
                principal="agent",
            )
            return {
                "name": _n,
                "verb": _v,
                "ok": res.get("error_code") not in ("NOT_IMPLEMENTED", "AGENT_CAPABILITY_DENIED"),
                "evidence_source": res.get("evidence_source", _v),
                "summary": res,
            }

        out = delegate_task(
            role=role,
            task=f"{desc}: {goal}",
            depth=1,
            max_depth=2,
            runner=_run_one,
        )
        agent_results.append(out)

    return {
        "ok": all(a.get("ok") for a in agent_results),
        "agents": agent_results,
        "auditor_isolated": True,
    }
