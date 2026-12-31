"""Real FreeRouting 2.6.0 adapter with strict no-bare-Java fallback, JVM check & DSN/SES validation."""

from __future__ import annotations

import pathlib
import re
import shutil
from typing import Any

from .common import (
    AdapterError,
    AdapterResult,
    EngineMeta,
    check_balanced_sexpr,
    jail_path,
    resolve_repo_root,
    run_subprocess,
    sha256_file,
)

MIN_JAVA_MAJOR_FR26 = 25
_JAVA_VER_RE = re.compile(r'version\s+"(\d+)(?:\.(\d+))?(?:\.(\d+))?[^"]*"')
_OFFLINE_FLAG = "--feature_flags.offline_mode=true"


def parse_java_major(version_output: str) -> int | None:
    """Parse Java major version from `java -version` output (handles '1.8.0_503' -> 8, '21.0.5' -> 21)."""
    m = _JAVA_VER_RE.search(version_output)
    if not m:
        return None
    first = int(m.group(1))
    second = int(m.group(2)) if m.group(2) is not None else 0
    return second if first == 1 and second > 0 else first


def probe_java_runtime(
    java_bin: str | None = None,
    *,
    repo_root: pathlib.Path | None = None,
    vajra_home: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Probe Java runtime: explicit java_bin -> .vd-runtime/jdk -> ~/.vajra/engines/jdk -> PATH."""
    source = "explicit"
    resolved = ""
    if java_bin:
        resolved = java_bin
    else:
        root = repo_root if repo_root is not None else resolve_repo_root()
        home = vajra_home if vajra_home is not None else (pathlib.Path.home() / ".vajra" / "engines")
        candidates: list[tuple[str, pathlib.Path]] = [
            ("vd-runtime", root / ".vd-runtime" / "jdk" / "bin" / "java.exe"),
            ("vd-runtime", root / ".vd-runtime" / "jdk" / "bin" / "java"),
            ("vajra-home", home / "jdk" / "bin" / "java.exe"),
            ("vajra-home", home / "jdk" / "bin" / "java"),
        ]
        for src, cand in candidates:
            if cand.is_file():
                source = src
                resolved = str(cand.resolve())
                break
        if not resolved:
            on_path = shutil.which("java")
            if on_path:
                source = "PATH"
                resolved = on_path

    if not resolved:
        return {"found": False, "path": "", "source": "missing", "major": None, "raw": ""}
    p = pathlib.Path(resolved).expanduser().resolve()
    if not p.is_file():
        return {"found": False, "path": "", "source": "missing", "major": None, "raw": ""}
    out = run_subprocess([str(p), "-version"], timeout_sec=10.0, engine_id="java")
    raw = (out.stdout + "\n" + out.stderr).strip()
    return {
        "found": out.returncode == 0,
        "path": str(p),
        "source": source,
        "major": parse_java_major(raw),
        "raw": raw.splitlines()[0][:120] if raw else "",
    }


def probe_freerouting(
    repo_root: pathlib.Path | None = None,
    vajra_home: pathlib.Path | None = None,
) -> dict[str, Any]:
    """
    Locate real FreeRouting JAR or native binary.
    Strictly honors allow_path_fallback=false so bare `java` on PATH is never reported as FreeRouting.
    """
    root = repo_root if repo_root is not None else resolve_repo_root()
    home = vajra_home if vajra_home is not None else (pathlib.Path.home() / ".vajra" / "engines")
    candidates: list[tuple[str, pathlib.Path, str]] = [
        ("vd-runtime", root / ".vd-runtime" / "freerouting" / "freerouting.jar", "jar"),
        ("vd-runtime", root / ".vd-runtime" / "bin" / "freerouting.exe", "native"),
        ("vd-runtime", root / ".vd-runtime" / "bin" / "freerouting", "native"),
        ("vajra-home", home / "freerouting" / "freerouting.jar", "jar"),
        ("vajra-home", home / "bin" / "freerouting.exe", "native"),
        ("vajra-home", home / "bin" / "freerouting", "native"),
    ]
    for src, cand, kind in candidates:
        if cand.is_file():
            return {
                "found": True,
                "kind": kind,
                "source": src,
                "resolved_path": str(cand.resolve()),
                "allow_path_fallback": False,
            }
    return {
        "found": False,
        "kind": "missing",
        "source": "missing",
        "resolved_path": "",
        "allow_path_fallback": False,
    }


def validate_dsn_text(text: str, *, label: str = "board.dsn") -> dict[str, Any]:
    """Strictly validate Specctra DSN content before handing it to FreeRouting."""
    stripped = text.strip()
    if not stripped:
        raise AdapterError("INVALID_SCHEMA", f"{label}: DSN file is empty")
    if not stripped.startswith("(pcb"):
        raise AdapterError("INVALID_SCHEMA", f"{label}: DSN must begin with '(pcb'")
    check_balanced_sexpr(stripped, label=label)
    for required_section in ("(structure", "(network"):
        if required_section not in stripped:
            raise AdapterError("INVALID_SCHEMA", f"{label}: DSN missing required section '{required_section}'")
    net_count = len(re.findall(r"\(\s*net\s+", stripped))
    return {"label": label, "bytes": len(text.encode("utf-8")), "net_count": net_count}


def validate_ses_text(text: str, *, label: str = "board.ses") -> dict[str, Any]:
    """Strictly validate Specctra SES output emitted by FreeRouting."""
    stripped = text.strip()
    if not stripped:
        raise AdapterError("INVALID_SCHEMA", f"{label}: SES file is empty")
    if not stripped.startswith("(session"):
        raise AdapterError("INVALID_SCHEMA", f"{label}: SES must begin with '(session'")
    check_balanced_sexpr(stripped, label=label)
    if "(routes" not in stripped:
        raise AdapterError("INVALID_SCHEMA", f"{label}: SES missing required '(routes' section")
    wire_count = len(re.findall(r"\(\s*wire\b", stripped))
    via_count = len(re.findall(r"\(\s*via\b", stripped))
    return {
        "label": label,
        "bytes": len(text.encode("utf-8")),
        "wire_count": wire_count,
        "via_count": via_count,
    }


def build_cli_args(
    executable: str,
    *,
    kind: str,
    dsn_path: pathlib.Path,
    ses_path: pathlib.Path,
    java_bin: str | None = None,
    max_passes: int = 20,
    num_threads: int = 1,
    offline_mode: bool = True,
    kicad_pro_path: pathlib.Path | None = None,
) -> list[str]:
    """Construct strict shell=False FreeRouting CLI invocation."""
    if max_passes < 1 or num_threads < 1:
        raise AdapterError("INVALID_SCHEMA", "max_passes and num_threads must be >= 1")
    if kind == "jar":
        if not java_bin:
            raise AdapterError("ENGINE_UNAVAILABLE", "Java executable required to run freerouting.jar")
        argv = [java_bin, "-Djava.awt.headless=true", "-jar", executable]
    elif kind == "native":
        argv = [executable]
    else:
        raise AdapterError("INVALID_SCHEMA", f"Unsupported FreeRouting executable kind '{kind}'")

    design_arg = f"{dsn_path}+{kicad_pro_path}" if kicad_pro_path is not None else str(dsn_path)
    argv.extend(["--gui.enabled=false", "-de", design_arg, "-do", str(ses_path), "-mp", str(max_passes), "-mt", str(num_threads)])
    if offline_mode:
        argv.append(_OFFLINE_FLAG)
    return argv


class FreeroutingAdapter:
    """Real FreeRouting 2.6.0 autorouter adapter (zero bare-Java fake detection)."""

    def __init__(
        self,
        *,
        executable_path: str | None = None,
        java_bin: str | None = None,
        min_java_major: int = MIN_JAVA_MAJOR_FR26,
        repo_root: pathlib.Path | None = None,
        vajra_home: pathlib.Path | None = None,
    ) -> None:
        self._min_java_major = int(min_java_major)
        self._java_bin = java_bin
        self._repo_root = repo_root
        self._vajra_home = vajra_home

        if executable_path is not None:
            p = pathlib.Path(executable_path).expanduser().resolve()
            if not p.is_file():
                raise AdapterError("ENGINE_UNAVAILABLE", f"FreeRouting artifact not found at {p}")
            self._path = str(p)
            self._kind = "jar" if p.suffix.lower() == ".jar" else "native"
            self._source = "explicit"
        else:
            probe = probe_freerouting(repo_root=repo_root, vajra_home=vajra_home)
            if not probe["found"]:
                raise AdapterError(
                    "ENGINE_UNAVAILABLE",
                    "FreeRouting binary/JAR not found in .vd-runtime/ or ~/.vajra/engines/ (PATH fallback disabled)",
                    remediation="Stage freerouting.jar (2.6.0) in .vd-runtime/freerouting/freerouting.jar with JVM >= 25.",
                )
            self._path = str(probe["resolved_path"])
            self._kind = str(probe["kind"])
            self._source = str(probe["source"])

    def _require_compatible_java(self) -> dict[str, Any]:
        java_info = probe_java_runtime(
            self._java_bin,
            repo_root=self._repo_root,
            vajra_home=self._vajra_home,
        )
        if not java_info["found"]:
            raise AdapterError(
                "ENGINE_UNAVAILABLE",
                "Java runtime not found for freerouting.jar",
                remediation=f"Install JVM >= {self._min_java_major} (e.g., Temurin 21).",
            )
        major = java_info.get("major")
        if major is None or major < self._min_java_major:
            raise AdapterError(
                "TOOL_VERSION_MISMATCH",
                f"FreeRouting requires Java >= {self._min_java_major}, found Java {major} ({java_info.get('raw', '')})",
                remediation=f"Install Temurin/OpenJDK {self._min_java_major}+ and stage it for FreeRouting.",
            )
        return java_info

    def run_route(
        self,
        dsn_path: pathlib.Path | str,
        output_ses_path: pathlib.Path | str,
        *,
        workspace_root: pathlib.Path | str | None = None,
        kicad_pro_path: pathlib.Path | str | None = None,
        max_passes: int = 20,
        num_threads: int = 1,
        offline_mode: bool = True,
        timeout_sec: float = 300.0,
    ) -> AdapterResult:
        raw_dsn = pathlib.Path(dsn_path)
        root = pathlib.Path(workspace_root).expanduser().resolve() if workspace_root else raw_dsn.expanduser().resolve().parent
        jailed_dsn = jail_path(raw_dsn, root)
        jailed_ses = jail_path(output_ses_path, root)
        if not jailed_dsn.is_file():
            raise AdapterError("INVALID_SCHEMA", f"DSN file does not exist: {jailed_dsn}")
        dsn_info = validate_dsn_text(jailed_dsn.read_text(encoding="utf-8", errors="replace"), label=jailed_dsn.name)

        jailed_pro: pathlib.Path | None = None
        if kicad_pro_path is not None:
            jailed_pro = jail_path(kicad_pro_path, root)
            if not jailed_pro.is_file():
                raise AdapterError("INVALID_SCHEMA", f"kicad_pro file does not exist: {jailed_pro}")

        java_path: str | None = None
        if self._kind == "jar":
            java_info = self._require_compatible_java()
            java_path = str(java_info["path"])

        jailed_ses.parent.mkdir(parents=True, exist_ok=True)
        argv = build_cli_args(
            self._path,
            kind=self._kind,
            dsn_path=jailed_dsn,
            ses_path=jailed_ses,
            java_bin=java_path,
            max_passes=max_passes,
            num_threads=num_threads,
            offline_mode=offline_mode,
            kicad_pro_path=jailed_pro,
        )
        res = run_subprocess(argv, cwd=root, timeout_sec=timeout_sec, engine_id="freerouting")
        if res.returncode != 0 or not jailed_ses.is_file():
            raise AdapterError(
                "ENGINE_CRASHED",
                f"FreeRouting failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        ses_info = validate_ses_text(jailed_ses.read_text(encoding="utf-8", errors="replace"), label=jailed_ses.name)
        return AdapterResult(
            ok=True,
            artifacts={"ses": str(jailed_ses)},
            data={
                "dsn_sha256": sha256_file(jailed_dsn),
                "ses_sha256": sha256_file(jailed_ses),
                "dsn": dsn_info,
                "ses": ses_info,
            },
            warnings=(),
            engine=EngineMeta(
                engine_id="freerouting",
                version=self._kind,
                transport="LocalSubprocess",
                duration_ms=round(res.duration_ms, 2),
                resolved_path=self._path,
                source=self._source,
            ),
        )
