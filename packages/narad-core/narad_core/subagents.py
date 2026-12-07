"""
Isolated Subagent Delegation (`delegate_task`) for Narad v0.0.1.
Enforces least-privilege role scoping, _auth_principal='agent', and recursion depth cap.
"""

from __future__ import annotations

from typing import Any, Callable, Dict

ALLOWED_SUBAGENT_ROLES = frozenset({
    "datasheet_researcher",
    "circuit_architect",
    "schematic_agent",
    "placement_agent",
    "routing_agent",
    "verification_agent",
    "release_agent",
    "firmware_agent",
})


def delegate_task(
    *,
    role: str,
    task: str,
    depth: int = 1,
    max_depth: int = 2,
    runner: Callable[[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    if depth > max_depth:
        raise RecursionError(f"Subagent delegation depth {depth} exceeds max_depth={max_depth}")
    clean_role = role.strip().lower()
    if clean_role not in ALLOWED_SUBAGENT_ROLES:
        raise ValueError(f"Unknown or unprivileged subagent role '{role}'")
    result = runner(clean_role, task)
    return {
        "ok": bool(result.get("ok", True)),
        "role": clean_role,
        "_auth_principal": "agent",
        "depth": depth,
        **result,
    }
