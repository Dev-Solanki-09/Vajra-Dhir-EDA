"""Flat EngineTransport resolver probing .vd-runtime -> .vajra/engines -> PATH (ADR-0003)."""

from __future__ import annotations

import dataclasses
import enum
import os
import pathlib
import shutil
import subprocess
import tomllib


class EngineTransport(str, enum.Enum):
    IN_PROCESS = "InProcess"
    PYTHON_VENV = "PythonVenv"
    LOCAL_SUBPROCESS = "LocalSubprocess"
    LOCAL_CONTAINER = "LocalContainer"
    REMOTE_SSH = "RemoteSSH"


PROFILES = ("core", "extended", "oci-heavy")
_PROFILE_ORDER = {"core": 0, "extended": 1, "oci-heavy": 2}


@dataclasses.dataclass(frozen=True)
class EngineSpec:
    engine_id: str
    display_name: str
    binary: str
    runtime_rel_paths: tuple[str, ...]
    allow_path_fallback: bool
    transport: EngineTransport
    profile: str
    license: str
    required: bool


@dataclasses.dataclass(frozen=True)
class ProbeResult:
    engine_id: str
    found: bool
    source: str  # "vd-runtime" | "vajra-home" | "PATH" | "missing"
    resolved_path: str
    version: str
    transport: str
    profile: str
    required: bool


def deterministic_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return subprocess env enforcing deterministic locale, UTF-8, and zero telemetry."""
    env = dict(os.environ if base_env is None else base_env)
    env["LC_NUMERIC"] = "C"
    env["PYTHONUTF8"] = "1"
    env["ATO_TELEMETRY"] = "0"
    return env


def load_registry(registry_path: pathlib.Path) -> list[EngineSpec]:
    data = tomllib.loads(registry_path.read_text(encoding="utf-8"))
    specs: list[EngineSpec] = []
    for eid, raw in data.get("engines", {}).items():
        specs.append(
            EngineSpec(
                engine_id=eid,
                display_name=str(raw["display_name"]),
                binary=str(raw["binary"]),
                runtime_rel_paths=tuple(str(p) for p in raw.get("runtime_rel_paths", [])),
                allow_path_fallback=bool(raw.get("allow_path_fallback", True)),
                transport=EngineTransport(str(raw["transport"])),
                profile=str(raw["profile"]),
                license=str(raw.get("license", "UNKNOWN")),
                required=bool(raw.get("required", False)),
            )
        )
    return specs


def resolve_engine_path(
    spec: EngineSpec,
    repo_root: pathlib.Path,
    vajra_home: pathlib.Path | None = None,
) -> tuple[str, str]:
    """Probe .vd-runtime first, then ~/.vajra/engines, then PATH."""
    home = vajra_home if vajra_home is not None else (pathlib.Path.home() / ".vajra" / "engines")
    search_roots = [
        ("vd-runtime", repo_root / ".vd-runtime"),
        ("vajra-home", home),
    ]
    for source_label, root in search_roots:
        for rel in spec.runtime_rel_paths:
            candidate = root / rel
            if candidate.is_file():
                return source_label, str(candidate)

    if not spec.allow_path_fallback:
        return "missing", ""

    on_path = shutil.which(spec.binary)
    if on_path:
        return "PATH", on_path
    return "missing", ""


def _read_version(executable: str, engine_id: str) -> str:
    if not executable or executable.endswith(".jar"):
        return "staged_jar" if executable.endswith(".jar") else ""
    flag = "-V" if engine_id == "graphviz" else ("-v" if engine_id == "perl" else ("-version" if engine_id == "freerouting" else "--version"))
    try:
        proc = subprocess.run(
            [executable, flag],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=deterministic_env(),
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"probe_error:{type(exc).__name__}"
    lines = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
    return lines[0][:120] if lines else f"exit_{proc.returncode}"


def probe_profile(
    profile: str,
    repo_root: pathlib.Path,
    registry_path: pathlib.Path | None = None,
    vajra_home: pathlib.Path | None = None,
) -> list[ProbeResult]:
    if profile not in _PROFILE_ORDER:
        raise ValueError(f"Unknown profile '{profile}'. Expected one of {PROFILES}.")
    reg = registry_path if registry_path is not None else (repo_root / "engines" / "registry.toml")
    max_tier = _PROFILE_ORDER[profile]
    results: list[ProbeResult] = []
    for spec in load_registry(reg):
        if _PROFILE_ORDER.get(spec.profile, 99) > max_tier:
            continue
        source, path = resolve_engine_path(spec, repo_root, vajra_home)
        ver = _read_version(path, spec.engine_id) if path else ""
        results.append(
            ProbeResult(
                engine_id=spec.engine_id,
                found=bool(path),
                source=source,
                resolved_path=path,
                version=ver,
                transport=spec.transport.value,
                profile=spec.profile,
                required=spec.required,
            )
        )
    return results
