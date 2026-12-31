"""Real Typst document compiler adapter (zero fake PDF fallback)."""

from __future__ import annotations

import pathlib
import re
import shutil
from typing import Any

from .common import (
    AdapterError,
    AdapterResult,
    EngineMeta,
    jail_path,
    resolve_repo_root,
    run_subprocess,
    sha256_file,
    validate_pdf_bytes,
)

_ALLOWED_FORMATS = frozenset({"pdf", "png", "svg"})
_INPUT_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
_TYPST_VER_RE = re.compile(r"typst\s+(\d+\.\d+\.\d+)", re.IGNORECASE)
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def probe_typst(
    repo_root: pathlib.Path | None = None,
    vajra_home: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Locate real Typst CLI binary following .vd-runtime -> ~/.vajra/engines -> PATH."""
    root = repo_root if repo_root is not None else resolve_repo_root()
    home = vajra_home if vajra_home is not None else (pathlib.Path.home() / ".vajra" / "engines")
    candidates: list[tuple[str, pathlib.Path]] = [
        ("vd-runtime", root / ".vd-runtime" / "typst" / "typst.exe"),
        ("vd-runtime", root / ".vd-runtime" / "typst" / "typst"),
        ("vd-runtime", root / ".vd-runtime" / "bin" / "typst"),
        ("vajra-home", home / "typst" / "typst.exe"),
        ("vajra-home", home / "typst" / "typst"),
        ("vajra-home", home / "bin" / "typst"),
    ]
    resolved_source = "missing"
    resolved_path = ""
    for src, cand in candidates:
        if cand.is_file():
            resolved_source = src
            resolved_path = str(cand.resolve())
            break
    if not resolved_path:
        on_path = shutil.which("typst")
        if on_path:
            resolved_source = "PATH"
            resolved_path = str(pathlib.Path(on_path).resolve())

    if not resolved_path:
        return {"found": False, "source": "missing", "resolved_path": "", "version": ""}

    out = run_subprocess([resolved_path, "--version"], timeout_sec=10.0, engine_id="typst")
    raw = (out.stdout + " " + out.stderr).strip()
    m = _TYPST_VER_RE.search(raw)
    return {
        "found": out.returncode == 0,
        "source": resolved_source,
        "resolved_path": resolved_path,
        "version": m.group(1) if m else raw[:64],
    }


def build_compile_args(
    executable: str,
    *,
    input_typ: pathlib.Path,
    output_path: pathlib.Path,
    root_dir: pathlib.Path,
    fmt: str = "pdf",
    font_paths: list[pathlib.Path] | None = None,
    inputs: dict[str, str] | None = None,
) -> list[str]:
    if fmt not in _ALLOWED_FORMATS:
        raise AdapterError("INVALID_SCHEMA", f"Unsupported Typst output format '{fmt}'")
    argv = [executable, "compile", "--root", str(root_dir), "--format", fmt]
    for fp in font_paths or []:
        argv.extend(["--font-path", str(fp)])
    for k, v in sorted((inputs or {}).items()):
        if not _INPUT_KEY_RE.match(k):
            raise AdapterError("INVALID_SCHEMA", f"Invalid Typst input key '{k}'")
        if "\x00" in v or "\n" in v or "\r" in v:
            raise AdapterError("INVALID_SCHEMA", f"Invalid control character in Typst input '{k}'")
        argv.extend(["--input", f"{k}={v}"])
    argv.extend([str(input_typ), str(output_path)])
    return argv


class TypstAdapter:
    """Real Typst CLI compiler adapter (strictly fails closed when binary is absent)."""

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
                raise AdapterError("ENGINE_UNAVAILABLE", f"typst binary not found at {p}")
            out = run_subprocess([str(p), "--version"], timeout_sec=10.0, engine_id="typst")
            raw = (out.stdout + " " + out.stderr).strip()
            m = _TYPST_VER_RE.search(raw)
            self._path = str(p)
            self._source = "explicit"
            self._version = m.group(1) if m else raw[:64]
        else:
            probe = probe_typst(repo_root=repo_root, vajra_home=vajra_home)
            if not probe["found"]:
                raise AdapterError(
                    "ENGINE_UNAVAILABLE",
                    "typst binary not found in .vd-runtime/, ~/.vajra/engines/, or PATH",
                    remediation="Stage Typst 0.15.1+ in .vd-runtime/typst/typst(.exe) — fake PDF fallback is forbidden.",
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

    def compile_document(
        self,
        input_typ: pathlib.Path | str,
        output_path: pathlib.Path | str,
        *,
        root_dir: pathlib.Path | str | None = None,
        fmt: str = "pdf",
        font_paths: list[pathlib.Path | str] | None = None,
        inputs: dict[str, str] | None = None,
        timeout_sec: float = 60.0,
    ) -> AdapterResult:
        raw_in = pathlib.Path(input_typ)
        root = pathlib.Path(root_dir).expanduser().resolve() if root_dir else raw_in.expanduser().resolve().parent
        jailed_in = jail_path(raw_in, root)
        jailed_out = jail_path(output_path, root)
        if not jailed_in.is_file():
            raise AdapterError("INVALID_SCHEMA", f"Typst input file not found: {jailed_in}")
        if jailed_in.suffix.lower() != ".typ":
            raise AdapterError("INVALID_SCHEMA", f"Expected '.typ' input file, got '{jailed_in.name}'")

        jailed_fonts = [jail_path(fp, root) for fp in (font_paths or [])]
        argv = build_compile_args(
            self._path,
            input_typ=jailed_in,
            output_path=jailed_out,
            root_dir=root,
            fmt=fmt,
            font_paths=jailed_fonts,
            inputs=inputs,
        )
        jailed_out.parent.mkdir(parents=True, exist_ok=True)
        res = run_subprocess(argv, cwd=root, timeout_sec=timeout_sec, engine_id="typst")
        if res.returncode != 0 or not jailed_out.is_file():
            raise AdapterError(
                "ENGINE_CRASHED",
                f"typst compile failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}",
            )

        raw = jailed_out.read_bytes()
        meta: dict[str, Any]
        if fmt == "pdf":
            meta = validate_pdf_bytes(raw, parse_with_pdfium=True)
        elif fmt == "png":
            if not raw.startswith(_PNG_MAGIC):
                raise AdapterError("INVALID_SCHEMA", "Typst PNG output missing PNG magic header")
            meta = {"byte_size": len(raw), "sha256": sha256_file(jailed_out)}
        else:
            text = raw.decode("utf-8", errors="replace")
            if "<svg" not in text:
                raise AdapterError("INVALID_SCHEMA", "Typst SVG output missing '<svg' root")
            meta = {"byte_size": len(raw), "sha256": sha256_file(jailed_out)}

        return AdapterResult(
            ok=True,
            artifacts={fmt: str(jailed_out)},
            data={**meta, "source_sha256": sha256_file(jailed_in), "format": fmt},
            warnings=(),
            engine=EngineMeta(
                engine_id="typst",
                version=self._version,
                transport="LocalSubprocess",
                duration_ms=round(res.duration_ms, 2),
                resolved_path=self._path,
                source=self._source,
            ),
        )
