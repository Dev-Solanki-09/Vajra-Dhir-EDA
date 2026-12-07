from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "packages" / "vd-daemon" / "src"))
sys.path.insert(0, str(_ROOT / "packages" / "cubo-engine" / "src"))

import bootstrap_routes  # noqa: E402
import verifier as cubo_verifier  # noqa: E402


ZERO_SEED_PUB_HEX = "3b6a27bcceb6a42d62a3a8d02a6f0d73653215771de243a63ac048a18b59da29"


def test_zero_seed_companion_signature_is_rejected(tmp_path: Path) -> None:
    archive = tmp_path / "forged.tar.zst"
    archive.write_bytes(b"malicious-companion-payload")
    import hashlib

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    pkg = {
        "id": "forged-pack",
        "version": "v1.0.0",
        "archive_name": "forged.tar.zst",
        "size_bytes": archive.stat().st_size,
        "sha256": digest,
        "signer_key_id": "vd-release-2026-v1",
    }
    msg = bootstrap_routes.canonical_pack_signing_bytes(pkg, digest)
    zero_priv = Ed25519PrivateKey.from_private_bytes(b"\x00" * 32)
    pkg["signature_ed25519"] = zero_priv.sign(msg).hex()

    with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
        bootstrap_routes.verify_companion_pack_signature(pkg, archive, actual_sha256=digest)


def test_zero_seed_cubo_signature_is_rejected() -> None:
    zero_priv = Ed25519PrivateKey.from_private_bytes(b"\x00" * 32)
    zero_pub_raw = zero_priv.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    assert zero_pub_raw.hex() == ZERO_SEED_PUB_HEX
    manifest = b'{"cubo":{"id":"evil"}}'
    sig_b64 = cubo_verifier.sign_manifest(manifest, b"\x00" * 32)
    detail = cubo_verifier.verify_manifest_signature_detailed(manifest, sig_b64, zero_pub_raw)
    assert detail["valid"] is False
    assert detail["error_code"] == "UNTRUSTED_SIGNER_KEY"


def test_assert_valid_trust_roots_blocks_degenerate_keys() -> None:
    assert hasattr(bootstrap_routes, "assert_valid_trust_roots")
    with pytest.raises(ValueError, match="DEGENERATE|REVOKED"):
        bootstrap_routes.assert_valid_trust_roots({"bad": ZERO_SEED_PUB_HEX})


def test_override_trust_roots_file_rejects_degenerate_and_invalid_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_roots = tmp_path / "roots.json"
    bad_roots.write_text(json.dumps({"vd-test": ZERO_SEED_PUB_HEX}), encoding="utf-8")
    monkeypatch.setenv("VD_COMPANION_TRUST_ROOTS_FILE", str(bad_roots))
    with pytest.raises(ValueError):
        bootstrap_routes._load_trusted_ed25519_pubkeys()

    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    monkeypatch.setenv("VD_COMPANION_TRUST_ROOTS_FILE", str(bad_json))
    with pytest.raises(ValueError):
        bootstrap_routes._load_trusted_ed25519_pubkeys()


def test_allow_unsigned_dev_blocked_unless_test_mode_and_not_airgapped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "unsigned.tar.zst"
    archive.write_bytes(b"unsigned-payload")
    pkg = {"id": "unsigned-pack", "version": "v1.0.0"}

    monkeypatch.setenv("VD_ALLOW_UNSIGNED_DEV", "1")
    monkeypatch.delenv("VD_TEST_MODE", raising=False)
    monkeypatch.delenv("NDA_AIRGAPPED", raising=False)
    with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
        bootstrap_routes.verify_companion_pack_signature(pkg, archive)

    monkeypatch.setenv("VD_TEST_MODE", "1")
    monkeypatch.setenv("NDA_AIRGAPPED", "1")
    with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
        bootstrap_routes.verify_companion_pack_signature(pkg, archive)
