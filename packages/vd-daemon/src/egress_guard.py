"""Fail-closed outbound egress & SSRF authority guard for NDA_AIRGAPPED mode."""

from __future__ import annotations

import ipaddress
import os
import socket
import urllib.parse
from typing import Any, Optional

_ORIG_SOCKET_CONNECT = socket.socket.connect
_ORIG_CREATE_CONNECTION = socket.create_connection
_AIRGAP_PATCHED = False


def is_airgap_enforced(dlp_tier: Optional[str] = None) -> bool:
    if (dlp_tier or "").strip().upper() == "NDA_AIRGAPPED":
        return True
    env_flag = os.environ.get("NDA_AIRGAPPED", "").strip().lower()
    return env_flag in ("1", "true", "yes")


def is_strict_loopback_host(host: str) -> bool:
    clean = (host or "").strip().rstrip(".").lower()
    if not clean:
        return False
    if clean == "localhost":
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def is_strict_loopback_url(target_url: str) -> bool:
    raw = (target_url or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return False
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    if parsed.username is not None or parsed.password is not None or "@" in (parsed.netloc or ""):
        return False
    return is_strict_loopback_host(parsed.hostname or "")


def check_egress(target_url: str, *, dlp_tier: Optional[str] = None) -> None:
    if is_airgap_enforced(dlp_tier) and not is_strict_loopback_url(target_url):
        raise PermissionError(
            f"NDA_AIRGAP_VIOLATION: Egress blocked to '{target_url}' in NDA_AIRGAPPED mode."
        )


def _is_allowed_socket_address(family: int, address: object) -> bool:
    af_unix = getattr(socket, "AF_UNIX", None)
    if af_unix is not None and family == af_unix:
        return True
    if isinstance(address, str):
        if address.startswith("\\\\.\\pipe\\") or address.startswith("/"):
            return True
        return is_strict_loopback_host(address)
    if isinstance(address, tuple) and len(address) >= 1:
        return is_strict_loopback_host(str(address[0]))
    return False


def enforce_airgap(*, dlp_tier: Optional[str] = None) -> None:
    """Lock telemetry environment variables and patch outbound sockets in NDA_AIRGAPPED mode."""
    global _AIRGAP_PATCHED
    os.environ["CLI_HUB_NO_ANALYTICS"] = "1"
    os.environ["ATO_TELEMETRY"] = "0"
    os.environ["POSTHOG_DISABLED"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["SENTRY_DSN"] = ""
    os.environ["OTEL_TRACES_EXPORTER"] = "none"
    os.environ["OTEL_METRICS_EXPORTER"] = "none"
    os.environ["OTEL_LOGS_EXPORTER"] = "none"
    os.environ["OTEL_SDK_DISABLED"] = "true"

    if not is_airgap_enforced(dlp_tier) or _AIRGAP_PATCHED:
        return

    def _guarded_connect(self: socket.socket, address: Any) -> None:
        if is_airgap_enforced() and not _is_allowed_socket_address(self.family, address):
            raise PermissionError(
                f"NDA_AIRGAP_VIOLATION: Outbound socket connect blocked to '{address}'."
            )
        return _ORIG_SOCKET_CONNECT(self, address)

    def _guarded_create_connection(address: tuple[str, int], *args: Any, **kwargs: Any) -> socket.socket:
        host = address[0] if isinstance(address, tuple) and len(address) >= 1 else ""
        if is_airgap_enforced() and not is_strict_loopback_host(str(host)):
            raise PermissionError(
                f"NDA_AIRGAP_VIOLATION: Outbound create_connection blocked to '{address}'."
            )
        return _ORIG_CREATE_CONNECTION(address, *args, **kwargs)

    socket.socket.connect = _guarded_connect  # type: ignore[method-assign,assignment]
    socket.create_connection = _guarded_create_connection  # type: ignore[assignment]
    _AIRGAP_PATCHED = True
