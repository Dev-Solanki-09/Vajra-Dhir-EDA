"""M-ACT-05 (M-CRIT-11) regression tests: strict loopback URL authority check in egress_guard & providers."""

from __future__ import annotations

import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import egress_guard  # noqa: E402
from agent.providers import validate_provider_airgap  # noqa: E402


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://localhost.attacker.tld/v1",
        "http://127.0.0.1.nip.io:11434",
        "http://user@127.0.0.1:11434",
        "http://user:pass@localhost:11434",
        "https://api.openai.com/v1",
        "http://169.254.169.254/latest/meta-data",
        "http://0.0.0.0:8080",
        "file:///etc/passwd",
        "",
    ],
)
def test_airgap_rejects_ssrf_and_external_urls(bad_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NDA_AIRGAPPED", "1")
    assert egress_guard.is_strict_loopback_url(bad_url) is False
    with pytest.raises(PermissionError, match="NDA_AIRGAP_VIOLATION"):
        egress_guard.check_egress(bad_url)
    with pytest.raises(PermissionError, match="NDA_AIRGAP_VIOLATION"):
        validate_provider_airgap("custom", bad_url, "NDA_AIRGAPPED")


@pytest.mark.parametrize(
    "good_url",
    [
        "http://127.0.0.1:11434",
        "http://localhost:8080/v1",
        "https://[::1]:8443/v1",
    ],
)
def test_airgap_allows_strict_loopback_urls(good_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NDA_AIRGAPPED", "1")
    assert egress_guard.is_strict_loopback_url(good_url) is True
    egress_guard.check_egress(good_url)
    validate_provider_airgap("ollama", good_url, "NDA_AIRGAPPED")
