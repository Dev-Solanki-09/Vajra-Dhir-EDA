"""S9.01 — 6 fab presets, honest probes (KiKit 1.8.1, iBOM, 2581check, WireViz),
real IPC-2581 XML validator, 6-fab DFM checker, and deterministic `vd-ci` manifest generator.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import xml.etree.ElementTree as ET
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
FAB_DIR = REPO_ROOT / "registry" / "fabs"
REQUIRED_FABS = ("jlcpcb", "pcbway", "oshpark", "lioncircuits", "pcbpower_india", "eurocircuits")


def probe_fab_tools(*, allow_path_fallback: bool = False) -> dict[str, dict[str, Any]]:
    return {
        "kikit": probe_external_engine("kikit", (".vd-runtime/py314/Scripts/kikit.exe", ".vd-runtime/py314/bin/kikit"), allow_path_fallback=allow_path_fallback, path_name="kikit"),
        "ibom": probe_external_engine("ibom", (".vd-runtime/py314/Scripts/generate_interactive_bom.exe",), allow_path_fallback=allow_path_fallback, path_name="generate_interactive_bom"),
        "ipc2581check": probe_external_engine("ipc2581check", (".vd-runtime/tools/2581check.exe", ".vd-runtime/tools/2581check"), allow_path_fallback=allow_path_fallback, path_name="2581check"),
        "wireviz": probe_external_engine("wireviz", (".vd-runtime/py314/Scripts/wireviz.exe", ".vd-runtime/py314/bin/wireviz"), allow_path_fallback=allow_path_fallback, path_name="wireviz"),
    }


def load_fab_presets() -> dict[str, dict[str, Any]]:
    presets: dict[str, dict[str, Any]] = {}
    for fid in REQUIRED_FABS:
        p = FAB_DIR / f"{fid}.json"
        if not p.is_file():
            raise AdapterError("INVALID_SCHEMA", f"Missing required fab preset: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        for key in ("id", "name", "currency", "min_trace_nm", "min_space_nm", "min_drill_nm", "min_annular_ring_nm", "min_mask_dam_nm", "max_layers"):
            if key not in data:
                raise AdapterError("INVALID_SCHEMA", f"Fab preset {fid} missing required key {key!r}")
        presets[fid] = data
    return presets


def check_board_against_fab_preset(
    fab_id: str,
    *,
    layers: int,
    min_trace_nm: int,
    min_space_nm: int,
    min_drill_nm: int,
    min_annular_ring_nm: int,
    min_mask_dam_nm: int,
) -> list[str]:
    presets = load_fab_presets()
    if fab_id not in presets:
        raise AdapterError("INVALID_SCHEMA", f"Unknown fab preset {fab_id!r}")
    fab = presets[fab_id]
    issues: list[str] = []
    if layers > int(fab["max_layers"]):
        issues.append(f"LAYER_COUNT_EXCEEDED: {layers} > {fab['max_layers']}")
    if min_trace_nm < int(fab["min_trace_nm"]):
        issues.append(f"TRACE_TOO_NARROW: {min_trace_nm} < {fab['min_trace_nm']} nm")
    if min_space_nm < int(fab["min_space_nm"]):
        issues.append(f"SPACE_TOO_TIGHT: {min_space_nm} < {fab['min_space_nm']} nm")
    if min_drill_nm < int(fab["min_drill_nm"]):
        issues.append(f"DRILL_TOO_SMALL: {min_drill_nm} < {fab['min_drill_nm']} nm")
    if min_annular_ring_nm < int(fab["min_annular_ring_nm"]):
        issues.append(f"ANNULAR_RING_SMALL: {min_annular_ring_nm} < {fab['min_annular_ring_nm']} nm")
    if min_mask_dam_nm < int(fab["min_mask_dam_nm"]):
        issues.append(f"MASK_DAM_SLIVER: {min_mask_dam_nm} < {fab['min_mask_dam_nm']} nm")
    return issues


def validate_ipc2581_xml(xml_text: str) -> dict[str, Any]:
    """Validate IPC-2581 XML structure (root, Content, Ecad, CadData, Bom)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise AdapterError("INVALID_SCHEMA", f"Malformed IPC-2581 XML: {exc}") from exc
    tag = root.tag.split("}")[-1]
    if tag != "IPC-2581":
        raise AdapterError("INVALID_SCHEMA", f"Expected IPC-2581 root element, got {tag!r}")
    present = {el.tag.split("}")[-1] for el in root.iter()}
    required = {"Content", "Ecad", "CadData", "Bom"}
    missing = sorted(required - present)
    return {"valid": not missing, "missing_sections": missing, "element_count": len(list(root.iter()))}


def build_vd_ci_release_manifest(bundle_dir: pathlib.Path | str) -> dict[str, Any]:
    """Compute deterministic SHA-256 manifest for all fabrication artifacts in bundle_dir."""
    root = pathlib.Path(bundle_dir).resolve()
    if not root.is_dir():
        raise AdapterError("INVALID_SCHEMA", f"Missing bundle directory: {root}")
    entries: list[dict[str, Any]] = []
    for p in sorted(f for f in root.rglob("*") if f.is_file()):
        rel = p.relative_to(root).as_posix()
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        entries.append({"path": rel, "bytes": p.stat().st_size, "sha256": digest})
    if not entries:
        raise AdapterError("INVALID_SCHEMA", "Empty fab release bundle")
    return {"schema": "vd-ci-fab-manifest/v1", "file_count": len(entries), "files": entries}
