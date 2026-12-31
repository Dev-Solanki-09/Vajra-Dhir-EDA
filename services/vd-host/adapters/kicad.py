"""Real KiCad CLI adapter (ERC, netlist, PDF, DRC, Gerbers, Excellon drill, position CSV)."""

from __future__ import annotations

import json
import pathlib
import re
import shutil
from typing import Any

from .common import (
    AdapterError,
    AdapterResult,
    EngineMeta,
    resolve_repo_root,
    run_subprocess,
    sha256_file,
    validate_pdf_bytes,
)

_ALLOWED_NETLIST_FORMATS = frozenset(
    {"kicadsexpr", "kicadxml", "cadstar", "orcadpcb2", "spice", "spicemodel", "pads", "allegro"}
)
_ALLOWED_DRILL_FORMATS = frozenset({"excellon", "gerber"})
_ALLOWED_POS_FORMATS = frozenset({"ascii", "csv", "gerber"})
_ALLOWED_POS_SIDES = frozenset({"front", "back", "both"})
_ALLOWED_UNITS = frozenset({"mm", "in"})
_SEMVER_RE = re.compile(r"\b(\d+\.\d+\.\d+)\b")


def probe_kicad(
    repo_root: pathlib.Path | None = None,
    vajra_home: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Locate real kicad-cli following .vd-runtime -> ~/.vajra/engines -> PATH."""
    root = repo_root if repo_root is not None else resolve_repo_root()
    home = vajra_home if vajra_home is not None else (pathlib.Path.home() / ".vajra" / "engines")
    candidates: list[tuple[str, pathlib.Path]] = [
        ("vd-runtime", root / ".vd-runtime" / "kicad" / "bin" / "kicad-cli.exe"),
        ("vd-runtime", root / ".vd-runtime" / "kicad" / "bin" / "kicad-cli"),
        ("vd-runtime", root / ".vd-runtime" / "bin" / "kicad-cli"),
        ("vajra-home", home / "kicad" / "bin" / "kicad-cli.exe"),
        ("vajra-home", home / "kicad" / "bin" / "kicad-cli"),
        ("vajra-home", home / "bin" / "kicad-cli"),
    ]
    resolved_source = "missing"
    resolved_path = ""
    for src, cand in candidates:
        if cand.is_file():
            resolved_source = src
            resolved_path = str(cand.resolve())
            break
    if not resolved_path:
        on_path = shutil.which("kicad-cli")
        if on_path:
            resolved_source = "PATH"
            resolved_path = str(pathlib.Path(on_path).resolve())

    if not resolved_path:
        return {
            "found": False,
            "source": "missing",
            "resolved_path": "",
            "version": "",
        }

    out = run_subprocess([resolved_path, "--version"], timeout_sec=15.0, engine_id="kicad")
    raw = (out.stdout + " " + out.stderr).strip()
    m = _SEMVER_RE.search(raw)
    version = m.group(1) if m else raw[:64]
    return {
        "found": out.returncode == 0,
        "source": resolved_source,
        "resolved_path": resolved_path,
        "version": version,
        "raw_version": raw[:120],
    }


def _validate_gerber_file(path: pathlib.Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if not raw:
        raise AdapterError("INVALID_SCHEMA", f"Exported Gerber file is empty: {path.name}")
    text = raw.decode("utf-8", errors="replace")
    if "%FS" not in text:
        raise AdapterError("INVALID_SCHEMA", f"Exported Gerber missing '%FS' format spec: {path.name}")
    if "M02*" not in text:
        raise AdapterError("INVALID_SCHEMA", f"Exported Gerber missing 'M02*' EOF: {path.name}")
    return {
        "file": path.name,
        "bytes": len(raw),
        "sha256": sha256_file(path),
        "has_x2_attrs": "%TF." in text,
    }


def _validate_excellon_file(path: pathlib.Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if not raw:
        raise AdapterError("INVALID_SCHEMA", f"Exported drill file is empty: {path.name}")
    text = raw.decode("utf-8", errors="replace")
    if "M48" not in text:
        raise AdapterError("INVALID_SCHEMA", f"Exported Excellon drill missing 'M48' header: {path.name}")
    if "M30" not in text:
        raise AdapterError("INVALID_SCHEMA", f"Exported Excellon drill missing 'M30' EOF: {path.name}")
    tool_defs = re.findall(r"^T\d+C[0-9.]+", text, flags=re.MULTILINE)
    return {
        "file": path.name,
        "bytes": len(raw),
        "sha256": sha256_file(path),
        "tool_count": len(tool_defs),
    }


class KicadAdapter:
    """Real subprocess adapter wrapping KiCad 10+ kicad-cli (zero fake results)."""

    def __init__(
        self,
        *,
        executable: str | None = None,
        repo_root: pathlib.Path | None = None,
        vajra_home: pathlib.Path | None = None,
    ) -> None:
        if executable is not None:
            p = pathlib.Path(executable).expanduser().resolve()
            if not p.is_file():
                raise AdapterError("ENGINE_UNAVAILABLE", f"kicad-cli not found at {p}")
            out = run_subprocess([str(p), "--version"], timeout_sec=15.0, engine_id="kicad")
            raw = (out.stdout + " " + out.stderr).strip()
            m = _SEMVER_RE.search(raw)
            self._path = str(p)
            self._source = "explicit"
            self._version = m.group(1) if m else raw[:64]
        else:
            probe = probe_kicad(repo_root=repo_root, vajra_home=vajra_home)
            if not probe["found"]:
                raise AdapterError(
                    "ENGINE_UNAVAILABLE",
                    "kicad-cli binary not found in .vd-runtime/, ~/.vajra/engines/, or PATH",
                    remediation="Stage KiCad 10.0.8+ in .vd-runtime/kicad/bin/kicad-cli(.exe).",
                )
            self._path = str(probe["resolved_path"])
            self._source = str(probe["source"])
            self._version = str(probe["version"])

    @property
    def executable(self) -> str:
        return self._path

    @property
    def version(self) -> str:
        return self._version

    def _meta(self, duration_ms: float) -> EngineMeta:
        return EngineMeta(
            engine_id="kicad",
            version=self._version,
            transport="LocalSubprocess",
            duration_ms=round(duration_ms, 2),
            resolved_path=self._path,
            source=self._source,
        )

    def _require_input(self, path: pathlib.Path | str, expected_suffix: str) -> pathlib.Path:
        p = pathlib.Path(path).expanduser().resolve()
        if not p.is_file():
            raise AdapterError("INVALID_SCHEMA", f"Input file does not exist: {p}")
        if p.suffix.lower() != expected_suffix:
            raise AdapterError(
                "INVALID_SCHEMA",
                f"Expected '{expected_suffix}' file, got '{p.name}'",
            )
        return p

    def run_erc(
        self,
        sch_path: pathlib.Path | str,
        output_json: pathlib.Path | str,
        *,
        severity_all: bool = True,
        units: str = "mm",
        timeout_sec: float = 60.0,
    ) -> AdapterResult:
        if units not in _ALLOWED_UNITS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported units '{units}'")
        src = self._require_input(sch_path, ".kicad_sch")
        out_path = pathlib.Path(output_json).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        argv = [self._path, "sch", "erc", "--format", "json", "--units", units, "-o", str(out_path)]
        if severity_all:
            argv.append("--severity-all")
        argv.append(str(src))

        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0 or not out_path.is_file():
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli sch erc failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        try:
            report = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterError("INVALID_SCHEMA", f"kicad-cli ERC JSON invalid: {exc}") from exc
        if not isinstance(report, dict) or "sheets" not in report:
            raise AdapterError("INVALID_SCHEMA", "kicad-cli ERC JSON missing 'sheets' array")

        all_violations: list[dict[str, Any]] = []
        error_count = 0
        warning_count = 0
        for sheet in report.get("sheets", []):
            for v in sheet.get("violations", []):
                all_violations.append(v)
                sev = str(v.get("severity", "")).lower()
                if sev == "error":
                    error_count += 1
                elif sev == "warning":
                    warning_count += 1

        return AdapterResult(
            ok=(error_count == 0),
            artifacts={"erc_json": str(out_path)},
            data={
                "source_file": str(src),
                "source_sha256": sha256_file(src),
                "report_sha256": sha256_file(out_path),
                "sheet_count": len(report.get("sheets", [])),
                "error_count": error_count,
                "warning_count": warning_count,
                "violation_count": len(all_violations),
                "violations": all_violations,
                "kicad_version": report.get("kicad_version", self._version),
            },
            warnings=(),
            engine=self._meta(res.duration_ms),
        )

    def export_netlist(
        self,
        sch_path: pathlib.Path | str,
        output_path: pathlib.Path | str,
        *,
        fmt: str = "kicadsexpr",
        timeout_sec: float = 60.0,
    ) -> AdapterResult:
        if fmt not in _ALLOWED_NETLIST_FORMATS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported netlist format '{fmt}'")
        src = self._require_input(sch_path, ".kicad_sch")
        out_p = pathlib.Path(output_path).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        argv = [self._path, "sch", "export", "netlist", "--format", fmt, "-o", str(out_p), str(src)]
        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0 or not out_p.is_file() or out_p.stat().st_size == 0:
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli sch export netlist failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        text = out_p.read_text(encoding="utf-8", errors="replace")
        if fmt == "kicadsexpr" and "(export" not in text:
            raise AdapterError("INVALID_SCHEMA", "Exported kicadsexpr netlist missing '(export' header")
        if fmt == "kicadxml" and "<export" not in text:
            raise AdapterError("INVALID_SCHEMA", "Exported kicadxml netlist missing '<export' root")
        return AdapterResult(
            ok=True,
            artifacts={"netlist": str(out_p)},
            data={
                "format": fmt,
                "bytes": out_p.stat().st_size,
                "sha256": sha256_file(out_p),
                "source_sha256": sha256_file(src),
            },
            warnings=(),
            engine=self._meta(res.duration_ms),
        )

    def export_sch_pdf(
        self,
        sch_path: pathlib.Path | str,
        output_pdf: pathlib.Path | str,
        *,
        black_and_white: bool = False,
        timeout_sec: float = 60.0,
    ) -> AdapterResult:
        src = self._require_input(sch_path, ".kicad_sch")
        out_p = pathlib.Path(output_pdf).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        argv = [self._path, "sch", "export", "pdf", "-o", str(out_p)]
        if black_and_white:
            argv.append("--black-and-white")
        argv.append(str(src))
        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0 or not out_p.is_file():
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli sch export pdf failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        pdf_info = validate_pdf_bytes(out_p.read_bytes(), parse_with_pdfium=True)
        return AdapterResult(
            ok=True,
            artifacts={"pdf": str(out_p)},
            data={**pdf_info, "source_sha256": sha256_file(src)},
            warnings=(),
            engine=self._meta(res.duration_ms),
        )

    def run_drc(
        self,
        pcb_path: pathlib.Path | str,
        output_json: pathlib.Path | str,
        *,
        refill_zones: bool = True,
        all_track_errors: bool = True,
        schematic_parity: bool = False,
        severity_all: bool = True,
        units: str = "mm",
        timeout_sec: float = 90.0,
    ) -> AdapterResult:
        if units not in _ALLOWED_UNITS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported units '{units}'")
        src = self._require_input(pcb_path, ".kicad_pcb")
        out_p = pathlib.Path(output_json).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        argv = [self._path, "pcb", "drc", "--format", "json", "--units", units, "-o", str(out_p)]
        if severity_all:
            argv.append("--severity-all")
        if refill_zones:
            argv.append("--refill-zones")
        if all_track_errors:
            argv.append("--all-track-errors")
        if schematic_parity:
            argv.append("--schematic-parity")
        argv.append(str(src))

        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0 or not out_p.is_file():
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli pcb drc failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        try:
            report = json.loads(out_p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterError("INVALID_SCHEMA", f"kicad-cli DRC JSON invalid: {exc}") from exc
        if not isinstance(report, dict) or "violations" not in report or "unconnected_items" not in report:
            raise AdapterError("INVALID_SCHEMA", "kicad-cli DRC JSON missing required keys")

        violations = report.get("violations", [])
        unconnected = report.get("unconnected_items", [])
        parity = report.get("schematic_parity", [])
        error_count = sum(1 for v in violations if str(v.get("severity", "")).lower() == "error")
        warning_count = sum(1 for v in violations if str(v.get("severity", "")).lower() == "warning")
        return AdapterResult(
            ok=(error_count == 0 and len(unconnected) == 0 and len(parity) == 0),
            artifacts={"drc_json": str(out_p)},
            data={
                "source_file": str(src),
                "source_sha256": sha256_file(src),
                "report_sha256": sha256_file(out_p),
                "error_count": error_count,
                "warning_count": warning_count,
                "unconnected_count": len(unconnected),
                "schematic_parity_count": len(parity),
                "violation_count": len(violations),
                "violations": violations,
                "unconnected_items": unconnected,
                "schematic_parity": parity,
                "kicad_version": report.get("kicad_version", self._version),
            },
            warnings=(),
            engine=self._meta(res.duration_ms),
        )

    def export_gerbers(
        self,
        pcb_path: pathlib.Path | str,
        output_dir: pathlib.Path | str,
        *,
        layers: list[str] | None = None,
        use_x2: bool = True,
        subtract_soldermask: bool = True,
        timeout_sec: float = 90.0,
    ) -> AdapterResult:
        src = self._require_input(pcb_path, ".kicad_pcb")
        out_dir = pathlib.Path(output_dir).expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        argv = [self._path, "pcb", "export", "gerbers", "-o", str(out_dir)]
        if layers:
            argv.extend(["--layers", ",".join(layers)])
        if not use_x2:
            argv.append("--no-x2")
        if subtract_soldermask:
            argv.append("--subtract-soldermask")
        argv.append(str(src))

        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0:
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli pcb export gerbers failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        gerber_files = sorted(
            p for p in out_dir.iterdir()
            if p.is_file() and re.match(r"^\.(gbr|gtl|gbl|gto|gbo|gts|gbs|gtp|gbp|gm\d+|g\d+)$", p.suffix.lower())
        )
        if not gerber_files:
            raise AdapterError("INVALID_SCHEMA", f"No Gerber files generated in {out_dir}")
        manifest = [_validate_gerber_file(p) for p in gerber_files]
        artifacts = {p.name: str(p) for p in gerber_files}
        return AdapterResult(
            ok=True,
            artifacts=artifacts,
            data={
                "source_sha256": sha256_file(src),
                "file_count": len(manifest),
                "files": manifest,
            },
            warnings=(),
            engine=self._meta(res.duration_ms),
        )

    def export_drill(
        self,
        pcb_path: pathlib.Path | str,
        output_dir: pathlib.Path | str,
        *,
        fmt: str = "excellon",
        units: str = "mm",
        timeout_sec: float = 60.0,
    ) -> AdapterResult:
        if fmt not in _ALLOWED_DRILL_FORMATS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported drill format '{fmt}'")
        if units not in _ALLOWED_UNITS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported drill units '{units}'")
        src = self._require_input(pcb_path, ".kicad_pcb")
        out_dir = pathlib.Path(output_dir).expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        argv = [
            self._path,
            "pcb",
            "export",
            "drill",
            "--format",
            fmt,
            "--excellon-units",
            units,
            "-o",
            str(out_dir),
            str(src),
        ]
        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0:
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli pcb export drill failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        drills = sorted(p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() in (".drl", ".gbr"))
        if not drills:
            raise AdapterError("INVALID_SCHEMA", f"No drill files generated in {out_dir}")
        manifest = [_validate_excellon_file(p) if p.suffix.lower() == ".drl" else _validate_gerber_file(p) for p in drills]
        return AdapterResult(
            ok=True,
            artifacts={p.name: str(p) for p in drills},
            data={
                "source_sha256": sha256_file(src),
                "format": fmt,
                "units": units,
                "file_count": len(manifest),
                "files": manifest,
            },
            warnings=(),
            engine=self._meta(res.duration_ms),
        )

    def export_pos(
        self,
        pcb_path: pathlib.Path | str,
        output_file: pathlib.Path | str,
        *,
        side: str = "both",
        fmt: str = "csv",
        units: str = "mm",
        timeout_sec: float = 60.0,
    ) -> AdapterResult:
        if side not in _ALLOWED_POS_SIDES:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported pos side '{side}'")
        if fmt not in _ALLOWED_POS_FORMATS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported pos format '{fmt}'")
        if units not in _ALLOWED_UNITS:
            raise AdapterError("INVALID_SCHEMA", f"Unsupported pos units '{units}'")
        if fmt == "gerber" and side == "both":
            raise AdapterError("INVALID_SCHEMA", "Gerber pos export only supports side='front' or 'back'")
        src = self._require_input(pcb_path, ".kicad_pcb")
        out_p = pathlib.Path(output_file).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        argv = [
            self._path,
            "pcb",
            "export",
            "pos",
            "--side",
            side,
            "--format",
            fmt,
            "--units",
            units,
            "-o",
            str(out_p),
            str(src),
        ]
        res = run_subprocess(argv, cwd=src.parent, timeout_sec=timeout_sec, engine_id="kicad")
        if res.returncode != 0 or not out_p.is_file() or out_p.stat().st_size == 0:
            raise AdapterError(
                "ENGINE_CRASHED",
                f"kicad-cli pcb export pos failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )
        lines = [ln for ln in out_p.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        if fmt == "csv" and (not lines or "Ref" not in lines[0]):
            raise AdapterError("INVALID_SCHEMA", "Exported CSV position file missing header row with 'Ref'")
        row_count = max(0, len(lines) - 1) if fmt == "csv" else len(lines)
        return AdapterResult(
            ok=True,
            artifacts={"pos": str(out_p)},
            data={
                "source_sha256": sha256_file(src),
                "pos_sha256": sha256_file(out_p),
                "format": fmt,
                "side": side,
                "units": units,
                "row_count": row_count,
            },
            warnings=(),
            engine=self._meta(res.duration_ms),
        )
