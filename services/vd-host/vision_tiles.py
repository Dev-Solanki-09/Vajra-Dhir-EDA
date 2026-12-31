"""12-channel WebP Vision tile stream with affine pixel->nm transform, #44299/#47742 routing, and symlink jail (S5.02)."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import io
import json
import os
import pathlib
import time
from typing import Any

import jsonschema

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VISION_TILE_SCHEMA_PATH = REPO_ROOT / "schemas" / "vision_tile.schema.json"

MAX_TILE_DIM_PX = 1536
DEFAULT_WEBP_QUALITY = 82
DEFAULT_MAX_RETRIES = 3

VISION_CHANNELS: dict[int, str] = {
    1: "schematic_sheets",
    2: "pcb_bga_fanout_zoom",
    3: "gerber_x2_tiles",
    4: "kicad_diff_layers",
    5: "viewport_3d_pin1_flex",
    6: "spice_bode_fft_smith",
    7: "channel_eye_com",
    8: "multiphysics_heatmaps",
    9: "datasheet_errata_pdf_300dpi",
    10: "lab_scope_logic_analyzer",
    11: "factory_aoi_xray_fa",
    12: "live_ui_screenshots",
}

_ERROR_HTTP_STATUS: dict[str, int] = {
    "INVALID_SCHEMA": 400,
    "SYMLINK_ESCAPE": 403,
    "SPEND_CAP_EXCEEDED": 402,
    "ENGINE_UNAVAILABLE": 503,
}

# Known native-vision and tool-message-vision families for honest static fallback probing
_KNOWN_TEXT_ONLY_PREFIXES = ("llama3:", "llama3.1", "codestral", "deepseek-coder", "starcoder", "offline")
_KNOWN_NO_TOOL_MSG_VISION_PREFIXES = ("ollama/", "qwen2.5vl", "qwen2-vl", "llava", "minicpm-v")


class VisionTileError(RuntimeError):
    """Fail-closed vision tile error."""

    def __init__(self, error_code: str, message: str) -> None:
        if error_code not in _ERROR_HTTP_STATUS:
            raise ValueError(f"Unknown vision error_code: {error_code!r}")
        super().__init__(f"{error_code}: {message}")
        self.error_code = error_code
        self.http_status = _ERROR_HTTP_STATUS[error_code]
        self.message = message

    def to_envelope(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error_code": self.error_code,
            "http_status": self.http_status,
            "message": self.message,
        }


@dataclasses.dataclass(frozen=True)
class EncodedVisionTile:
    metadata: dict[str, Any]
    webp_bytes: bytes
    cache_path: str
    cache_hit: bool
    encode_ms: float
    estimated_tokens: int


@dataclasses.dataclass(frozen=True)
class VisionDeliveryPlan:
    mode: str  # "tool_result_inline" | "user_message_followup" | "auxiliary_vision"
    message_role: str  # "tool" | "user" | "auxiliary"
    auxiliary_vision: dict[str, str] | None
    metadata: dict[str, Any]
    data_url: str
    estimated_tokens: int
    issue_44299_safe: bool
    issue_47742_safe: bool


_VALIDATOR: jsonschema.Draft202012Validator | None = None


def _get_validator() -> jsonschema.Draft202012Validator:
    global _VALIDATOR
    if _VALIDATOR is None:
        schema = json.loads(VISION_TILE_SCHEMA_PATH.read_text(encoding="utf-8"))
        _VALIDATOR = jsonschema.Draft202012Validator(schema)
    return _VALIDATOR


def jail_image_path(target: pathlib.Path | str, allowed_root: pathlib.Path | str) -> pathlib.Path:
    """Strictly enforce os.path.realpath symlink/traversal jail inside allowed_root (403 SYMLINK_ESCAPE)."""
    root_real = pathlib.Path(os.path.realpath(str(allowed_root)))
    raw = pathlib.Path(target)
    candidate = raw if raw.is_absolute() else (root_real / raw)
    cand_real = pathlib.Path(os.path.realpath(str(candidate)))
    try:
        cand_real.relative_to(root_real)
    except ValueError as exc:
        raise VisionTileError(
            "SYMLINK_ESCAPE",
            f"Vision tile path '{cand_real}' escapes allowed root '{root_real}'",
        ) from exc
    return cand_real


def pixel_to_nm(px_x: int, px_y: int, metadata: dict[str, Any]) -> tuple[int, int]:
    """Exact integer-nanometer affine transform from tile pixel coordinates to board coordinates."""
    w = int(metadata["width_px"])
    h = int(metadata["height_px"])
    if not (0 <= px_x < w and 0 <= px_y < h):
        raise VisionTileError("INVALID_SCHEMA", f"Pixel ({px_x}, {px_y}) out of tile bounds {w}x{h}")
    origin_x = int(metadata["origin_x_nm"])
    origin_y = int(metadata["origin_y_nm"])
    scale = int(metadata["nm_per_px"])
    return origin_x + px_x * scale, origin_y + px_y * scale


def nm_to_pixel(x_nm: int, y_nm: int, metadata: dict[str, Any]) -> tuple[int, int]:
    """Exact integer inverse mapping from board nm coordinates to nearest tile pixel."""
    origin_x = int(metadata["origin_x_nm"])
    origin_y = int(metadata["origin_y_nm"])
    scale = int(metadata["nm_per_px"])
    if scale < 1:
        raise VisionTileError("INVALID_SCHEMA", f"Invalid nm_per_px={scale}")
    dx = x_nm - origin_x
    dy = y_nm - origin_y
    px_x = (dx + scale // 2) // scale
    px_y = (dy + scale // 2) // scale
    return int(px_x), int(px_y)


def is_valid_webp_bytes(data: bytes) -> bool:
    return len(data) >= 12 and data[0:4] == b"RIFF" and data[8:12] == b"WEBP"


def estimate_tile_tokens(width_px: int, height_px: int) -> int:
    """Conservative vision-token estimator (~1 token per 28x28 patch, minimum 85 tokens)."""
    patches = ((width_px + 27) // 28) * ((height_px + 27) // 28)
    return max(85, patches)


def _import_pillow_image() -> Any:
    try:
        from PIL import Image
    except ImportError as exc:
        raise VisionTileError("ENGINE_UNAVAILABLE", f"Pillow is required for WebP tile encoding: {exc}") from exc
    return Image


def encode_webp_tile(
    image_path: pathlib.Path | str,
    *,
    allowed_root: pathlib.Path | str,
    cache_dir: pathlib.Path | str,
    channel: int,
    origin_x_nm: int,
    origin_y_nm: int,
    nm_per_px: int,
    layer: str,
    rev_id: int,
    max_dim_px: int = MAX_TILE_DIM_PX,
    quality: int = DEFAULT_WEBP_QUALITY,
) -> EncodedVisionTile:
    """Validate, symlink-jail, resize (<=1536 px), encode genuine WebP, SHA-256 cache, and schema-validate."""
    if channel not in VISION_CHANNELS:
        raise VisionTileError("INVALID_SCHEMA", f"Channel must be in 1..12, got {channel!r}")
    if not (1 <= int(max_dim_px) <= MAX_TILE_DIM_PX):
        raise VisionTileError("INVALID_SCHEMA", f"max_dim_px must be in 1..{MAX_TILE_DIM_PX}, got {max_dim_px}")
    if not (1 <= int(quality) <= 100):
        raise VisionTileError("INVALID_SCHEMA", f"quality must be in 1..100, got {quality}")
    if int(nm_per_px) < 1:
        raise VisionTileError("INVALID_SCHEMA", f"nm_per_px must be >= 1, got {nm_per_px}")
    if int(rev_id) < 0:
        raise VisionTileError("INVALID_SCHEMA", f"rev_id must be >= 0, got {rev_id}")
    if not layer.strip():
        raise VisionTileError("INVALID_SCHEMA", "layer must be non-empty")

    jailed = jail_image_path(image_path, allowed_root)
    if not jailed.is_file():
        raise VisionTileError("INVALID_SCHEMA", f"Image file does not exist: {jailed}")

    Image = _import_pillow_image()
    t0 = time.perf_counter()
    try:
        with Image.open(jailed) as img:
            rgb = img.convert("RGB")
            orig_w, orig_h = rgb.size
            if orig_w < 1 or orig_h < 1:
                raise VisionTileError("INVALID_SCHEMA", f"Invalid source image dimensions: {orig_w}x{orig_h}")
            effective_nm_per_px = int(nm_per_px)
            if max(orig_w, orig_h) > max_dim_px:
                scale_ratio = max_dim_px / float(max(orig_w, orig_h))
                new_w = max(1, min(max_dim_px, int(round(orig_w * scale_ratio))))
                new_h = max(1, min(max_dim_px, int(round(orig_h * scale_ratio))))
                rgb = rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)
                effective_nm_per_px = max(1, int(round(nm_per_px * (orig_w / float(new_w)))))
            out_w, out_h = rgb.size
            buf = io.BytesIO()
            rgb.save(buf, format="WEBP", quality=int(quality), method=2)
            webp_bytes = buf.getvalue()
    except VisionTileError:
        raise
    except Exception as exc:
        raise VisionTileError("INVALID_SCHEMA", f"Failed to decode/encode image '{jailed.name}': {exc}") from exc

    if not is_valid_webp_bytes(webp_bytes):
        raise VisionTileError("INVALID_SCHEMA", "Encoded output missing RIFF/WEBP magic header")

    digest = hashlib.sha256(webp_bytes).hexdigest()
    c_dir = pathlib.Path(cache_dir).resolve()
    c_dir.mkdir(parents=True, exist_ok=True)
    cache_file = c_dir / f"{digest}.webp"
    cache_hit = cache_file.is_file()
    if not cache_hit:
        tmp_file = c_dir / f"{digest}.tmp"
        tmp_file.write_bytes(webp_bytes)
        os.replace(tmp_file, cache_file)

    metadata: dict[str, Any] = {
        "channel": int(channel),
        "sha256": digest,
        "mime_type": "image/webp",
        "width_px": int(out_w),
        "height_px": int(out_h),
        "origin_x_nm": int(origin_x_nm),
        "origin_y_nm": int(origin_y_nm),
        "nm_per_px": int(effective_nm_per_px),
        "layer": layer.strip(),
        "rev_id": int(rev_id),
    }
    try:
        _get_validator().validate(metadata)
    except jsonschema.ValidationError as exc:
        raise VisionTileError("INVALID_SCHEMA", f"Tile metadata schema violation: {exc.message}") from exc

    encode_ms = (time.perf_counter() - t0) * 1000.0
    return EncodedVisionTile(
        metadata=metadata,
        webp_bytes=webp_bytes,
        cache_path=str(cache_file),
        cache_hit=cache_hit,
        encode_ms=round(encode_ms, 2),
        estimated_tokens=estimate_tile_tokens(out_w, out_h),
    )


def probe_model_vision_capabilities(
    provider: str,
    model: str,
    *,
    declared_supports_vision: bool | None = None,
    declared_tool_messages: bool | None = None,
) -> dict[str, Any]:
    """Probe native vision & tool-message-image support to prevent #44299 120s aux-LLM timeouts."""
    low_model = f"{provider}/{model}".lower()
    if declared_supports_vision is not None:
        supports_vision = bool(declared_supports_vision)
        src = "declared"
    elif any(tok in model.lower() for tok in _KNOWN_TEXT_ONLY_PREFIXES):
        supports_vision = False
        src = "heuristic_text_only"
    else:
        supports_vision = True
        src = "heuristic_vision"

    if not supports_vision:
        supports_tool_msgs = False
    elif declared_tool_messages is not None:
        supports_tool_msgs = bool(declared_tool_messages)
    elif any(tok in low_model for tok in _KNOWN_NO_TOOL_MSG_VISION_PREFIXES):
        # Issue #47742: providers/models that drop images inside tool-role messages
        supports_tool_msgs = False
    else:
        supports_tool_msgs = True

    return {
        "provider": provider,
        "model": model,
        "supports_vision": supports_vision,
        "supports_vision_tool_messages": supports_tool_msgs,
        "auxiliary_vision_needed": not supports_vision,
        "source": src,
    }


def route_vision_delivery(
    tile: EncodedVisionTile,
    *,
    supports_vision: bool,
    supports_vision_tool_messages: bool,
    aux_vision_provider: str = "ollama",
    aux_vision_model: str = "qwen2.5vl:7b",
    turn_token_budget: int = 8000,
    tokens_used: int = 0,
) -> VisionDeliveryPlan:
    """Enforce #44299 (omit aux when native vision) & #47742 (user-msg image fallback) + per-turn token cap."""
    if tokens_used + tile.estimated_tokens > turn_token_budget:
        raise VisionTileError(
            "SPEND_CAP_EXCEEDED",
            f"Vision tile exceeds per-turn token cap: {tokens_used} + {tile.estimated_tokens} > {turn_token_budget}",
        )

    b64 = base64.b64encode(tile.webp_bytes).decode("ascii")
    data_url = f"data:image/webp;base64,{b64}"

    if not supports_vision:
        return VisionDeliveryPlan(
            mode="auxiliary_vision",
            message_role="auxiliary",
            auxiliary_vision={"provider": aux_vision_provider, "model": aux_vision_model},
            metadata=dict(tile.metadata),
            data_url=data_url,
            estimated_tokens=tile.estimated_tokens,
            issue_44299_safe=True,
            issue_47742_safe=True,
        )

    if not supports_vision_tool_messages:
        # #47742: inject image into follow-up user message block rather than tool result
        return VisionDeliveryPlan(
            mode="user_message_followup",
            message_role="user",
            auxiliary_vision=None,
            metadata=dict(tile.metadata),
            data_url=data_url,
            estimated_tokens=tile.estimated_tokens,
            issue_44299_safe=True,
            issue_47742_safe=True,
        )

    return VisionDeliveryPlan(
        mode="tool_result_inline",
        message_role="tool",
        auxiliary_vision=None,
        metadata=dict(tile.metadata),
        data_url=data_url,
        estimated_tokens=tile.estimated_tokens,
        issue_44299_safe=True,
        issue_47742_safe=True,
    )


def run_with_backoff(fn: Any, *, max_retries: int = DEFAULT_MAX_RETRIES, base_delay_sec: float = 0.01) -> Any:
    """Bounded 3x exponential backoff helper; re-raises final error honestly."""
    attempts = max(1, min(int(max_retries), 3))
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if idx + 1 < attempts and base_delay_sec > 0:
                time.sleep(base_delay_sec * (2**idx))
    assert last_exc is not None
    raise last_exc
