"""Backend adapter for cli_anything.kicad calling real KiCad10Bridge & probe_kicad_ipc."""

from __future__ import annotations

import pathlib
from typing import Any, Dict

from cli_anything.vd_common.vd_harness_guard import VdGuardContext, ensure_backend_paths

ensure_backend_paths("packages/vd-daemon/src")

from kicad.cli_runner import KiCad10Bridge, probe_kicad_ipc  # noqa: E402


def bridge_status(cas_dir: pathlib.Path) -> Dict[str, Any]:
    with VdGuardContext(command_hint="cli-anything-kicad status"):
        return KiCad10Bridge(pathlib.Path(cas_dir)).status()


def ipc_probe(timeout_ms: int = 250) -> Dict[str, Any]:
    with VdGuardContext(command_hint="cli-anything-kicad probe-ipc"):
        return probe_kicad_ipc(timeout_ms=timeout_ms)


def run_sch_erc(sch_path: pathlib.Path, cas_dir: pathlib.Path) -> Dict[str, Any]:
    with VdGuardContext(command_hint="cli-anything-kicad erc"):
        return KiCad10Bridge(pathlib.Path(cas_dir)).run_erc(pathlib.Path(sch_path))


def run_pcb_drc(pcb_path: pathlib.Path, cas_dir: pathlib.Path) -> Dict[str, Any]:
    with VdGuardContext(command_hint="cli-anything-kicad drc"):
        return KiCad10Bridge(pathlib.Path(cas_dir)).run_drc(pathlib.Path(pcb_path))


def export_pcb_step(pcb_path: pathlib.Path, cas_dir: pathlib.Path, out_path: pathlib.Path | None = None) -> Dict[str, Any]:
    with VdGuardContext(command_hint="cli-anything-kicad export-step") as guard:
        res = KiCad10Bridge(pathlib.Path(cas_dir)).export_step(pathlib.Path(pcb_path), out_path=out_path)
        step_file = res.get("step_path")
        if step_file and pathlib.Path(step_file).is_file():
            ok, msg = guard.verify_output(pathlib.Path(step_file), "step")
            res["magic_verified"] = ok
            res["magic_detail"] = msg
        return res
