"""Real ngspice adapter (isolated child-process ngspice.dll/.so + standalone ngspice CLI)."""

from __future__ import annotations

import json
import math
import pathlib
import re
import shutil
import sys
from typing import Any

from .common import (
    AdapterError,
    AdapterResult,
    EngineMeta,
    resolve_repo_root,
    run_subprocess,
    sha256_text,
)

RECOVERY_LADDER: tuple[tuple[str, str | None], ...] = (
    ("nominal", None),
    ("gmin_stepping", ".options gmin=1e-8"),
    ("source_stepping", ".options gmin=1e-8 srcsteps=10"),
    ("tolerance_relaxation", ".options reltol=0.005 abstol=1e-10 chgtol=1e-14"),
    ("uic_bypass", "UIC"),
)

_BANNER_VER_RE = re.compile(r"ngspice[- ](\d+(?:\.\d+)*)", re.IGNORECASE)

# Executed strictly in an isolated child Python process so C-level ngspice faults
# can never crash the parent vd-host process.
_ISOLATED_DLL_WORKER = r"""
import ctypes, json, math, os, pathlib, sys

payload = json.loads(sys.stdin.read())
dll_path = pathlib.Path(payload["dll_path"])
netlist = payload["netlist"]
max_points = max(16, int(payload.get("max_points", 2000)))

if hasattr(os, "add_dll_directory"):
    os.add_dll_directory(str(dll_path.parent))

lib = ctypes.CDLL(str(dll_path))

class _NgComplex(ctypes.Structure):
    _fields_ = [("cx_real", ctypes.c_double), ("cx_imag", ctypes.c_double)]

class _VectorInfo(ctypes.Structure):
    _fields_ = [
        ("v_name", ctypes.c_char_p),
        ("v_type", ctypes.c_int),
        ("v_flags", ctypes.c_short),
        ("v_realdata", ctypes.POINTER(ctypes.c_double)),
        ("v_compdata", ctypes.POINTER(_NgComplex)),
        ("v_length", ctypes.c_int),
    ]

cb_char = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
cb_stat = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)
cb_exit = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)

logs = []
def _on_char(msg, _ident, _ud):
    if msg:
        logs.append(msg.decode("utf-8", errors="replace"))
    return 0

def _on_stat(_stat, _imm, _quit, _ident, _ud):
    return 0

def _on_exit(_status, _imm, _quit, _ident, _ud):
    return 0

c1, c2, c3 = cb_char(_on_char), cb_stat(_on_stat), cb_exit(_on_exit)
lib.ngSpice_Init(c1, c2, c3, None, None, None, None)
lib.ngSpice_CurPlot.restype = ctypes.c_char_p
lib.ngSpice_AllVecs.argtypes = [ctypes.c_char_p]
lib.ngSpice_AllVecs.restype = ctypes.POINTER(ctypes.c_char_p)
lib.ngGet_Vec_Info.argtypes = [ctypes.c_char_p]
lib.ngGet_Vec_Info.restype = ctypes.POINTER(_VectorInfo)

lines = [ln.encode("utf-8", errors="replace") for ln in netlist.splitlines()] + [None]
arr = (ctypes.c_char_p * len(lines))(*lines)
circ_rc = int(lib.ngSpice_Circ(arr))
if circ_rc != 0:
    sys.stdout.write(json.dumps({
        "ok": False,
        "error": f"ngSpice_Circ returned {circ_rc}",
        "logs": logs[-120:],
        "vectors": {},
        "plot": "",
        "solver_pid": os.getpid(),
    }))
    raise SystemExit(0)

run_rc = int(lib.ngSpice_Command(b"run"))
plot_b = lib.ngSpice_CurPlot()
plot_name = plot_b.decode("utf-8", errors="replace") if plot_b else ""
if run_rc != 0 or not plot_name or plot_name == "const":
    sys.stdout.write(json.dumps({
        "ok": False,
        "error": f"ngspice run returned {run_rc} (plot={plot_name or 'none'})",
        "logs": logs[-120:],
        "vectors": {},
        "plot": plot_name,
        "solver_pid": os.getpid(),
    }))
    raise SystemExit(0)

vp = lib.ngSpice_AllVecs(plot_b)
vectors = {}
non_finite = []
i = 0
while vp and vp[i]:
    vb = vp[i]
    vname = vb.decode("utf-8", errors="replace")
    vi_ptr = lib.ngGet_Vec_Info(vb)
    if vi_ptr:
        vi = vi_ptr.contents
        n = int(vi.v_length)
        if n > 0:
            if n <= max_points:
                indices = list(range(n))
            else:
                step = (n - 1) / float(max_points - 1)
                indices = [min(n - 1, int(round(k * step))) for k in range(max_points)]
            if vi.v_realdata:
                vals = []
                for k in indices:
                    v = float(vi.v_realdata[k])
                    if not math.isfinite(v):
                        non_finite.append(vname)
                        vals = []
                        break
                    vals.append(v)
                if vals:
                    vectors[vname] = vals
            elif vi.v_compdata:
                re_vals, im_vals, mags, mag_dbs, phases = [], [], [], [], []
                bad = False
                for k in indices:
                    rv = float(vi.v_compdata[k].cx_real)
                    iv = float(vi.v_compdata[k].cx_imag)
                    if not (math.isfinite(rv) and math.isfinite(iv)):
                        non_finite.append(vname)
                        bad = True
                        break
                    mag = math.hypot(rv, iv)
                    re_vals.append(rv)
                    im_vals.append(iv)
                    mags.append(mag)
                    mag_dbs.append(20.0 * math.log10(max(mag, 1e-30)))
                    phases.append(math.degrees(math.atan2(iv, rv)))
                if not bad:
                    vectors[vname] = {
                        "real": re_vals,
                        "imag": im_vals,
                        "mag": mags,
                        "mag_db": mag_dbs,
                        "phase_deg": phases,
                    }
    i += 1

low_logs = "\n".join(logs).lower()
aborted = ("run simulation(s) aborted" in low_logs) or ("timestep too small" in low_logs) or ("singular matrix" in low_logs)
if non_finite:
    sys.stdout.write(json.dumps({
        "ok": False,
        "error": f"Non-finite values in vectors: {sorted(set(non_finite))}",
        "logs": logs[-120:],
        "vectors": {},
        "plot": plot_name,
        "solver_pid": os.getpid(),
    }))
    raise SystemExit(0)

sys.stdout.write(json.dumps({
    "ok": bool(vectors) and not aborted,
    "error": "" if (vectors and not aborted) else "Simulation aborted or convergence failed",
    "logs": logs[-120:],
    "vectors": vectors,
    "plot": plot_name,
    "solver_pid": os.getpid(),
}))
"""


def probe_ngspice(
    repo_root: pathlib.Path | None = None,
    vajra_home: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Locate standalone ngspice CLI or KiCad-bundled shared library (ngspice.dll / libngspice.so)."""
    root = repo_root if repo_root is not None else resolve_repo_root()
    home = vajra_home if vajra_home is not None else (pathlib.Path.home() / ".vajra" / "engines")

    cli_candidates = [
        ("vd-runtime", root / ".vd-runtime" / "ngspice" / "bin" / "ngspice.exe"),
        ("vd-runtime", root / ".vd-runtime" / "ngspice" / "bin" / "ngspice"),
        ("vd-runtime", root / ".vd-runtime" / "bin" / "ngspice"),
        ("vajra-home", home / "ngspice" / "bin" / "ngspice.exe"),
        ("vajra-home", home / "ngspice" / "bin" / "ngspice"),
        ("vajra-home", home / "bin" / "ngspice"),
    ]
    for src, cand in cli_candidates:
        if cand.is_file():
            out = run_subprocess([str(cand.resolve()), "--version"], timeout_sec=10.0, engine_id="ngspice")
            raw = (out.stdout + " " + out.stderr).strip()
            m = _BANNER_VER_RE.search(raw)
            return {
                "found": True,
                "mode": "cli",
                "source": src,
                "resolved_path": str(cand.resolve()),
                "version": m.group(1) if m else raw[:64],
            }

    on_path = shutil.which("ngspice")
    if on_path:
        p = pathlib.Path(on_path).resolve()
        out = run_subprocess([str(p), "--version"], timeout_sec=10.0, engine_id="ngspice")
        raw = (out.stdout + " " + out.stderr).strip()
        m = _BANNER_VER_RE.search(raw)
        return {
            "found": True,
            "mode": "cli",
            "source": "PATH",
            "resolved_path": str(p),
            "version": m.group(1) if m else raw[:64],
        }

    dll_candidates = [
        ("vd-runtime-kicad", root / ".vd-runtime" / "kicad" / "bin" / "ngspice.dll"),
        ("vd-runtime-kicad", root / ".vd-runtime" / "kicad" / "lib" / "libngspice.so"),
        ("vajra-home-kicad", home / "kicad" / "bin" / "ngspice.dll"),
        ("vajra-home-kicad", home / "kicad" / "lib" / "libngspice.so"),
        ("system", pathlib.Path("/usr/lib/x86_64-linux-gnu/libngspice.so")),
        ("system", pathlib.Path("/usr/lib/libngspice.so")),
    ]
    for src, cand in dll_candidates:
        if cand.is_file():
            return {
                "found": True,
                "mode": "shared_lib_isolated",
                "source": src,
                "resolved_path": str(cand.resolve()),
                "version": "pending_banner",
            }

    return {
        "found": False,
        "mode": "missing",
        "source": "missing",
        "resolved_path": "",
        "version": "",
    }


def detect_analysis_type(netlist: str) -> str:
    low = netlist.lower()
    if re.search(r"^\s*\.tran\b", low, re.MULTILINE):
        return "TRAN"
    if re.search(r"^\s*\.ac\b", low, re.MULTILINE):
        return "AC"
    if re.search(r"^\s*\.dc\b", low, re.MULTILINE):
        return "DC"
    if re.search(r"^\s*\.op\b", low, re.MULTILINE):
        return "OP"
    return "UNKNOWN"


def inject_convergence_option(netlist: str, directive: str | None) -> str:
    if not directive:
        return netlist
    if directive == "UIC":
        return re.sub(
            r"^(\.tran\s+[^\r\n]+)",
            lambda m: m.group(1) if "uic" in m.group(1).lower() else f"{m.group(1)} uic",
            netlist,
            flags=re.IGNORECASE | re.MULTILINE,
        )
    lines = netlist.splitlines()
    for idx, line in enumerate(lines):
        if line.strip().lower() == ".end":
            lines.insert(idx, directive)
            return "\n".join(lines)
    return f"{netlist}\n{directive}\n.end"


def _extract_banner_version(logs: list[str]) -> str:
    for ln in logs:
        m = _BANNER_VER_RE.search(ln)
        if m:
            return m.group(1)
    return "unknown"


def _parse_diagnostics(netlist: str, logs: list[str]) -> list[dict[str, Any]]:
    lines = netlist.splitlines()
    diags: list[dict[str, Any]] = []
    for entry in logs:
        low = entry.lower()
        if any(k in low for k in ("error", "unknown", "timestep too small", "singular", "no such", "aborted")):
            m = re.search(r"line\s+(\d+)", low)
            line_no = int(m.group(1)) if m else max(1, len(lines))
            diags.append({
                "line": min(line_no, max(1, len(lines))),
                "severity": "error",
                "message": entry.strip(),
            })
    return diags[:20]


def _run_dll_in_child(
    dll_path: str,
    netlist: str,
    *,
    max_points: int,
    timeout_sec: float,
) -> tuple[dict[str, Any], float]:
    import subprocess
    import time

    from .common import deterministic_env

    payload = json.dumps({"dll_path": dll_path, "netlist": netlist, "max_points": max_points})
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _ISOLATED_DLL_WORKER],
            input=payload.encode("utf-8"),
            env=deterministic_env(),
            shell=False,
            capture_output=True,
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AdapterError(
            "ENGINE_TIMEOUT",
            f"ngspice exceeded timeout of {timeout_sec:.1f}s",
            remediation="Check simulation stop time/step size or raise timeout_sec.",
        ) from exc
    duration_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise AdapterError(
            "ENGINE_CRASHED",
            f"Isolated ngspice worker exited {proc.returncode}: {err[:400]}",
        )
    try:
        data = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise AdapterError("ENGINE_CRASHED", f"Isolated ngspice worker emitted invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise AdapterError("ENGINE_CRASHED", "Isolated ngspice worker emitted non-dict payload")
    return data, duration_ms


def _validate_all_finite(vectors: dict[str, Any]) -> None:
    for name, val in vectors.items():
        if isinstance(val, list):
            if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in val):
                raise AdapterError("INVALID_SCHEMA", f"Non-finite value in ngspice vector '{name}'")
        elif isinstance(val, dict):
            for sub in ("real", "imag", "mag", "mag_db", "phase_deg"):
                arr = val.get(sub, [])
                if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in arr):
                    raise AdapterError("INVALID_SCHEMA", f"Non-finite value in ngspice vector '{name}.{sub}'")


class NgspiceAdapter:
    """Real ngspice adapter with isolated child-process execution & finite-vector guards."""

    def __init__(
        self,
        *,
        library_path: str | None = None,
        repo_root: pathlib.Path | None = None,
        vajra_home: pathlib.Path | None = None,
    ) -> None:
        if library_path is not None:
            p = pathlib.Path(library_path).expanduser().resolve()
            if not p.is_file():
                raise AdapterError("ENGINE_UNAVAILABLE", f"ngspice library not found at {p}")
            self._mode = "shared_lib_isolated"
            self._path = str(p)
            self._source = "explicit"
            self._version = "pending_banner"
        else:
            probe = probe_ngspice(repo_root=repo_root, vajra_home=vajra_home)
            if not probe["found"]:
                raise AdapterError(
                    "ENGINE_UNAVAILABLE",
                    "Neither ngspice CLI nor ngspice.dll/libngspice.so found",
                    remediation="Stage KiCad 10.0.8+ (includes ngspice.dll) or standalone ngspice in .vd-runtime/.",
                )
            self._mode = str(probe["mode"])
            self._path = str(probe["resolved_path"])
            self._source = str(probe["source"])
            self._version = str(probe["version"])

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def resolved_path(self) -> str:
        return self._path

    def _build_evidence(
        self,
        netlist: str,
        *,
        engine_version: str,
        result_status: str,
        ladder_step: int,
        ladder_label: str,
        solver_pid: int,
        warnings: list[str],
    ) -> dict[str, Any]:
        model_lines = [
            ln.strip()
            for ln in netlist.splitlines()
            if ln.strip().lower().startswith((".model", ".subckt", ".include", ".lib"))
        ]
        ic_lines = [
            ln.strip()
            for ln in netlist.splitlines()
            if ln.strip().lower().startswith(".ic") or " uic" in ln.lower()
        ]
        return {
            "schema_version": "1.0.0",
            "engine": f"ngspice-{self._mode}",
            "engine_version": engine_version,
            "solver_pid": solver_pid,
            "model_hash": sha256_text("\n".join(model_lines)),
            "netlist_hash": sha256_text(netlist),
            "analysis_type": detect_analysis_type(netlist),
            "initial_conditions": {
                "explicit_directives": ic_lines,
                "uic_used": ladder_label == "uic_bypass" or any(" uic" in s.lower() for s in ic_lines),
            },
            "convergence_recovery": {
                "ladder_step": ladder_step,
                "ladder_label": ladder_label,
                "recovered": result_status == "PASS" and ladder_step > 0,
            },
            "warnings": warnings,
            "result_status": result_status,
        }

    def run_netlist(
        self,
        netlist: str,
        *,
        max_points: int = 2000,
        timeout_sec: float = 25.0,
        use_recovery_ladder: bool = True,
    ) -> AdapterResult:
        if not isinstance(netlist, str) or not netlist.strip():
            raise AdapterError("INVALID_SCHEMA", "SPICE netlist must be a non-empty string")
        if detect_analysis_type(netlist) == "UNKNOWN":
            raise AdapterError(
                "INVALID_SCHEMA",
                "SPICE netlist contains no analysis directive (.op, .dc, .ac, or .tran)",
            )
        if not any(ln.strip().lower() == ".end" for ln in netlist.splitlines()):
            raise AdapterError("INVALID_SCHEMA", "SPICE netlist missing terminating '.end' directive")

        if self._mode == "cli":
            return self._run_cli_batch(netlist, timeout_sec=timeout_sec)

        steps = RECOVERY_LADDER if use_recovery_ladder else RECOVERY_LADDER[:1]
        total_ms = 0.0
        last_payload: dict[str, Any] = {}
        last_step = 0
        last_label = "nominal"
        for idx, (label, directive) in enumerate(steps):
            candidate = inject_convergence_option(netlist, directive)
            payload, dt_ms = _run_dll_in_child(
                self._path, candidate, max_points=max_points, timeout_sec=timeout_sec
            )
            total_ms += dt_ms
            last_payload = payload
            last_step = idx
            last_label = label
            logs = [str(x) for x in payload.get("logs", [])]
            detected_ver = _extract_banner_version(logs)
            if detected_ver != "unknown":
                self._version = detected_ver
            if payload.get("ok"):
                vectors = payload.get("vectors", {})
                _validate_all_finite(vectors)
                warnings = [f"Recovered via {label} (step {idx})"] if idx > 0 else []
                ev = self._build_evidence(
                    netlist,
                    engine_version=self._version,
                    result_status="PASS",
                    ladder_step=idx,
                    ladder_label=label,
                    solver_pid=int(payload.get("solver_pid", 0)),
                    warnings=warnings,
                )
                return AdapterResult(
                    ok=True,
                    artifacts={},
                    data={
                        "plot": str(payload.get("plot", "")),
                        "vectors": vectors,
                        "logs": logs[-80:],
                        "diagnostics": [],
                        "evidence": ev,
                        "solver_pid": int(payload.get("solver_pid", 0)),
                    },
                    warnings=tuple(warnings),
                    engine=EngineMeta(
                        engine_id="ngspice",
                        version=self._version,
                        transport="LocalSubprocess",
                        duration_ms=round(total_ms, 2),
                        resolved_path=self._path,
                        source=self._source,
                    ),
                )
            # Syntax errors cannot be fixed by convergence recovery options.
            err_text = (str(payload.get("error", "")) + "\n" + "\n".join(logs)).lower()
            if any(k in err_text for k in ("unknown subckt", "no such function", "syntax error", "unable to find definition")):
                break

        logs = [str(x) for x in last_payload.get("logs", [])]
        diags = _parse_diagnostics(netlist, logs)
        ev = self._build_evidence(
            netlist,
            engine_version=self._version,
            result_status="FAIL",
            ladder_step=last_step,
            ladder_label=last_label,
            solver_pid=int(last_payload.get("solver_pid", 0)),
            warnings=[str(last_payload.get("error", "Simulation failed"))],
        )
        return AdapterResult(
            ok=False,
            artifacts={},
            data={
                "plot": str(last_payload.get("plot", "")),
                "vectors": {},
                "logs": logs[-80:],
                "diagnostics": diags,
                "error": str(last_payload.get("error", "Simulation failed")),
                "evidence": ev,
                "solver_pid": int(last_payload.get("solver_pid", 0)),
            },
            warnings=(str(last_payload.get("error", "Simulation failed")),),
            engine=EngineMeta(
                engine_id="ngspice",
                version=self._version,
                transport="LocalSubprocess",
                duration_ms=round(total_ms, 2),
                resolved_path=self._path,
                source=self._source,
            ),
        )

    def _run_cli_batch(self, netlist: str, *, timeout_sec: float) -> AdapterResult:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="vd_ngspice_") as tmp:
            cir = pathlib.Path(tmp) / "deck.cir"
            cir.write_text(netlist, encoding="utf-8")
            out = run_subprocess(
                [self._path, "-b", str(cir)],
                cwd=pathlib.Path(tmp),
                timeout_sec=timeout_sec,
                engine_id="ngspice",
            )
            logs = (out.stdout + "\n" + out.stderr).splitlines()
            detected_ver = _extract_banner_version(logs)
            if detected_ver != "unknown":
                self._version = detected_ver
            ok = out.returncode == 0 and "aborted" not in (out.stdout + out.stderr).lower()
            return AdapterResult(
                ok=ok,
                artifacts={},
                data={
                    "plot": "batch",
                    "vectors": {},
                    "logs": logs[-80:],
                    "diagnostics": [] if ok else _parse_diagnostics(netlist, logs),
                    "stdout": out.stdout,
                    "evidence": self._build_evidence(
                        netlist,
                        engine_version=self._version,
                        result_status="PASS" if ok else "FAIL",
                        ladder_step=0,
                        ladder_label="nominal",
                        solver_pid=0,
                        warnings=[],
                    ),
                },
                warnings=(),
                engine=EngineMeta(
                    engine_id="ngspice",
                    version=self._version,
                    transport="LocalSubprocess",
                    duration_ms=round(out.duration_ms, 2),
                    resolved_path=self._path,
                    source=self._source,
                ),
            )
