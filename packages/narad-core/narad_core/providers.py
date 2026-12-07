"""
Multi-Provider Airgap-Aware Router for Narad v0.0.1.
Enforces NDA_AIRGAPPED -> loopback 127.0.0.1:11434 Ollama only; blocks external TCP.
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, Optional

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_DEFAULT_OLLAMA_ENDPOINT = "http://127.0.0.1:11434"


def route_provider(
    *,
    dlp_tier: str = "NDA_AIRGAPPED",
    provider: str = "ollama",
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    tier = (dlp_tier or "NDA_AIRGAPPED").strip().upper()
    prov = (provider or "ollama").strip().lower()
    endpoint = (base_url or (_DEFAULT_OLLAMA_ENDPOINT if prov in ("ollama", "local") else "")).strip()

    if tier == "NDA_AIRGAPPED":
        if prov not in ("ollama", "local", "deterministic_offline"):
            raise PermissionError(f"NDA_AIRGAP_VIOLATION: External provider '{prov}' blocked in NDA_AIRGAPPED tier")
        if endpoint:
            parsed = urllib.parse.urlparse(endpoint if "://" in endpoint else f"http://{endpoint}")
            host = (parsed.hostname or "").lower()
            if host not in _LOOPBACK_HOSTS:
                raise PermissionError(f"NDA_AIRGAP_VIOLATION: Non-loopback endpoint '{endpoint}' blocked")
        return {
            "provider": "ollama" if prov in ("ollama", "local") else prov,
            "endpoint": endpoint or _DEFAULT_OLLAMA_ENDPOINT,
            "model": model or "qwen2.5-coder:7b",
            "airgap_enforced": True,
        }

    return {
        "provider": prov,
        "endpoint": endpoint,
        "model": model or "",
        "airgap_enforced": False,
    }
