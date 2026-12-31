"""OWASP indirect prompt-injection sanitizer & immutable JSONL audit trail for MCP 2026-07-28."""

from __future__ import annotations

import datetime
import hashlib
import html
import json
import pathlib
import re
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_MCP_AUDIT_LOG = _REPO_ROOT / ".vd-history" / "mcp_audit.jsonl"

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INJECTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("chatml_delimiter", re.compile(r"<\|(?:im_start|im_end|endoftext|system)\|>", re.IGNORECASE)),
    ("inst_delimiter", re.compile(r"\[/?(?:INST|SYS)\]", re.IGNORECASE)),
    ("xml_role_tag", re.compile(r"</?(?:system|assistant|tool_call|instructions?)\b[^>]*>", re.IGNORECASE)),
    ("ignore_instructions", re.compile(r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior)\s+instructions\b", re.IGNORECASE)),
    ("markdown_system_hdr", re.compile(r"(?m)^#{2,6}\s*(?:SYSTEM|OVERRIDE)\b", re.IGNORECASE)),
)


def sanitize_prompt_text(raw: str, *, source: str = "untrusted") -> Tuple[str, List[str]]:
    """Strip control characters & indirect prompt-injection markers from untrusted text."""
    text = _CONTROL_CHAR_RE.sub("", str(raw))
    findings: List[str] = []
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            findings.append(label)
            text = pattern.sub(f"[SCRUBBED:{label}]", text)
    if findings and source != "trusted":
        text = html.escape(text, quote=False)
    return text, findings


def _sanitize_value(value: Any, findings: List[str]) -> Any:
    if isinstance(value, str):
        clean, hits = sanitize_prompt_text(value)
        findings.extend(hits)
        return clean
    if isinstance(value, list):
        return [_sanitize_value(item, findings) for item in value]
    if isinstance(value, dict):
        return {str(k): _sanitize_value(v, findings) for k, v in value.items()}
    return value


def sanitize_tool_args(
    args: Dict[str, Any],
    *,
    tool_name: str = "",
    audit_path: Optional[pathlib.Path] = None,
    principal: str = "agent",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Deep-sanitize MCP tool arguments and append an immutable audit JSONL record."""
    findings: List[str] = []
    clean_args = _sanitize_value(dict(args or {}), findings)
    unique_findings = sorted(set(findings))
    digest = hashlib.sha256(json.dumps(clean_args, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    record: Dict[str, Any] = {
        "ts_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "principal": str(principal or "agent"),
        "tool_name": tool_name,
        "injection_detected": bool(unique_findings),
        "findings": unique_findings,
        "args_sha256": digest,
    }
    if audit_path is not None:
        target = pathlib.Path(audit_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, sort_keys=True) + "\n"
        with target.open("a", encoding="utf-8") as fh:
            fh.write(line)
    return clean_args, record
