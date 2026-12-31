"""Stage 1 unit tests: manifests (S1.01), JSON schemas (S1.02), and engine_transport (S1.03)."""

from __future__ import annotations

import json
import pathlib
import sys
import tomllib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

import engine_transport  # noqa: E402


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


def test_s102_canonical_schemas_valid() -> None:
    expected = (
        "board.schema.json",
        "parts_lock.schema.json",
        "command.schema.json",
        "error.schema.json",
        "vision_tile.schema.json",
        "ticket.schema.json",
        "mcp_2026.schema.json",
    )
    for name in expected:
        schema = json.loads((REPO_ROOT / "schemas" / name).read_text(encoding="utf-8"))
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False

    err_schema = json.loads((REPO_ROOT / "schemas" / "error.schema.json").read_text(encoding="utf-8"))
    assert len(err_schema["properties"]["error_code"]["enum"]) == 23


def test_s103_engine_transport_and_deterministic_env() -> None:
    env = engine_transport.deterministic_env({})
    assert env == {"LC_NUMERIC": "C", "PYTHONUTF8": "1", "ATO_TELEMETRY": "0"}

    specs = engine_transport.load_registry(REPO_ROOT / "engines" / "registry.toml")
    ids = {s.engine_id for s in specs}
    assert {"kicad", "ngspice", "freerouting", "typst", "narad"} <= ids
    transports = {s.transport for s in specs}
    assert engine_transport.EngineTransport.LOCAL_SUBPROCESS in transports
    assert engine_transport.EngineTransport.PYTHON_VENV in transports
    assert engine_transport.EngineTransport.LOCAL_CONTAINER in transports
    assert engine_transport.EngineTransport.REMOTE_SSH in transports

    core_results = engine_transport.probe_profile("core", REPO_ROOT)
    kicad = next(r for r in core_results if r.engine_id == "kicad")
    assert kicad.found is True
    assert kicad.source == "vd-runtime"
    assert "10.0.8" in kicad.version
