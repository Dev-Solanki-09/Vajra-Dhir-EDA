#!/usr/bin/env python3
"""
Phase 2.2.1 integration test: Ed25519 cryptographic verification for companion packs.
Proves SHA-256 + Ed25519 tamper resistance (flipping 1 byte AND recomputing SHA-256 still fails).
"""

from __future__ import annotations

import base64
import hashlib
import pathlib
import sys
import tempfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "vd-daemon" / "src"))

import bootstrap_routes  # noqa: E402


def _make_keypair():
    priv = Ed25519PrivateKey.generate()
    pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return priv, pub_raw.hex()


def test_companion_ed25519_fail_closed_and_tamper_resistance() -> None:
    priv, pub_hex = _make_keypair()
    trusted = {"test-signer-v1": pub_hex}

    with tempfile.TemporaryDirectory(prefix="vd_ed25519_") as td:
        tmp = pathlib.Path(td)
        archive = tmp / "sample-pack.tar.zst"
        original_bytes = b"ZSTD_VALID_ARCHIVE_PAYLOAD_0001"
        archive.write_bytes(original_bytes)
        sha_orig = hashlib.sha256(original_bytes).hexdigest()

        pkg = {
            "id": "sample-pack",
            "version": "v1.0.0",
            "archive_name": "sample-pack.tar.zst",
            "size_bytes": len(original_bytes),
            "sha256": sha_orig,
            "signer_key_id": "test-signer-v1",
        }
        msg = bootstrap_routes.canonical_pack_signing_bytes(pkg, sha_orig)
        sig_b64 = base64.b64encode(priv.sign(msg)).decode("ascii")
        signed_pkg = {**pkg, "signature_ed25519": sig_b64}

        # 1. Valid archive + valid signature succeeds
        res = bootstrap_routes.verify_companion_pack_signature(
            signed_pkg, archive, trusted_pubkeys=trusted, allow_unsigned_dev=False
        )
        assert res["verified"] is True
        assert res["signer_key_id"] == "test-signer-v1"

        # 2. Unsigned archive fails closed by default
        with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
            bootstrap_routes.verify_companion_pack_signature(
                pkg, archive, trusted_pubkeys=trusted, allow_unsigned_dev=False
            )

        # 3. Untrusted signer fails closed even with valid signature bytes
        other_priv, _ = _make_keypair()
        untrusted_sig = base64.b64encode(other_priv.sign(msg)).decode("ascii")
        with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
            bootstrap_routes.verify_companion_pack_signature(
                {**pkg, "signature_ed25519": untrusted_sig},
                archive,
                trusted_pubkeys=trusted,
                allow_unsigned_dev=False,
            )

        # 4. Attacker flips 1 byte in .tar.zst AND recomputes its .sha256 -> MUST abort with ERR_INVALID_SIGNATURE
        tampered_bytes = bytearray(original_bytes)
        tampered_bytes[0] ^= 0x01
        archive.write_bytes(bytes(tampered_bytes))
        sha_tampered = hashlib.sha256(tampered_bytes).hexdigest()
        (tmp / "sample-pack.tar.zst.sha256").write_text(f"{sha_tampered}  sample-pack.tar.zst\n", encoding="utf-8")
        # Even if attacker updates pkg['sha256'] to match recomputed digest while keeping original signature:
        tampered_pkg_same_sig = {**signed_pkg, "sha256": sha_tampered}
        with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
            bootstrap_routes.verify_companion_pack_signature(
                tampered_pkg_same_sig,
                archive,
                actual_sha256=sha_tampered,
                trusted_pubkeys=trusted,
                allow_unsigned_dev=False,
            )

        # 5. Even when allow_unsigned_dev=True, a PRESENT invalid signature MUST still fail closed!
        with pytest.raises(ValueError, match="ERR_INVALID_SIGNATURE"):
            bootstrap_routes.verify_companion_pack_signature(
                tampered_pkg_same_sig,
                archive,
                actual_sha256=sha_tampered,
                trusted_pubkeys=trusted,
                allow_unsigned_dev=True,
            )
