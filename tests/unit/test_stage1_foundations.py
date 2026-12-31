"""Stage 1 deep unit tests: manifests (S1.01), real schema validation (S1.02), and engine_transport (S1.03)."""

from __future__ import annotations

import json
import pathlib
import sys
import tomllib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

import engine_transport  # noqa: E402


def _validate_minimal(schema: dict, payload: dict) -> list[str]:
    """Lightweight stdlib Draft 2020-12 subset validator (no external deps needed)."""
    errors: list[str] = []
    if schema.get("additionalProperties") is False:
        extra = set(payload.keys()) - set(schema.get("properties", {}).keys())
        if extra:
            errors.append(f"unexpected keys: {sorted(extra)}")
    for req in schema.get("required", []):
        if req not in payload:
            errors.append(f"missing required key: {req}")
    for key, spec in schema.get("properties", {}).items():
        if key not in payload:
            continue
        val = payload[key]
        if "const" in spec and val != spec["const"]:
            errors.append(f"{key}: expected const {spec['const']!r}, got {val!r}")
        if "enum" in spec and val not in spec["enum"]:
            errors.append(f"{key}: {val!r} not in enum")
        stype = spec.get("type")
        if stype == "integer" and (isinstance(val, bool) or not isinstance(val, int)):
            errors.append(f"{key}: expected integer")
        if stype == "string" and not isinstance(val, str):
            errors.append(f"{key}: expected string")
        if stype == "boolean" and not isinstance(val, bool):
            errors.append(f"{key}: expected boolean")
        if stype == "integer" and isinstance(val, int) and not isinstance(val, bool):
            if "minimum" in spec and val < spec["minimum"]:
                errors.append(f"{key}: below minimum {spec['minimum']}")
            if "maximum" in spec and val > spec["maximum"]:
                errors.append(f"{key}: above maximum {spec['maximum']}")
    return errors


def test_s101_manifests_and_gitattributes() -> None:
    mise = tomllib.loads((REPO_ROOT / "mise.toml").read_text(encoding="utf-8"))
    assert mise["tools"]["node"] == "24"
    assert mise["tools"]["python"] == "3.14"
    assert mise["env"]["LC_NUMERIC"] == "C"
    assert mise["env"]["PYTHONUTF8"] == "1"
    assert mise["env"]["ATO_TELEMETRY"] == "0"

    ga = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    for token in ("*.kicad_pcb text eol=lf", "*.py text eol=lf", "*.txt text eol=lf"):
        assert token in ga

    for name in ("registry.toml", "lock.toml", "fab_rotation_offsets.toml"):
        parsed = tomllib.loads((REPO_ROOT / "engines" / name).read_text(encoding="utf-8"))
        assert parsed["meta"]["schema_version"] == 1

    pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    assert pkg["engines"]["node"] == ">=24.0.0"


def test_s102_canonical_schemas_accept_valid_and_reject_invalid_payloads() -> None:
    schemas = {
        name: json.loads((REPO_ROOT / "schemas" / name).read_text(encoding="utf-8"))
        for name in (
            "board.schema.json",
            "parts_lock.schema.json",
            "command.schema.json",
            "error.schema.json",
            "vision_tile.schema.json",
            "ticket.schema.json",
            "mcp_2026.schema.json",
        )
    }
    for s in schemas.values():
        assert s["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert s["additionalProperties"] is False

    # Error schema: valid passes, unknown code or ok=True rejected
    err_s = schemas["error.schema.json"]
    assert len(err_s["properties"]["error_code"]["enum"]) == 23
    assert _validate_minimal(
        err_s,
        {"ok": False, "error_code": "KERNEL_LOCK_VIOLATION", "http_status": 423, "message": "locked"},
    ) == []
    assert _validate_minimal(
        err_s,
        {"ok": True, "error_code": "FAKE_CODE", "http_status": 200, "message": "bad", "extra": 1},
    )

    # Board schema: rejects extra fields, bad layer count, invalid evidence state
    board_s = schemas["board.schema.json"]
    assert _validate_minimal(
        board_s,
        {
            "schema_version": 1,
            "project_id": "p1",
            "name": "golden",
            "layers": 4,
            "evidence_state": "S1_SIM_VERIFIED",
            "dimensions_nm": {"width_nm": 50_000_000, "height_nm": 40_000_000},
        },
    ) == []
    assert _validate_minimal(
        board_s,
        {"schema_version": 2, "project_id": "p1", "name": "x", "layers": 0, "evidence_state": "FABRICATED"},
    )

    # Vision tile: rejects channel 13 and oversize tile
    vt_s = schemas["vision_tile.schema.json"]
    assert _validate_minimal(
        vt_s,
        {
            "channel": 13,
            "sha256": "a" * 64,
            "mime_type": "image/png",
            "width_px": 4096,
            "height_px": 4096,
            "origin_x_nm": 0,
            "origin_y_nm": 0,
            "nm_per_px": 0,
            "layer": "F.Cu",
            "rev_id": -1,
        },
    )


def test_s103_engine_transport_honesty_and_deterministic_env(tmp_path: pathlib.Path) -> None:
    env = engine_transport.deterministic_env({})
    assert env == {"LC_NUMERIC": "C", "PYTHONUTF8": "1", "ATO_TELEMETRY": "0"}

    specs = engine_transport.load_registry(REPO_ROOT / "engines" / "registry.toml")
    by_id = {s.engine_id: s for s in specs}
    assert by_id["freerouting"].allow_path_fallback is False
    assert by_id["narad"].allow_path_fallback is False

    # Empty runtime roots MUST NOT falsely report missing staged engines as OK just because java/python are on PATH
    empty_root = tmp_path / "empty_repo"
    empty_home = tmp_path / "empty_home"
    empty_root.mkdir()
    empty_home.mkdir()
    empty_results = engine_transport.probe_profile(
        "core",
        empty_root,
        registry_path=REPO_ROOT / "engines" / "registry.toml",
        vajra_home=empty_home,
    )
    by_empty = {r.engine_id: r for r in empty_results}
    assert by_empty["freerouting"].found is False
    assert by_empty["freerouting"].source == "missing"
    assert by_empty["narad"].found is False
    assert by_empty["narad"].source == "missing"

    core_results = engine_transport.probe_profile("core", REPO_ROOT)
    by_res = {r.engine_id: r for r in core_results}
    kicad_runtime = REPO_ROOT / ".vd-runtime" / "kicad"
    if kicad_runtime.is_dir():
        assert by_res["kicad"].found is True
        assert by_res["kicad"].source == "vd-runtime"
        assert "10.0.8" in by_res["kicad"].version
    else:
        # Clean CI runner without staged portable .vd-runtime/kicad: probe MUST report honestly (never fake OK)
        assert by_res["kicad"].source in ("vd-runtime", "system-path", "missing")
        if by_res["kicad"].found:
            assert by_res["kicad"].resolved_path != ""
        else:
            assert by_res["kicad"].resolved_path == ""
    # Real freerouting.jar is now staged in .vd-runtime; verify it NEVER resolves via PATH fallback
    fr_jar = REPO_ROOT / ".vd-runtime" / "freerouting" / "freerouting.jar"
    if fr_jar.is_file():
        assert by_res["freerouting"].found is True
        assert by_res["freerouting"].source == "vd-runtime"
        assert by_res["freerouting"].resolved_path.endswith("freerouting.jar")
    else:
        assert by_res["freerouting"].found is False
    # Real narad-venv is now staged in .vd-runtime; verify it NEVER resolves via PATH fallback
    narad_py_win = REPO_ROOT / ".vd-runtime" / "narad-venv" / "Scripts" / "python.exe"
    narad_py_posix = REPO_ROOT / ".vd-runtime" / "narad-venv" / "bin" / "python"
    if narad_py_win.is_file() or narad_py_posix.is_file():
        assert by_res["narad"].found is True
        assert by_res["narad"].source == "vd-runtime"
        assert "narad-venv" in by_res["narad"].resolved_path
    else:
        assert by_res["narad"].found is False
