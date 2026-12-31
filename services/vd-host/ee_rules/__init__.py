"""Deterministic Pint + Z3 + pypdfium2 EE verification rules (S7.02.a-c)."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RuleFinding:
    rule_id: str
    code: str
    severity: str  # "error" | "warning"
    target: str
    message: str
    remediation: str
    uncertainty_band: str = "exact"
    details: dict[str, Any] | None = None
