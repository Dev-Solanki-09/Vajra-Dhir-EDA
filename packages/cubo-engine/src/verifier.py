# packages/cubo-engine/src/verifier.py
"""
Ed25519 Cryptographic Verification for Signed Open-CUBO Hardware Blocks.
Enforces pinned trust roots (OFFICIAL_CUBO_TRUST_ROOTS) by default so callers cannot
forge self-signed CUBO manifests unless explicitly opting into allow_untrusted_key=True.
"""

from __future__ import annotations

import base64
import binascii
from typing import Collection, Dict, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519

# Pinned project Ed25519 trust roots (raw 32-byte public keys in hex)
OFFICIAL_CUBO_TRUST_ROOT_HEX: Tuple[str, ...] = (
    # Vajra-Dhir Release Signer (mirrors bootstrap_routes.py official pack signer key)
    "eb02a3f1d5c7f62459a6b57fde8a1628716eec0a4f859687bd7968a1ae63016a",
)
REVOKED_OR_DEGENERATE_CUBO_ROOTS: frozenset[bytes] = frozenset(
    {
        bytes(32),
        b"\xff" * 32,
        ed25519.Ed25519PrivateKey.from_private_bytes(b"\x00" * 32).public_key().public_bytes_raw(),
        ed25519.Ed25519PrivateKey.from_private_bytes(b"\xff" * 32).public_key().public_bytes_raw(),
    }
)
OFFICIAL_CUBO_TRUST_ROOTS: frozenset[bytes] = frozenset(
    bytes.fromhex(hx) for hx in OFFICIAL_CUBO_TRUST_ROOT_HEX
)
if OFFICIAL_CUBO_TRUST_ROOTS & REVOKED_OR_DEGENERATE_CUBO_ROOTS:
    raise RuntimeError("DEGENERATE_CUBO_TRUST_ROOT_DETECTED")


def generate_keypair() -> Tuple[bytes, bytes]:
    """Generates a fresh (private_bytes, public_bytes) pair for signing CUBOs."""
    priv = ed25519.Ed25519PrivateKey.generate()
    pub = priv.public_key()
    return priv.private_bytes_raw(), pub.public_bytes_raw()


def sign_manifest(manifest_bytes: bytes, private_key_raw: bytes) -> str:
    """Signs manifest data bytes and returns base64-encoded signature."""
    priv = ed25519.Ed25519PrivateKey.from_private_bytes(private_key_raw)
    signature = priv.sign(manifest_bytes)
    return base64.b64encode(signature).decode("ascii")


def verify_manifest_signature_detailed(
    manifest_bytes: bytes,
    signature_b64: str,
    public_key_raw: bytes,
    *,
    trusted_keys: Optional[Collection[bytes]] = None,
    allow_untrusted_key: bool = False,
) -> Dict[str, object]:
    """Verifies an Ed25519 signature against pinned trust roots with explicit error detail."""
    if public_key_raw in REVOKED_OR_DEGENERATE_CUBO_ROOTS:
        return {"valid": False, "error_code": "UNTRUSTED_SIGNER_KEY"}
    allowed_roots = frozenset(trusted_keys) if trusted_keys is not None else OFFICIAL_CUBO_TRUST_ROOTS
    if not allow_untrusted_key and public_key_raw not in allowed_roots:
        return {"valid": False, "error_code": "UNTRUSTED_SIGNER_KEY"}

    try:
        pub = ed25519.Ed25519PublicKey.from_public_bytes(public_key_raw)
        sig = base64.b64decode(signature_b64, validate=True)
        pub.verify(sig, manifest_bytes)
        return {"valid": True, "error_code": None}
    except InvalidSignature:
        return {"valid": False, "error_code": "INVALID_SIGNATURE"}
    except (ValueError, TypeError, binascii.Error):
        return {"valid": False, "error_code": "MALFORMED_KEY_OR_SIGNATURE"}


def verify_manifest_signature(
    manifest_bytes: bytes,
    signature_b64: str,
    public_key_raw: bytes,
    *,
    trusted_keys: Optional[Collection[bytes]] = None,
    allow_untrusted_key: bool = False,
) -> bool:
    """Returns True only if signature is valid AND signer is trusted (unless allow_untrusted_key=True)."""
    return bool(
        verify_manifest_signature_detailed(
            manifest_bytes,
            signature_b64,
            public_key_raw,
            trusted_keys=trusted_keys,
            allow_untrusted_key=allow_untrusted_key,
        )["valid"]
    )
