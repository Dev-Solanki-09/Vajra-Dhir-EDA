"""Epistemic Truth Engine — enforces UNKNOWN != SAFE and structured EvidenceRecords (<300 LOC)."""

from __future__ import annotations
import logging

import os
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple


def _new_uuidv7() -> str:
    if hasattr(uuid, "uuid7"):
        return str(uuid.uuid7())
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rb = bytearray(os.urandom(10))
    rb[0] = (rb[0] & 0x0F) | 0x70
    rb[2] = (rb[2] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=ts_ms.to_bytes(6, "big") + bytes(rb)))

EPISTEMIC_CLASSES = frozenset({
    "MATHEMATICALLY_PROVEN",
    "NUMERICALLY_SIMULATED",
    "EMPIRICALLY_MEASURED",
    "MANUFACTURER_SPECIFIED",
    "INFERRED",
    "UNKNOWN",
    "FAILED",
})

SIGNOFF_TIERS = frozenset({
    "HARD_FAIL",
    "REQUIRED_FOR_SIGNOFF",
    "ADVISORY_UNKNOWN",
})


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    epistemic_class: str
    signoff_tier: str
    entity_refs: List[str]
    inputs_with_sources: Dict[str, str]
    method: str
    assumptions: List[str]
    operating_conditions: Dict[str, Any]
    confidence_tier: str
    upstream_artifact_sha256: str
    stale: bool = False
    message: str = ""

    def __post_init__(self) -> None:
        if self.epistemic_class not in EPISTEMIC_CLASSES:
            raise ValueError(f"Invalid epistemic_class: {self.epistemic_class}")
        if self.signoff_tier not in SIGNOFF_TIERS:
            raise ValueError(f"Invalid signoff_tier: {self.signoff_tier}")
        if self.epistemic_class == "UNKNOWN" and self.confidence_tier == "PASS":
            raise ValueError("EPISTEMIC_INVARIANT_VIOLATION: UNKNOWN can never yield PASS")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def make_evidence(
    *,
    epistemic_class: str,
    signoff_tier: str,
    entity_refs: List[str],
    inputs_with_sources: Dict[str, str],
    method: str,
    assumptions: List[str],
    operating_conditions: Dict[str, Any],
    confidence_tier: str,
    upstream_artifact_sha256: str,
    stale: bool = False,
    message: str = "",
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=f"ev-{_new_uuidv7()}",
        epistemic_class=epistemic_class,
        signoff_tier=signoff_tier,
        entity_refs=list(entity_refs),
        inputs_with_sources=dict(inputs_with_sources),
        method=method,
        assumptions=list(assumptions),
        operating_conditions=dict(operating_conditions),
        confidence_tier=confidence_tier,
        upstream_artifact_sha256=upstream_artifact_sha256,
        stale=bool(stale),
        message=message,
    )


def require_known_param(
    raw_value: Any,
    *,
    entity: str,
    param_name: str,
    source_hint: str,
    upstream_sha256: str,
    required_for_signoff: bool = True,
) -> Tuple[Optional[float], Optional[EvidenceRecord]]:
    """Returns typed float when explicitly specified; otherwise returns (None, UNKNOWN EvidenceRecord)."""
    if raw_value is not None and raw_value != "":
        try:
            return float(raw_value), None
        except (TypeError, ValueError):
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 109)

    rec = make_evidence(
        epistemic_class="UNKNOWN",
        signoff_tier="REQUIRED_FOR_SIGNOFF" if required_for_signoff else "ADVISORY_UNKNOWN",
        entity_refs=[entity],
        inputs_with_sources={param_name: "MISSING_IN_HWIR_AND_KG"},
        method="epistemic_parameter_check",
        assumptions=[],
        operating_conditions={},
        confidence_tier="UNKNOWN",
        upstream_artifact_sha256=upstream_sha256,
        message=f"Missing '{param_name}' on {entity}; specify in component params or link datasheet in {source_hint}.",
    )
    return None, rec


def summarize_evidence_gate(records: List[EvidenceRecord]) -> Dict[str, Any]:
    """Fail-closed signoff summary: UNKNOWN in REQUIRED_FOR_SIGNOFF or any HARD_FAIL blocks PASS."""
    hard_fails = [r for r in records if r.signoff_tier == "HARD_FAIL" or r.epistemic_class == "FAILED"]
    req_unknowns = [
        r for r in records
        if r.epistemic_class == "UNKNOWN" and r.signoff_tier == "REQUIRED_FOR_SIGNOFF"
    ]
    advisories = [
        r for r in records
        if r.epistemic_class == "UNKNOWN" and r.signoff_tier == "ADVISORY_UNKNOWN"
    ]
    stale_cnt = sum(1 for r in records if r.stale)
    signoff_eligible = len(hard_fails) == 0 and len(req_unknowns) == 0 and stale_cnt == 0
    return {
        "signoff_eligible": signoff_eligible,
        "verdict": "PASS" if signoff_eligible else ("FAIL" if hard_fails else "NEEDS_EVIDENCE"),
        "hard_fail_count": len(hard_fails),
        "required_unknown_count": len(req_unknowns),
        "advisory_unknown_count": len(advisories),
        "stale_evidence_count": stale_cnt,
        "total_records": len(records),
    }
