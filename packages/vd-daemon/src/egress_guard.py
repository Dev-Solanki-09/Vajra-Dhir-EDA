"""Fail-closed outbound egress & SSRF authority guard for NDA_AIRGAPPED mode."""

from __future__ import annotations

import ipaddress
import os
import urllib.parse
from typing import Optional


def is_airgap_enforced(dlp_tier: Optional[str] = None) -> bool:
    if (dlp_tier or "").strip().upper() == "NDA_AIRGAPPED":
        return True
    env_flag = os.environ.get("NDA_AIRGAPPED", "").strip().lower()
    return env_flag in ("1", "true", "yes")


def is_strict_loopback_url(target_url: str) -> bool:
    raw = (target_url or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return False
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    if parsed.username is not None or parsed.password is not None or "@" in (parsed.netloc or ""):
        return False
    host = (parsed.hostname or "").strip().rstrip(".").lower()
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_egress(target_url: str, *, dlp_tier: Optional[str] = None) -> None:
    if is_airgap_enforced(dlp_tier) and not is_strict_loopback_url(target_url):
        raise PermissionError(
            f"NDA_AIRGAP_VIOLATION: Egress blocked to '{target_url}' in NDA_AIRGAPPED mode."
        )
