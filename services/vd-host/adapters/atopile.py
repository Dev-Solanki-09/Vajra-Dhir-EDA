"""Honest fail-closed atopile (0.15.9+) adapter & unidirectional pinmap.json reconciler (S7.01).

Key invariants:
- `ATO_TELEMETRY=0` is ALWAYS injected into every atopile subprocess call.
- Zero fake builds: when `ato` binary is absent or below `0.15.9`, raises `ENGINE_UNAVAILABLE`
  or `TOOL_VERSION_MISMATCH` cleanly (never fabricates KiCad outputs).
- Reverse GUI pin swaps ONLY mutate `pinmap.json` via atomic `.tmp` + `os.replace` while
  keeping `.ato` source files byte-for-byte SHA-256 unchanged!
- Human-locked pins fail closed with `KERNEL_LOCK_VIOLATION`; cross-bank and power-pin
  swaps fail closed with `PIN_SWAP_FORBIDDEN`.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
from typing import Any

from adapters.common import AdapterError, AdapterResult, EngineMeta, run_subprocess, sha256_file

MIN_ATOPILE_VERSION = (0, 15, 9)
REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
_SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_MODULE_RE = re.compile(r"^\s*module\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.MULTILINE)
_IMPORT_RE = re.compile(r"^\s*from\s+[\"'][^\"']+[\"']\s+import\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
_INSTANCE_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*new\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
_CONNECT_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*~\s*([A-Za-z_][A-Za-z0-9_.]*)", re.MULTILINE)


def _parse_semver(text: str) -> tuple[int, int, int] | None:
    m = _SEMVER_RE.search(text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _discover_kicad_lib_env() -> dict[str, str]:
    """Locate KiCad 10/11 symbol/footprint roots without mutating global host env."""
    env: dict[str, str] = {"ATO_TELEMETRY": "0"}
    staged = REPO_ROOT / ".vd-runtime" / "kicad"
    candidates = [
        staged / "share" / "kicad" / "symbols",
        staged / "kicad" / "share" / "kicad" / "symbols",
    ]
    for sym_dir in candidates:
        if sym_dir.is_dir():
            env["KICAD10_SYMBOL_DIR"] = str(sym_dir)
            fp_dir = sym_dir.parent / "footprints"
            if fp_dir.is_dir():
                env["KICAD10_FOOTPRINT_DIR"] = str(fp_dir)
            break
    return env


def probe_atopile(
    *,
    explicit_path: pathlib.Path | str | None = None,
    allow_path_fallback: bool = False,
) -> dict[str, Any]:
    """Probe staged atopile (`ato`) binary; never silently accepts missing or stale versions."""
    candidates: list[pathlib.Path] = []
    if explicit_path is not None:
        candidates.append(pathlib.Path(explicit_path))
    else:
        for rel in (
            ".vd-runtime/atopile/ato.exe",
            ".vd-runtime/atopile/ato",
            ".vd-runtime/py314/Scripts/ato.exe",
            ".vd-runtime/py314/bin/ato",
        ):
            p = REPO_ROOT / rel
            if p.is_file():
                candidates.append(p)
        if allow_path_fallback:
            found = shutil.which("ato")
            if found:
                candidates.append(pathlib.Path(found))

    if not candidates:
        return {
            "available": False,
            "error_code": "ENGINE_UNAVAILABLE",
            "path": None,
            "version": None,
            "telemetry_disabled": True,
            "reason": "atopile (>=0.15.9) is not staged in .vd-runtime/",
        }

    exe = candidates[0]
    if not exe.is_file():
        return {
            "available": False,
            "error_code": "ENGINE_UNAVAILABLE",
            "path": str(exe),
            "version": None,
            "telemetry_disabled": True,
            "reason": f"Configured atopile binary missing: {exe}",
        }

    env = dict(os.environ)
    env.update(_discover_kicad_lib_env())
    try:
        proc = run_subprocess([str(exe), "--version"], cwd=exe.parent, env=env, timeout_sec=35.0, engine_id="atopile")
    except AdapterError as exc:
        return {
            "available": False,
            "error_code": exc.error_code,
            "path": str(exe),
            "version": None,
            "telemetry_disabled": True,
            "reason": str(exc),
        }
    ver_str = (proc.stdout or proc.stderr).strip()
    ver = _parse_semver(ver_str)
    if proc.returncode != 0 or ver is None:
        return {
            "available": False,
            "error_code": "ENGINE_CRASHED",
            "path": str(exe),
            "version": ver_str or None,
            "telemetry_disabled": True,
            "reason": f"Failed to read atopile version (rc={proc.returncode})",
        }
    if ver < MIN_ATOPILE_VERSION:
        return {
            "available": False,
            "error_code": "TOOL_VERSION_MISMATCH",
            "path": str(exe),
            "version": f"{ver[0]}.{ver[1]}.{ver[2]}",
            "telemetry_disabled": True,
            "reason": f"atopile {ver[0]}.{ver[1]}.{ver[2]} < required 0.15.9",
        }
    return {
        "available": True,
        "error_code": None,
        "path": str(exe),
        "version": f"{ver[0]}.{ver[1]}.{ver[2]}",
        "telemetry_disabled": True,
        "kicad_env": _discover_kicad_lib_env(),
    }


class AtopileAdapter:
    """Strict, telemetry-disabled atopile >= 0.15.9 build adapter."""

    def __init__(
        self,
        *,
        explicit_path: pathlib.Path | str | None = None,
        allow_path_fallback: bool = False,
    ) -> None:
        info = probe_atopile(explicit_path=explicit_path, allow_path_fallback=allow_path_fallback)
        if not info["available"]:
            raise AdapterError(str(info["error_code"]), str(info["reason"]))
        self._path = str(info["path"])
        self._version = str(info["version"])
        self._kicad_env: dict[str, str] = dict(info["kicad_env"])

    def build_env(self, base_env: dict[str, str] | None = None) -> dict[str, str]:
        env = dict(base_env if base_env is not None else os.environ)
        env.update(self._kicad_env)
        env["ATO_TELEMETRY"] = "0"  # Non-negotiable override
        return env

    def build(self, project_dir: pathlib.Path | str, *, target: str = "default", timeout_sec: float = 120.0) -> AdapterResult:
        proj = pathlib.Path(project_dir).expanduser().resolve()
        if not (proj / "ato.yaml").is_file():
            raise AdapterError("INVALID_SCHEMA", f"Missing ato.yaml in {proj}")
        if not re.match(r"^[A-Za-z0-9_.-]+$", target):
            raise AdapterError("INVALID_SCHEMA", f"Invalid atopile build target {target!r}")
        env = self.build_env()
        res = run_subprocess([self._path, "build", "--build", target], cwd=proj, env=env, timeout_sec=timeout_sec, engine_id="atopile")
        if res.returncode != 0:
            raise AdapterError("ENGINE_CRASHED", f"ato build failed (rc={res.returncode}): {(res.stderr or res.stdout)[:400]}")
        return AdapterResult(
            ok=True,
            artifacts={"project_dir": str(proj)},
            data={"target": target, "ato_telemetry": "0"},
            warnings=(),
            engine=EngineMeta(engine_id="atopile", executable=self._path, version=self._version, duration_ms=res.duration_ms),
        )


def parse_ato_dag_and_beautify(ato_text: str, *, x_gap_px: int = 200, y_gap_px: int = 90) -> dict[str, Any]:
    """Extract module instances/connections from .ato source and compute deterministic Sugiyama positions."""
    instances = {inst: mod for inst, mod in _INSTANCE_RE.findall(ato_text)}
    modules = _MODULE_RE.findall(ato_text)
    imports = _IMPORT_RE.findall(ato_text)

    node_ids = sorted(set(instances.keys()) | set(modules))
    adj: dict[str, list[str]] = {n: [] for n in node_ids}
    indeg: dict[str, int] = {n: 0 for n in node_ids}
    edges: list[tuple[str, str]] = []

    for src_raw, dst_raw in _CONNECT_RE.findall(ato_text):
        src = src_raw.split(".")[0]
        dst = dst_raw.split(".")[0]
        if src in adj and dst in adj and src != dst and (src, dst) not in edges:
            edges.append((src, dst))
            adj[src].append(dst)
            indeg[dst] += 1

    # Kahn topological layering (strictly cycle-safe)
    queue = sorted(n for n in node_ids if indeg[n] == 0)
    layer: dict[str, int] = {n: 0 for n in queue}
    topo: list[str] = []
    while queue:
        cur = queue.pop(0)
        topo.append(cur)
        for nxt in sorted(adj[cur]):
            layer[nxt] = max(layer.get(nxt, 0), layer[cur] + 1)
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(topo) != len(node_ids):
        raise AdapterError("INVALID_SCHEMA", "CYCLE_DETECTED in .ato connection graph")

    layers: dict[int, list[str]] = {}
    for nid in topo:
        layers.setdefault(layer.get(nid, 0), []).append(nid)

    positions: list[dict[str, Any]] = []
    for l_idx in sorted(layers):
        for order, nid in enumerate(sorted(layers[l_idx])):
            positions.append({
                "id": nid,
                "module": instances.get(nid, nid),
                "layer": l_idx,
                "order": order,
                "x_px": l_idx * x_gap_px,
                "y_px": order * y_gap_px,
            })

    return {
        "imports": sorted(set(imports)),
        "positions": positions,
        "edges": [{"from": a, "to": b} for a, b in edges],
    }


def reconcile_pinmap_unidirectional(
    ato_path: pathlib.Path | str,
    pinmap_path: pathlib.Path | str,
    swaps: list[tuple[str, str]],
) -> dict[str, Any]:
    """Apply valid GUI pin swaps ONLY into `pinmap.json`, proving `.ato` stays byte-identical.

    Rejects:
    - human-locked pins (`KERNEL_LOCK_VIOLATION`)
    - power/ground or cross-bank swaps (`PIN_SWAP_FORBIDDEN`)
    - duplicate/unknown pin names (`INVALID_SCHEMA`)
    """
    ato_p = pathlib.Path(ato_path).resolve()
    pm_p = pathlib.Path(pinmap_path).resolve()
    if not ato_p.is_file():
        raise AdapterError("INVALID_SCHEMA", f"Missing .ato source file: {ato_p}")
    if not pm_p.is_file():
        raise AdapterError("INVALID_SCHEMA", f"Missing pinmap.json: {pm_p}")

    ato_sha_before = sha256_file(ato_p)
    data = json.loads(pm_p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("pins"), list):
        raise AdapterError("INVALID_SCHEMA", "pinmap.json must contain a 'pins' array")

    pins: list[dict[str, Any]] = data["pins"]
    by_pin: dict[str, dict[str, Any]] = {}
    for entry in pins:
        pin_id = str(entry.get("pin", "")).strip()
        if not pin_id or pin_id in by_pin:
            raise AdapterError("INVALID_SCHEMA", f"Invalid or duplicate pin id {pin_id!r} in pinmap.json")
        by_pin[pin_id] = entry

    applied: list[dict[str, str]] = []
    for pin_a, pin_b in swaps:
        if pin_a not in by_pin or pin_b not in by_pin:
            raise AdapterError("INVALID_SCHEMA", f"Unknown pin in swap ({pin_a}, {pin_b})")
        ea, eb = by_pin[pin_a], by_pin[pin_b]
        if ea.get("locked") or eb.get("locked"):
            raise AdapterError("KERNEL_LOCK_VIOLATION", f"Refusing swap involving human-locked pin ({pin_a}, {pin_b})")
        if ea.get("is_power") or eb.get("is_power"):
            raise AdapterError("INVALID_SCHEMA", f"PIN_SWAP_FORBIDDEN: power pin in ({pin_a}, {pin_b})")
        if ea.get("bank") != eb.get("bank"):
            raise AdapterError(
                "INVALID_SCHEMA",
                f"PIN_SWAP_FORBIDDEN: cross-bank swap {ea.get('bank')} vs {eb.get('bank')}",
            )
        ea["signal"], eb["signal"] = eb["signal"], ea["signal"]
        applied.append({"pin_a": pin_a, "pin_b": pin_b})

    data["ato_source_sha256"] = ato_sha_before
    data["rev"] = int(data.get("rev", 0)) + (1 if applied else 0)
    data["direction"] = "unidirectional_gui_to_pinmap_only"

    # Atomic replace ensures no truncated pinmap.json on crash
    tmp = pm_p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, pm_p)

    # Hard proof: .ato file MUST remain byte-for-byte identical
    ato_sha_after = sha256_file(ato_p)
    assert ato_sha_after == ato_sha_before, "UNIDIRECTIONAL_VIOLATION: .ato source file was modified!"

    return {
        "ok": True,
        "ato_sha256_before": ato_sha_before,
        "ato_sha256_after": ato_sha_after,
        "ato_untouched": True,
        "swaps_applied": applied,
        "pinmap_rev": data["rev"],
    }
