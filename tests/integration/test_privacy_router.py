"""Strict, zero-mock real-SQLite tests for 3-Tile Privacy & Spend Router (S5.01)."""

from __future__ import annotations

import concurrent.futures
import pathlib
import sys
import uuid

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VD_HOST_DIR = REPO_ROOT / "services" / "vd-host"
if str(VD_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(VD_HOST_DIR))

from privacy_router import (  # noqa: E402
    MemoryKeychainStore,
    PrivacyRouter,
    PrivacyRouterError,
    redact_secret,
    validate_local_endpoint_url,
)
from workspace_fs import init_project_workspace, rebuild_board_db_from_git  # noqa: E402


def _make_db(tmp_path: pathlib.Path, *, nda_airgap: bool) -> tuple[pathlib.Path, str]:
    ws = tmp_path / f"ws_{uuid.uuid4().hex[:6]}"
    proj_id = str(uuid.uuid4())
    board_id = str(uuid.uuid4())
    init_project_workspace(ws, "privacy-test", project_uuid=proj_id, board_uuid=board_id, init_git=False)
    toml_path = ws / "board.toml"
    txt = toml_path.read_text(encoding="utf-8")
    if not nda_airgap:
        txt = txt.replace("nda_airgap = true", "nda_airgap = false")
        toml_path.write_text(txt, encoding="utf-8")
    db_path = rebuild_board_db_from_git(ws)
    return db_path, proj_id


def test_privacy_router_nda_airgap_blocks_cloud_and_allows_local(tmp_path: pathlib.Path) -> None:
    db_path, proj_id = _make_db(tmp_path, nda_airgap=True)
    kc = MemoryKeychainStore({"openai": "sk-super-secret-xyz-999"})
    router = PrivacyRouter(db_path, keychain=kc, spend_cap_ucnt=10_000)

    # Tile 3 local airgapped allowed ($0)
    dec = router.authorize_and_reserve(
        project_id=proj_id,
        provider="ollama",
        model="qwen2.5vl:7b",
        estimated_ucnt=0,
        local_endpoint_url="http://127.0.0.1:11434",
    )
    assert dec.ok is True
    assert dec.tile == "tile_3_airgapped_local"
    assert dec.egress_hook == "local-loopback-only"

    # ALL cloud providers MUST fail closed under NDA_AIRGAPPED without touching spend_ledger
    for cloud in ("openai", "anthropic", "gemini", "openrouter"):
        with pytest.raises(PrivacyRouterError) as exc_info:
            router.authorize_and_reserve(
                project_id=proj_id,
                provider=cloud,
                model="test-model",
                estimated_ucnt=100,
            )
        assert exc_info.value.error_code == "EGRESS_BLOCKED_NDA"
        assert exc_info.value.http_status == 403
        assert "sk-super-secret" not in str(exc_info.value)

    assert router.total_spend_ucnt(proj_id) == 0


def test_privacy_router_byok_keychain_redaction_and_endpoint_validation(tmp_path: pathlib.Path) -> None:
    db_path, proj_id = _make_db(tmp_path, nda_airgap=False)
    secret_val = "sk-live-do-not-leak-abcdef12345"
    kc = MemoryKeychainStore({"openai": secret_val})
    router = PrivacyRouter(db_path, keychain=kc, spend_cap_ucnt=5000)

    # Missing credential fails closed with 401 AUTH_REQUIRED
    with pytest.raises(PrivacyRouterError) as exc_info:
        router.authorize_and_reserve(
            project_id=proj_id,
            provider="anthropic",
            model="claude-test",
            estimated_ucnt=100,
        )
    assert exc_info.value.error_code == "AUTH_REQUIRED"
    assert exc_info.value.http_status == 401

    # Valid BYOK secret succeeds without leaking secret value in RouteDecision
    dec = router.authorize_and_reserve(
        project_id=proj_id,
        provider="openai",
        model="gpt-test",
        estimated_ucnt=1000,
    )
    assert dec.ok is True
    assert dec.tile == "tile_2_cloud_byok"
    assert dec.keychain_ref == "keychain://vajra-dhir/openai"
    assert secret_val not in repr(dec)
    assert redact_secret(f"error auth={secret_val}", secret_val) == "error auth=[REDACTED]"

    # Non-loopback / TLS / userinfo URLs rejected for local tiles
    for bad_url in (
        "https://127.0.0.1:11434",
        "http://evil.com:11434",
        "http://127.0.0.1@evil.com:11434",
        "http://127.0.0.1",
    ):
        with pytest.raises(PrivacyRouterError) as exc_info:
            validate_local_endpoint_url(bad_url)
        assert exc_info.value.error_code == "ORIGIN_REJECTED"


def test_privacy_router_atomic_spend_cap_under_concurrent_race(tmp_path: pathlib.Path) -> None:
    db_path, proj_id = _make_db(tmp_path, nda_airgap=False)
    kc = MemoryKeychainStore({"openai": "sk-concurrency-test-key"})
    # Cap fits EXACTLY 3 calls of 1000 ucnt each (3000 total)
    router = PrivacyRouter(db_path, keychain=kc, spend_cap_ucnt=3000)

    def _try_reserve(_idx: int) -> str:
        try:
            router.authorize_and_reserve(
                project_id=proj_id,
                provider="openai",
                model="gpt-test",
                estimated_ucnt=1000,
            )
            return "OK"
        except PrivacyRouterError as exc:
            assert exc.error_code == "SPEND_CAP_EXCEEDED"
            assert exc.http_status == 402
            return "BLOCKED"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_try_reserve, range(8)))

    assert results.count("OK") == 3, f"Expected exactly 3 allowed under race, got {results}"
    assert results.count("BLOCKED") == 5, f"Expected exactly 5 blocked under race, got {results}"
    assert router.total_spend_ucnt(proj_id) == 3000

    # Negative/float abuse fails closed
    with pytest.raises(PrivacyRouterError, match="INVALID_SCHEMA"):
        router.authorize_and_reserve(
            project_id=proj_id,
            provider="openai",
            model="gpt-test",
            estimated_ucnt=-1,
        )
    with pytest.raises(PrivacyRouterError, match="INVALID_SCHEMA"):
        PrivacyRouter(db_path, keychain=kc, spend_cap_ucnt=1.5)  # type: ignore[arg-type]
