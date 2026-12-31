"""3-Tile Privacy & Spend Router enforcing NDA Airgap, Keychain secrets, and atomic SQLite spend caps (S5.01)."""

from __future__ import annotations

import dataclasses
import datetime
import pathlib
import sqlite3
import threading
import urllib.parse
import uuid
from typing import Any, Protocol

LOCAL_PROVIDERS = frozenset({"ollama", "lmstudio", "offline"})
CLOUD_PROVIDERS = frozenset({"openai", "anthropic", "gemini", "openrouter"})
ALL_PROVIDERS = LOCAL_PROVIDERS | CLOUD_PROVIDERS

ERROR_HTTP_STATUS: dict[str, int] = {
    "INVALID_SCHEMA": 400,
    "ORIGIN_REJECTED": 403,
    "EGRESS_BLOCKED_NDA": 403,
    "SPEND_CAP_EXCEEDED": 402,
    "AUTH_REQUIRED": 401,
}


class PrivacyRouterError(RuntimeError):
    """Fail-closed privacy, egress, or spend-cap violation."""

    def __init__(self, error_code: str, message: str) -> None:
        if error_code not in ERROR_HTTP_STATUS:
            raise ValueError(f"Unknown router error_code: {error_code!r}")
        super().__init__(f"{error_code}: {message}")
        self.error_code = error_code
        self.http_status = ERROR_HTTP_STATUS[error_code]
        self.message = message

    def to_envelope(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error_code": self.error_code,
            "http_status": self.http_status,
            "message": self.message,
        }


class KeychainBackend(Protocol):
    """Minimal OS-keychain-compatible secret store protocol (never stores plaintext in config/DB)."""

    def get_secret(self, provider: str) -> str | None: ...


class MemoryKeychainStore:
    """In-memory keychain adapter for isolated tests and ephemeral sessions."""

    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self._secrets: dict[str, str] = dict(initial or {})

    def set_secret(self, provider: str, secret: str) -> None:
        if not secret or "\x00" in secret:
            raise PrivacyRouterError("INVALID_SCHEMA", "Secret must be non-empty and NUL-free")
        self._secrets[provider] = secret

    def get_secret(self, provider: str) -> str | None:
        return self._secrets.get(provider)


@dataclasses.dataclass(frozen=True)
class RouteDecision:
    ok: bool
    tile: str  # "tile_1_local" | "tile_2_cloud_byok" | "tile_3_airgapped_local"
    provider: str
    model: str
    egress_allowed: bool
    egress_hook: str
    estimated_ucnt: int
    spent_after_ucnt: int
    cap_ucnt: int
    spend_entry_uuid: str
    keychain_ref: str
    secret_present: bool


def redact_secret(text: str, secret: str | None) -> str:
    """Scrub exact secret value from error text, logs, or audit records."""
    if not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def validate_local_endpoint_url(raw_url: str) -> str:
    """Enforce strict loopback HTTP-only endpoint for local providers (Tile 1 / Tile 3)."""
    try:
        parsed = urllib.parse.urlparse(raw_url)
    except ValueError as exc:
        raise PrivacyRouterError("ORIGIN_REJECTED", f"Invalid local endpoint URL: {raw_url}") from exc
    if parsed.scheme != "http":
        raise PrivacyRouterError("ORIGIN_REJECTED", f"Local provider must use http:// loopback (got {parsed.scheme!r})")
    if parsed.username or parsed.password:
        raise PrivacyRouterError("ORIGIN_REJECTED", "Userinfo forbidden in loopback provider URL")
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise PrivacyRouterError("ORIGIN_REJECTED", f"Non-loopback host rejected for local tile: {parsed.hostname!r}")
    if parsed.port is None:
        raise PrivacyRouterError("ORIGIN_REJECTED", "Explicit port required for local provider URL")
    return f"http://{parsed.hostname}:{parsed.port}"


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class PrivacyRouter:
    """3-Tile routing engine with atomic SQLite `spend_ledger` pre-call budget enforcement."""

    def __init__(
        self,
        db_path: pathlib.Path,
        *,
        keychain: KeychainBackend | None = None,
        spend_cap_ucnt: int = 500_000,
    ) -> None:
        if type(spend_cap_ucnt) is not int or spend_cap_ucnt < 0:
            raise PrivacyRouterError("INVALID_SCHEMA", "spend_cap_ucnt must be a non-negative integer")
        self._db_path = pathlib.Path(db_path).resolve()
        if not self._db_path.is_file():
            raise FileNotFoundError(f"SQLite DB not found: {self._db_path}")
        self._keychain: KeychainBackend = keychain if keychain is not None else MemoryKeychainStore()
        self._spend_cap_ucnt = spend_cap_ucnt
        self._lock = threading.Lock()

    def total_spend_ucnt(self, project_id: str) -> int:
        conn = sqlite3.connect(f"file:{self._db_path.as_posix()}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT COALESCE(SUM(amount_ucnt), 0) FROM spend_ledger WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()

    def _project_nda_airgap(self, conn: sqlite3.Connection, project_id: str) -> bool:
        row = conn.execute("SELECT nda_airgap FROM projects WHERE uuid = ?", (project_id,)).fetchone()
        if row is None:
            raise PrivacyRouterError("INVALID_SCHEMA", f"Unknown project_id '{project_id}'")
        return bool(row[0])

    def authorize_and_reserve(
        self,
        *,
        project_id: str,
        provider: str,
        model: str,
        estimated_ucnt: int,
        nda_airgap_override: bool | None = None,
        local_endpoint_url: str | None = None,
        actor: str = "agent",
    ) -> RouteDecision:
        """Atomically enforce NDA airgap, Keychain lookup, and pre-call spend cap in `spend_ledger`."""
        if provider not in ALL_PROVIDERS:
            raise PrivacyRouterError("INVALID_SCHEMA", f"Unsupported provider '{provider}'")
        if not model.strip():
            raise PrivacyRouterError("INVALID_SCHEMA", "Model name must be non-empty")
        if type(estimated_ucnt) is not int or estimated_ucnt < 0:
            raise PrivacyRouterError("INVALID_SCHEMA", "estimated_ucnt must be a non-negative integer")
        if local_endpoint_url is not None and provider in LOCAL_PROVIDERS:
            validate_local_endpoint_url(local_endpoint_url)

        with self._lock:
            conn = sqlite3.connect(str(self._db_path), timeout=30.0, isolation_level=None)
            try:
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute("PRAGMA busy_timeout = 5000;")
                conn.execute("BEGIN IMMEDIATE;")
                db_airgap = self._project_nda_airgap(conn, project_id)
                effective_airgap = db_airgap if nda_airgap_override is None else (db_airgap or nda_airgap_override)

                if provider in CLOUD_PROVIDERS and effective_airgap:
                    conn.execute("ROLLBACK;")
                    raise PrivacyRouterError(
                        "EGRESS_BLOCKED_NDA",
                        f"Cloud provider '{provider}' blocked under NDA_AIRGAPPED mode (hermes egress closed)",
                    )

                if provider in CLOUD_PROVIDERS:
                    secret = self._keychain.get_secret(provider)
                    if not secret:
                        conn.execute("ROLLBACK;")
                        raise PrivacyRouterError(
                            "AUTH_REQUIRED",
                            f"Missing OS Keychain credential for provider '{provider}'",
                        )
                    tile = "tile_2_cloud_byok"
                    secret_present = True
                    keychain_ref = f"keychain://vajra-dhir/{provider}"
                    egress_hook = "hermes egress"
                else:
                    tile = "tile_3_airgapped_local" if effective_airgap else "tile_1_local"
                    secret_present = False
                    keychain_ref = ""
                    egress_hook = "local-loopback-only"

                row = conn.execute(
                    "SELECT COALESCE(SUM(amount_ucnt), 0) FROM spend_ledger WHERE project_id = ?",
                    (project_id,),
                ).fetchone()
                current_ucnt = int(row[0]) if row else 0
                if current_ucnt + estimated_ucnt > self._spend_cap_ucnt:
                    conn.execute("ROLLBACK;")
                    raise PrivacyRouterError(
                        "SPEND_CAP_EXCEEDED",
                        f"Pre-call spend cap exceeded: current={current_ucnt} + est={estimated_ucnt} > cap={self._spend_cap_ucnt} ucnt",
                    )

                entry_uuid = str(uuid.uuid4())
                conn.execute(
                    "INSERT OR REPLACE INTO _tx_actor_ctx (singleton_id, actor, tx_id, updated_at) "
                    "VALUES (1, ?, ?, ?)",
                    (actor, entry_uuid, _now_iso()),
                )
                conn.execute(
                    "INSERT INTO spend_ledger (uuid, project_id, provider, amount_ucnt, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (entry_uuid, project_id, provider, estimated_ucnt, _now_iso()),
                )
                conn.execute("COMMIT;")
                return RouteDecision(
                    ok=True,
                    tile=tile,
                    provider=provider,
                    model=model,
                    egress_allowed=(provider in LOCAL_PROVIDERS or not effective_airgap),
                    egress_hook=egress_hook,
                    estimated_ucnt=estimated_ucnt,
                    spent_after_ucnt=current_ucnt + estimated_ucnt,
                    cap_ucnt=self._spend_cap_ucnt,
                    spend_entry_uuid=entry_uuid,
                    keychain_ref=keychain_ref,
                    secret_present=secret_present,
                )
            except PrivacyRouterError:
                raise
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()
