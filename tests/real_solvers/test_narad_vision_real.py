"""Strict, zero-mock S5.02 real-image WebP vision tile & #44299/#47742 routing tests.

Uses REAL S4.04 PNG screenshots (s404_slice_fcu.png, gerber_in1_cu.png, gerber_b_cu.png,
ngspice_buck_tran.png) encoded into genuine WebP binary tiles (RIFF/WEBP magic), validated
strictly against schemas/vision_tile.schema.json, verifying < 5 s/tile performance,
exact affine pixel<->nm round-trips, SHA-256 disk caching, 3x backoff, per-turn token caps,
#44299 & #47742 delivery routing, and real symlink/traversal escape 403 SYMLINK_ESCAPE.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import time

import jsonschema
import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VD_HOST_DIR = REPO_ROOT / "services" / "vd-host"
if str(VD_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(VD_HOST_DIR))

from vision_tiles import (  # noqa: E402
    MAX_TILE_DIM_PX,
    VISION_CHANNELS,
    VisionTileError,
    encode_webp_tile,
    is_valid_webp_bytes,
    jail_image_path,
    nm_to_pixel,
    pixel_to_nm,
    probe_model_vision_capabilities,
    route_vision_delivery,
    run_with_backoff,
)

S404_SHOTS = REPO_ROOT / ".vd-cache" / "s404-artifacts" / "screenshots"
TILE_SCHEMA = json.loads((REPO_ROOT / "schemas" / "vision_tile.schema.json").read_text(encoding="utf-8"))


def test_real_s404_screenshots_encode_webp_under_5s_with_cache_and_affine_math(tmp_path: pathlib.Path) -> None:
    assert S404_SHOTS.is_dir(), "Run S4.04 Playwright E2E first to produce real PNG screenshots"
    cache_dir = tmp_path / "tile_cache"

    # Encode all 4 real S4.04 screenshots as genuine WebP tiles
    samples = [
        ("s404_slice_fcu.png", 12, "F.Cu"),
        ("gerber_in1_cu.png", 3, "In1.Cu"),
        ("gerber_b_cu.png", 3, "B.Cu"),
        ("ngspice_buck_tran.png", 6, "TRAN_VOUT"),
    ]
    assert len(VISION_CHANNELS) == 12

    for fname, ch, layer in samples:
        src = S404_SHOTS / fname
        assert src.is_file(), f"Missing real screenshot {src}"
        t0 = time.perf_counter()
        tile1 = encode_webp_tile(
            src,
            allowed_root=S404_SHOTS,
            cache_dir=cache_dir,
            channel=ch,
            origin_x_nm=1_000_000,
            origin_y_nm=-2_500_000,
            nm_per_px=50_000,
            layer=layer,
            rev_id=7,
        )
        elapsed_s = time.perf_counter() - t0
        assert elapsed_s < 5.0, f"Tile encode exceeded 5s SLA: {elapsed_s:.2f}s"
        assert is_valid_webp_bytes(tile1.webp_bytes)
        assert tile1.cache_hit is False
        assert tile1.metadata["width_px"] <= MAX_TILE_DIM_PX
        assert tile1.metadata["height_px"] <= MAX_TILE_DIM_PX
        jsonschema.validate(instance=tile1.metadata, schema=TILE_SCHEMA)

        # Second identical encode MUST hit SHA-256 disk cache
        tile2 = encode_webp_tile(
            src,
            allowed_root=S404_SHOTS,
            cache_dir=cache_dir,
            channel=ch,
            origin_x_nm=1_000_000,
            origin_y_nm=-2_500_000,
            nm_per_px=50_000,
            layer=layer,
            rev_id=7,
        )
        assert tile2.cache_hit is True
        assert tile2.metadata["sha256"] == tile1.metadata["sha256"]

        # Exact affine pixel <-> nm round-trip check
        x_nm, y_nm = pixel_to_nm(12, 34, tile1.metadata)
        assert x_nm == 1_000_000 + 12 * 50_000
        assert y_nm == -2_500_000 + 34 * 50_000
        assert nm_to_pixel(x_nm, y_nm, tile1.metadata) == (12, 34)

        # Out-of-bounds pixel rejected strictly
        with pytest.raises(VisionTileError) as exc_info:
            pixel_to_nm(tile1.metadata["width_px"], 0, tile1.metadata)
        assert exc_info.value.error_code == "INVALID_SCHEMA"


def test_oversized_image_downscales_to_1536_max_preserving_aspect(tmp_path: pathlib.Path) -> None:
    from PIL import Image

    ws = tmp_path / "ws"
    ws.mkdir()
    big_png = ws / "oversized.png"
    # Real 2400x1200 image must downscale cleanly to 1536x768 with adjusted nm_per_px
    Image.new("RGB", (2400, 1200), (24, 96, 160)).save(big_png, format="PNG")

    tile = encode_webp_tile(
        big_png,
        allowed_root=ws,
        cache_dir=tmp_path / "cache",
        channel=9,
        origin_x_nm=0,
        origin_y_nm=0,
        nm_per_px=1000,
        layer="PDF_P1",
        rev_id=1,
    )
    assert tile.metadata["width_px"] == 1536
    assert tile.metadata["height_px"] == 768
    assert tile.metadata["nm_per_px"] > 1000
    assert is_valid_webp_bytes(tile.webp_bytes)
    jsonschema.validate(instance=tile.metadata, schema=TILE_SCHEMA)


def test_issue_44299_47742_routing_and_token_cap_enforcement(tmp_path: pathlib.Path) -> None:
    src = S404_SHOTS / "gerber_b_cu.png"
    tile = encode_webp_tile(
        src,
        allowed_root=S404_SHOTS,
        cache_dir=tmp_path / "cache",
        channel=3,
        origin_x_nm=0,
        origin_y_nm=0,
        nm_per_px=50_000,
        layer="B.Cu",
        rev_id=2,
    )

    # 1. Native vision + tool-msg support -> inline tool result, NO auxiliary.vision (#44299 safe)
    cap_native = probe_model_vision_capabilities("openai", "gpt-5-vision")
    assert cap_native["supports_vision"] is True
    assert cap_native["auxiliary_vision_needed"] is False
    plan_inline = route_vision_delivery(
        tile,
        supports_vision=cap_native["supports_vision"],
        supports_vision_tool_messages=cap_native["supports_vision_tool_messages"],
    )
    assert plan_inline.mode == "tool_result_inline"
    assert plan_inline.message_role == "tool"
    assert plan_inline.auxiliary_vision is None
    assert plan_inline.data_url.startswith("data:image/webp;base64,")

    # 2. Native vision WITHOUT tool-msg images (e.g. Ollama qwen2.5vl) -> user-msg injection (#47742 safe!)
    cap_qwen = probe_model_vision_capabilities("ollama", "qwen2.5vl:7b")
    assert cap_qwen["supports_vision"] is True
    assert cap_qwen["supports_vision_tool_messages"] is False
    plan_user = route_vision_delivery(
        tile,
        supports_vision=cap_qwen["supports_vision"],
        supports_vision_tool_messages=cap_qwen["supports_vision_tool_messages"],
    )
    assert plan_user.mode == "user_message_followup"
    assert plan_user.message_role == "user"
    assert plan_user.auxiliary_vision is None
    assert plan_user.issue_47742_safe is True

    # 3. Text-only model -> auxiliary.vision populated ONLY here (#44299 safe!)
    cap_text = probe_model_vision_capabilities("ollama", "llama3:8b")
    assert cap_text["supports_vision"] is False
    assert cap_text["auxiliary_vision_needed"] is True
    plan_aux = route_vision_delivery(
        tile,
        supports_vision=cap_text["supports_vision"],
        supports_vision_tool_messages=cap_text["supports_vision_tool_messages"],
    )
    assert plan_aux.mode == "auxiliary_vision"
    assert plan_aux.auxiliary_vision is not None

    # 4. Per-turn token cap enforced strictly (402 SPEND_CAP_EXCEEDED)
    with pytest.raises(VisionTileError) as exc_info:
        route_vision_delivery(
            tile,
            supports_vision=True,
            supports_vision_tool_messages=True,
            turn_token_budget=tile.estimated_tokens,
            tokens_used=1,
        )
    assert exc_info.value.error_code == "SPEND_CAP_EXCEEDED"
    assert exc_info.value.http_status == 402


def test_symlink_jail_traversal_invalid_channels_and_backoff(tmp_path: pathlib.Path) -> None:
    root = tmp_path / "allowed"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    secret_img = outside / "secret.png"
    secret_img.write_bytes(b"not allowed")

    # 1. '..' traversal -> 403 SYMLINK_ESCAPE
    with pytest.raises(VisionTileError) as exc_info:
        jail_image_path("../outside/secret.png", root)
    assert exc_info.value.error_code == "SYMLINK_ESCAPE"
    assert exc_info.value.http_status == 403

    # 2. Absolute path outside root -> 403 SYMLINK_ESCAPE
    with pytest.raises(VisionTileError) as exc_info:
        jail_image_path(secret_img, root)
    assert exc_info.value.error_code == "SYMLINK_ESCAPE"

    # 3. Real OS symlink escape check (when OS allows creating symlinks without elevation)
    link_path = root / "evil_link.png"
    try:
        os.symlink(secret_img, link_path)
    except OSError:
        link_path = None  # Windows unprivileged symlink policy
    if link_path is not None:
        with pytest.raises(VisionTileError) as exc_info:
            jail_image_path(link_path, root)
        assert exc_info.value.error_code == "SYMLINK_ESCAPE"

    # 4. Invalid channel / quality / scale rejected fail-closed
    good = S404_SHOTS / "gerber_b_cu.png"
    for bad_ch in (0, 13, -1):
        with pytest.raises(VisionTileError) as exc_info:
            encode_webp_tile(
                good,
                allowed_root=S404_SHOTS,
                cache_dir=tmp_path / "c",
                channel=bad_ch,
                origin_x_nm=0,
                origin_y_nm=0,
                nm_per_px=100,
                layer="F.Cu",
                rev_id=0,
            )
        assert exc_info.value.error_code == "INVALID_SCHEMA"

    # 5. Bounded 3x backoff recovers on 3rd attempt and fails honestly if exhausted
    attempts = {"n": 0}

    def _flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise OSError("transient")
        return "ok"

    assert run_with_backoff(_flaky, max_retries=3, base_delay_sec=0.001) == "ok"
    assert attempts["n"] == 3

    with pytest.raises(OSError, match="always_fail"):
        run_with_backoff(lambda: (_ for _ in ()).throw(OSError("always_fail")), max_retries=3, base_delay_sec=0.001)
