"""M-ACT-05 (M-CRIT-04, M-CRIT-07, M-CRIT-08, M-CRIT-15) FinOps, launcher, and DuckDB RO tests."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import agent_routes  # noqa: E402
from agent import providers, vault  # noqa: E402


def test_agent_chat_makes_zero_byok_calls_before_501(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def _spy_byok(*args, **kwargs):
        calls.append((args, kwargs))
        return {"ok": True, "content": "should-not-run"}

    monkeypatch.setattr(providers, "call_byok_chat", _spy_byok)
    monkeypatch.setattr(agent_routes, "get_dlp_policy", lambda: {"tier": "PUBLIC_OPEN", "mode": "COPILOT"})

    class _FakeHandler:
        def __init__(self) -> None:
            self.status = 0
            self.body = {}
            self.con = None

        def send_response(self, s: int) -> None:
            self.status = s

        def send_header(self, k: str, v: str) -> None:
            pass

        def _send_cors(self) -> None:
            pass

        def end_headers(self) -> None:
            pass

        class _W:
            def __init__(self, p) -> None:
                self.p = p

            def write(self, b: bytes) -> None:
                self.p.body = json.loads(b.decode("utf-8"))

        @property
        def wfile(self):
            return self._W(self)

    h = _FakeHandler()
    handled = agent_routes.handle_agent_post(
        h,
        "/api/v1/agent/chat",
        {"prompt": "Move U1", "provider": "openai"},
        _ROOT,
        lambda *a, **kw: None,
        lambda *a, **kw: None,
    )
    assert handled is True
    assert h.status == 501
    assert len(calls) == 0


def test_durable_spend_cap_survives_restart_and_blocks_pre_call(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VD_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(vault, "_SESSION_SPENT_USD", 0.0)

    vault.record_usage_cost(4.99)
    # Simulate daemon restart wiping in-memory _SESSION_SPENT_USD
    monkeypatch.setattr(vault, "_SESSION_SPENT_USD", 0.0)
    st = vault.get_session_budget_status()
    assert st["spent_usd"] >= 4.99

    http_calls = []
    monkeypatch.setattr(providers, "_post_json", lambda *a, **kw: http_calls.append(a) or {})
    monkeypatch.setattr(providers, "get_provider_secret", lambda prov: "sk-test-1234567890")
    with pytest.raises(RuntimeError, match="BUDGET_CAP_EXCEEDED"):
        providers.call_byok_chat(
            "openai",
            "gpt-4o",
            "",
            [{"role": "user", "content": "hello"}],
            dlp_tier="PUBLIC_OPEN",
        )
    assert len(http_calls) == 0


def test_gemini_payload_sets_max_output_tokens(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VD_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(vault, "_SESSION_SPENT_USD", 0.0)
    captured = []

    def _fake_post(url, headers, payload, timeout=25.0):
        captured.append(payload)
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2}}

    monkeypatch.setattr(providers, "_post_json", _fake_post)
    monkeypatch.setattr(providers, "get_provider_secret", lambda prov: "AIzaTestKey123456")
    providers.call_byok_chat("gemini", "gemini-2.5-pro", "", [{"role": "user", "content": "hi"}], dlp_tier="PUBLIC_OPEN")
    assert captured
    gen_cfg = captured[0].get("generationConfig") or {}
    assert 0 < int(gen_cfg.get("maxOutputTokens", 0)) <= 900


def test_launch_mjs_headless_check_exits_zero() -> None:
    proc = subprocess.run(
        ["node", "scripts/launch.mjs", "--headless-check"],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"launch.mjs failed: {proc.stdout}\n{proc.stderr}"
