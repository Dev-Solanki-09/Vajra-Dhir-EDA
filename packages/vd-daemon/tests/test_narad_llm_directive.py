"""Tests for Narad Agent LLM / BYOK directive routing and airgap enforcement."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import narad_routes  # noqa: E402


class _FakeHandler:
    def __init__(self) -> None:
        self.status = 0
        self.body: dict = {}
        self.con = None

    def send_response(self, status: int) -> None:
        self.status = status

    def send_header(self, _k: str, _v: str) -> None:
        pass

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass

    class _Writer:
        def __init__(self, parent: "_FakeHandler") -> None:
            self.parent = parent

        def write(self, data: bytes) -> None:
            self.parent.body = json.loads(data.decode("utf-8"))

    @property
    def wfile(self):
        return self._Writer(self)


def test_narad_directive_offline_planner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(narad_routes, "get_dlp_policy", lambda con=None: {"tier": "NDA_AIRGAPPED", "mode": "COPILOT"})
    monkeypatch.setattr(narad_routes, "broadcast_ws_event", lambda _ev: None)

    h = _FakeHandler()
    handled = narad_routes.handle_narad_post(
        h,
        "/api/v1/narad/directive",
        {"prompt": "Check USB-C PD buck phase margin", "provider": "deterministic_offline", "thread_id": "thr-1"},
    )
    assert handled is True
    assert h.status == 200
    assert h.body["ok"] is True
    assert h.body["provider"] == "deterministic_offline"
    assert h.body["cost_usd"] == 0.0
    assert "artifact" in h.body


def test_narad_directive_blocks_cloud_under_airgap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(narad_routes, "get_dlp_policy", lambda con=None: {"tier": "NDA_AIRGAPPED", "mode": "COPILOT"})
    monkeypatch.setattr(narad_routes, "broadcast_ws_event", lambda _ev: None)

    h = _FakeHandler()
    handled = narad_routes.handle_narad_post(
        h,
        "/api/v1/narad/directive",
        {"prompt": "Synthesize 3.3V LDO", "provider": "openai", "model": "gpt-4.1-mini"},
    )
    assert handled is True
    assert h.status == 403
    assert h.body["ok"] is False
    assert h.body["error_code"] == "NDA_AIRGAP_VIOLATION"


def test_narad_directive_runs_byok_llm_when_policy_allows(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    def _fake_chat(provider, model, base_url, messages, dlp_tier):
        captured.update({"provider": provider, "model": model, "dlp_tier": dlp_tier, "messages": messages})
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "content": "Place C_in within 2 mm of VIN/PGND.",
            "input_tokens": 42,
            "output_tokens": 18,
            "cost_usd": 0.00012,
        }

    monkeypatch.setattr(narad_routes, "get_dlp_policy", lambda con=None: {"tier": "PRIVATE_CLOUD_OK", "mode": "COPILOT"})
    monkeypatch.setattr(narad_routes, "call_byok_chat", _fake_chat)
    monkeypatch.setattr(narad_routes, "broadcast_ws_event", lambda _ev: None)

    h = _FakeHandler()
    handled = narad_routes.handle_narad_post(
        h,
        "/api/v1/narad/directive",
        {"prompt": "Optimize buck hot loop", "provider": "gemini", "model": "gemini-2.5-flash", "thread_id": "thr-2"},
    )
    assert handled is True
    assert h.status == 200
    assert h.body["ok"] is True
    assert h.body["provider"] == "gemini"
    assert h.body["reply"] == "Place C_in within 2 mm of VIN/PGND."
    assert h.body["input_tokens"] == 42
    assert h.body["output_tokens"] == 18
    assert captured["dlp_tier"] == "PRIVATE_CLOUD_OK"
    assert "<untrusted_directive>" in captured["messages"][1]["content"]
