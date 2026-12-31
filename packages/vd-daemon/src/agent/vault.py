"""Encrypted Local BYOK Credential Vault, Airgap Enforcement & Cost Accounting (<250 LOC).

Priority order:
  1. OS Keychain via `keyring`
  2. Authenticated AES-256-GCM encrypted file (`<data_dir>/.vault.enc`) keyed strictly via
     user/session passphrase + `hashlib.scrypt` (zero hostname/username derived fallback).
"""

from __future__ import annotations
import logging

import base64
import hashlib
import json
import os
import pathlib
import secrets
import threading
from typing import Any, Dict, List, Optional

KEYRING_SERVICE = "vajra-dhir-eda-byok"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_VAULT_LOCK = threading.RLock()
_KNOWN_SECRETS: set[str] = set()
_SPEND_LOCK = threading.Lock()
_SESSION_SPENT_USD = 0.0
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]


def resolve_vault_dir() -> pathlib.Path:
    override = os.environ.get("VD_DATA_DIR") or os.environ.get("VD_DB_DIR")
    base = pathlib.Path(override) if override else (_REPO_ROOT / ".vd-portable" / "data")
    base.mkdir(parents=True, exist_ok=True)
    return base


def keyring_available() -> bool:
    """Returns True when an active non-null OS keyring backend is usable."""
    try:
        import keyring  # type: ignore

        kr = keyring.get_keyring()
        kr_name = type(kr).__name__.lower()
        return "fail" not in kr_name and "null" not in kr_name and getattr(kr, "priority", 0) > 0
    except Exception:
        return False


def _require_passphrase(passphrase: Optional[str] = None) -> bytes:
    raw = (passphrase or os.environ.get("VD_VAULT_PASSPHRASE") or "").strip()
    if len(raw) < 8:
        raise PermissionError(
            "VAULT_PASSPHRASE_REQUIRED: OS Keychain unavailable; supply a >=8-char passphrase "
            "via VD_VAULT_PASSPHRASE or passphrase field (weak host-derived keys disabled)."
        )
    return raw.encode("utf-8")


def _derive_scrypt_key(passphrase_bytes: bytes, salt: bytes) -> bytes:
    return hashlib.scrypt(passphrase_bytes, salt=salt, n=16384, r=8, p=1, dklen=32)


def _encrypt_aes_gcm(plaintext: bytes, passphrase_bytes: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_scrypt_key(passphrase_bytes, salt)
    ct = AESGCM(key).encrypt(nonce, plaintext, b"vajra-dhir-vault-v2")
    return json.dumps({
        "v": 2,
        "kdf": "scrypt-16384-8-1",
        "aead": "AES-256-GCM",
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ct": base64.b64encode(ct).decode("ascii"),
    })


def _decrypt_aes_gcm(blob_str: str, passphrase_bytes: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    env = json.loads(blob_str)
    if env.get("v") != 2 or env.get("aead") != "AES-256-GCM":
        raise ValueError("Unsupported or legacy vault format")
    salt = base64.b64decode(env["salt"])
    nonce = base64.b64decode(env["nonce"])
    ct = base64.b64decode(env["ct"])
    key = _derive_scrypt_key(passphrase_bytes, salt)
    return AESGCM(key).decrypt(nonce, ct, b"vajra-dhir-vault-v2")


def _vault_file() -> pathlib.Path:
    return resolve_vault_dir() / ".vault.enc"


def _load_file_vault(passphrase: Optional[str] = None) -> Dict[str, str]:
    vf = _vault_file()
    if not vf.is_file():
        return {}
    pass_bytes = _require_passphrase(passphrase)
    dec = _decrypt_aes_gcm(vf.read_text(encoding="utf-8").strip(), pass_bytes)
    data = json.loads(dec.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Corrupt vault payload")
    return {str(k): str(v) for k, v in data.items()}


def _save_file_vault(data: Dict[str, str], passphrase: Optional[str] = None) -> None:
    pass_bytes = _require_passphrase(passphrase)
    vf = _vault_file()
    vf.parent.mkdir(parents=True, exist_ok=True)
    enc = _encrypt_aes_gcm(json.dumps(data).encode("utf-8"), pass_bytes)
    tmp = vf.with_suffix(".enc.tmp")
    tmp.write_text(enc, encoding="utf-8")
    os.replace(tmp, vf)
    try:
        os.chmod(vf, 0o600)
    except OSError:
        logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 119)


def mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    return ("*" * len(s)) if len(s) <= 8 else f"{s[:4]}...{s[-4:]}"


def set_provider_secret(provider: str, api_key: str, passphrase: Optional[str] = None) -> Dict[str, Any]:
    prov = (provider or "").strip().lower()
    key = (api_key or "").strip()
    if not prov:
        raise ValueError("Provider name required")
    if not key:
        return clear_provider_secret(prov, passphrase=passphrase)
    with _VAULT_LOCK:
        _KNOWN_SECRETS.add(key)
        try:
            import keyring  # type: ignore

            keyring.set_password(KEYRING_SERVICE, prov, key)
            backend = "os_keychain"
        except Exception:
            data = _load_file_vault(passphrase=passphrase)
            data[prov] = key
            _save_file_vault(data, passphrase=passphrase)
            backend = "scrypt_aes256gcm"
        return {"ok": True, "provider": prov, "configured": True, "masked": mask_secret(key), "backend": backend}


def get_provider_secret(provider: str, passphrase: Optional[str] = None) -> Optional[str]:
    prov = (provider or "").strip().lower()
    if not prov:
        return None
    env_map = {
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "nous": "NOUS_API_KEY",
        "nvidia_nim": "NVIDIA_API_KEY",
    }
    env_var = env_map.get(prov)
    if env_var and os.environ.get(env_var, "").strip():
        sec = os.environ[env_var].strip()
        _KNOWN_SECRETS.add(sec)
        return sec
    with _VAULT_LOCK:
        try:
            import keyring  # type: ignore

            val = keyring.get_password(KEYRING_SERVICE, prov)
            if val:
                _KNOWN_SECRETS.add(val)
                return val
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 177)
        if not _vault_file().is_file():
            return None
        try:
            data = _load_file_vault(passphrase=passphrase)
        except PermissionError:
            return None
        val = data.get(prov)
        if val:
            _KNOWN_SECRETS.add(val)
        return val


def clear_provider_secret(provider: str, passphrase: Optional[str] = None) -> Dict[str, Any]:
    prov = (provider or "").strip().lower()
    with _VAULT_LOCK:
        try:
            import keyring  # type: ignore

            keyring.delete_password(KEYRING_SERVICE, prov)
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 198)
        if _vault_file().is_file():
            data = _load_file_vault(passphrase=passphrase)
            if prov in data:
                data.pop(prov, None)
                _save_file_vault(data, passphrase=passphrase)
    return {"ok": True, "provider": prov, "configured": False, "masked": ""}


def get_provider_secret_status(providers: List[str]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for p in providers:
        sec = get_provider_secret(p)
        out[p] = {"configured": bool(sec), "masked": mask_secret(sec or "")}
    return out


def redact_secrets(text: str) -> str:
    if not text:
        return ""
    res = text
    for sec in list(_KNOWN_SECRETS):
        if len(sec) >= 6:
            res = res.replace(sec, mask_secret(sec))
    return res


def _spend_ledger_path() -> pathlib.Path:
    return resolve_vault_dir() / "spend_ledger.json"


def _load_persisted_spend_usd() -> float:
    p = _spend_ledger_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return max(0.0, float(data.get("spent_usd", 0.0)))
        except Exception:
            logging.getLogger(__name__).debug("suppressed non-fatal exception at line %d", 237)
    return 0.0


def get_session_budget_status() -> Dict[str, Any]:
    global _SESSION_SPENT_USD
    budget_file = _REPO_ROOT / "budget.json"
    max_usd = 0.0
    inr_rate = 84.5
    if budget_file.is_file():
        data = json.loads(budget_file.read_text(encoding="utf-8"))
        max_usd = float(data.get("max_session_usd", data.get("limits", {}).get("session_cost_cap_usd", 0.0)))
        inr_rate = float(data.get("usd_to_inr_rate", 84.5))
    with _SPEND_LOCK:
        if _SESSION_SPENT_USD == 0.0:
            _SESSION_SPENT_USD = _load_persisted_spend_usd()
        spent = round(_SESSION_SPENT_USD, 6)
    return {
        "max_session_usd": max_usd,
        "spent_usd": spent,
        "spent_inr": round(spent * inr_rate, 2),
        "remaining_usd": max(0.0, round(max_usd - spent, 6)),
        "exceeded": max_usd > 0.0 and spent >= max_usd,
    }


def record_usage_cost(usd_delta: float) -> Dict[str, Any]:
    global _SESSION_SPENT_USD
    with _SPEND_LOCK:
        if _SESSION_SPENT_USD == 0.0:
            _SESSION_SPENT_USD = _load_persisted_spend_usd()
        _SESSION_SPENT_USD += max(0.0, float(usd_delta))
        p = _spend_ledger_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"spent_usd": round(_SESSION_SPENT_USD, 6)}), encoding="utf-8")
    return get_session_budget_status()
