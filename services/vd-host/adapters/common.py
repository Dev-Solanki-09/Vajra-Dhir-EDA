"""Shared contracts, error envelopes, subprocess runner, and validators for real EDA adapters."""

from __future__ import annotations

import dataclasses
import hashlib
import os
import pathlib
import subprocess
import time
from typing import Any

# Canonical 23 ErrorCodes -> HTTP status matching schemas/error.schema.json.
ERROR_HTTP_STATUS: dict[str, int] = {
    "INVALID_JSON": 400,
    "INVALID_SCHEMA": 400,
    "AUTH_REQUIRED": 401,
    "FORBIDDEN_PRINCIPAL": 403,
    "ORIGIN_REJECTED": 403,
    "SYMLINK_ESCAPE": 403,
    "KERNEL_LOCK_VIOLATION": 423,
    "STALE_BASE_REV": 409,
    "PIN_PARITY_MISMATCH": 422,
    "UNKNOWN_NOT_SAFE": 422,
    "DRC_VIOLATION": 422,
    "ERC_VIOLATION": 422,
    "IPC356_MISMATCH": 422,
    "UNCONVERGED_EM": 422,
    "RSS_CLASH": 422,
    "SPEND_CAP_EXCEEDED": 402,
    "EGRESS_BLOCKED_NDA": 403,
    "ENGINE_UNAVAILABLE": 503,
    "ENGINE_TIMEOUT": 504,
    "ENGINE_CRASHED": 500,
    "TOOL_VERSION_MISMATCH": 424,
    "MERGE_CONFLICT": 409,
    "GATE8_HUMAN_ONLY": 403,
}

MAX_DEFAULT_OUTPUT_BYTES = 16 * 1024 * 1024


def resolve_repo_root() -> pathlib.Path:
    """Resolve repository root relative to this module (zero hardcoded paths)."""
    return pathlib.Path(__file__).resolve().parents[3]


def deterministic_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Subprocess env enforcing deterministic C locale, UTF-8, and zero telemetry."""
    env = dict(os.environ if base_env is None else base_env)
    env["LC_NUMERIC"] = "C"
    env["PYTHONUTF8"] = "1"
    env["ATO_TELEMETRY"] = "0"
    return env


class AdapterError(RuntimeError):
    """Fail-closed adapter error serialized strictly to schemas/error.schema.json."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        remediation: str = "",
        entity_uuids: list[str] | None = None,
        log_ref: str = "",
        traceparent: str = "",
    ) -> None:
        if error_code not in ERROR_HTTP_STATUS:
            raise ValueError(f"Unknown canonical error_code: {error_code!r}")
        super().__init__(f"{error_code}: {message}")
        self.error_code = error_code
        self.http_status = ERROR_HTTP_STATUS[error_code]
        self.message = message
        self.remediation = remediation
        self.entity_uuids = list(entity_uuids or [])
        self.log_ref = log_ref
        self.traceparent = traceparent

    def to_envelope(self) -> dict[str, Any]:
        env: dict[str, Any] = {
            "ok": False,
            "error_code": self.error_code,
            "http_status": self.http_status,
            "message": self.message,
        }
        if self.remediation:
            env["remediation"] = self.remediation
        if self.entity_uuids:
            env["entity_uuids"] = self.entity_uuids
        if self.log_ref:
            env["log_ref"] = self.log_ref
        if self.traceparent:
            env["traceparent"] = self.traceparent
        return env


@dataclasses.dataclass(frozen=True)
class EngineMeta:
    engine_id: str
    version: str
    transport: str
    duration_ms: float
    resolved_path: str
    source: str


@dataclasses.dataclass(frozen=True)
class AdapterResult:
    ok: bool
    artifacts: dict[str, str]
    data: dict[str, Any]
    warnings: tuple[str, ...]
    engine: EngineMeta


@dataclasses.dataclass(frozen=True)
class SubprocessOutput:
    returncode: int
    stdout: str
    stderr: str
    duration_ms: float


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def jail_path(target: pathlib.Path | str, root: pathlib.Path | str) -> pathlib.Path:
    """Resolve target and reject any symlink or '..' escape outside root."""
    root_resolved = pathlib.Path(root).expanduser().resolve()
    raw = pathlib.Path(target)
    candidate = (raw if raw.is_absolute() else (root_resolved / raw)).expanduser().resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise AdapterError(
            "SYMLINK_ESCAPE",
            f"Path '{candidate}' escapes root '{root_resolved}'",
            remediation="Keep all adapter inputs and outputs within the allowed workspace root.",
        ) from exc
    return candidate


def run_subprocess(
    argv: list[str],
    *,
    cwd: pathlib.Path | None = None,
    timeout_sec: float = 60.0,
    env: dict[str, str] | None = None,
    max_output_bytes: int = MAX_DEFAULT_OUTPUT_BYTES,
    engine_id: str = "subprocess",
) -> SubprocessOutput:
    """Execute a real external tool safely with shell=False, timeout, and output bounds."""
    if not argv or not all(isinstance(a, str) and "\x00" not in a for a in argv):
        raise AdapterError("INVALID_SCHEMA", f"Invalid subprocess argv for {engine_id}")
    if timeout_sec <= 0:
        raise AdapterError("INVALID_SCHEMA", f"Timeout must be > 0s for {engine_id}")

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd) if cwd is not None else None,
            env=deterministic_env(env),
            shell=False,
            capture_output=True,
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AdapterError(
            "ENGINE_TIMEOUT",
            f"{engine_id} exceeded timeout of {timeout_sec:.1f}s",
            remediation="Simplify input complexity or raise timeout_sec explicitly.",
        ) from exc
    except OSError as exc:
        raise AdapterError(
            "ENGINE_UNAVAILABLE",
            f"Failed to launch {engine_id} ({argv[0]}): {exc}",
            remediation="Verify the engine binary is staged in .vd-runtime/ or ~/.vajra/engines/.",
        ) from exc

    duration_ms = (time.perf_counter() - t0) * 1000.0
    out_bytes = proc.stdout or b""
    err_bytes = proc.stderr or b""
    if len(out_bytes) > max_output_bytes or len(err_bytes) > max_output_bytes:
        raise AdapterError(
            "ENGINE_CRASHED",
            f"{engine_id} output exceeded limit ({max_output_bytes} bytes)",
            remediation="Inspect verbose solver flags or raise max_output_bytes.",
        )
    return SubprocessOutput(
        returncode=int(proc.returncode),
        stdout=out_bytes.decode("utf-8", errors="replace"),
        stderr=err_bytes.decode("utf-8", errors="replace"),
        duration_ms=duration_ms,
    )


def validate_pdf_bytes(data: bytes, *, parse_with_pdfium: bool = False) -> dict[str, Any]:
    """Strictly validate PDF bytes (header, EOF marker, optional pypdfium2 parse)."""
    if not data:
        raise AdapterError("INVALID_SCHEMA", "PDF output is empty (0 bytes)")
    if not data.startswith(b"%PDF-"):
        raise AdapterError("INVALID_SCHEMA", "PDF output missing '%PDF-' magic header")
    tail = data[-2048:]
    if b"%%EOF" not in tail:
        raise AdapterError("INVALID_SCHEMA", "PDF output missing trailing '%%EOF' marker")
    version = data[5:8].decode("ascii", errors="replace").strip()
    info: dict[str, Any] = {"byte_size": len(data), "pdf_version": version, "sha256": sha256_bytes(data)}

    if parse_with_pdfium:
        import pypdfium2 as pdfium  # type: ignore[import-untyped]

        doc = pdfium.PdfDocument(data)
        try:
            page_count = len(doc)
            if page_count < 1:
                raise AdapterError("INVALID_SCHEMA", "PDF parsed with 0 pages")
            page0 = doc[0]
            width, height = float(page0.get_width()), float(page0.get_height())
            if width <= 0 or height <= 0:
                raise AdapterError("INVALID_SCHEMA", f"PDF page 0 has invalid dimensions ({width}x{height})")
            text_page = page0.get_textpage()
            try:
                total_chars = int(text_page.count_chars())
                sample_text = text_page.get_text_bounded() or "" if total_chars > 0 else ""
            finally:
                text_page.close()
            info["page_count"] = page_count
            info["page0_size_pt"] = [round(width, 2), round(height, 2)]
            info["page0_text_len"] = len(sample_text)
            info["page0_char_count"] = total_chars
        finally:
            doc.close()
    return info


def check_balanced_sexpr(text: str, *, label: str) -> None:
    """Verify parentheses are balanced outside double-quoted S-expression strings.

    Handles Specctra DSN/SES `(string_quote ")` declarations where the literal
    quote character is specified unquoted inside the parser header.
    """
    import re

    sanitized = re.sub(r"\(\s*string_quote\s+\"\s*\)", "(string_quote Q)", text)
    depth = 0
    in_quote = False
    escaped = False
    for ch in sanitized:
        if escaped:
            escaped = False
            continue
        if in_quote:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_quote = False
            continue
        if ch == '"':
            in_quote = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise AdapterError("INVALID_SCHEMA", f"{label}: unexpected ')' before matching '('")
    if in_quote:
        raise AdapterError("INVALID_SCHEMA", f"{label}: unterminated quoted string")
    if depth != 0:
        raise AdapterError("INVALID_SCHEMA", f"{label}: unbalanced parentheses (delta={depth})")
