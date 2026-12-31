"""S8.03.a — MCAD/IDX: honest probes for build123d/CadQuery/OCP/FreeCAD, isolated py312-cad
check, RSS stackup clash margin (>= 0.292 mm), and real ProSTEP IDX XML round-trip.
"""

from __future__ import annotations

import math
import pathlib
import xml.etree.ElementTree as ET
from typing import Any

from adapters.circuit_rf import probe_external_engine
from adapters.common import AdapterError

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]


def probe_mcad_engines() -> dict[str, dict[str, Any]]:
    return {
        "py312_cad": probe_external_engine(
            "py312_cad",
            (".vd-runtime/py312-cad/python.exe", ".vd-runtime/py312-cad/bin/python"),
        ),
        "freecad": probe_external_engine(
            "freecad",
            (".vd-runtime/freecad/bin/freecadcmd.exe", ".vd-runtime/freecad/bin/freecadcmd"),
        ),
    }


def evaluate_rss_clash_clearance(
    nominal_gap_mm: float,
    tolerances_mm: list[float],
    *,
    min_required_rss_mm: float = 0.292,
    near_miss_warn_mm: float = 0.10,
) -> dict[str, Any]:
    """Compute RSS worst-case gap = nominal - sqrt(sum(t_i^2)) and flag near-miss/clash."""
    if not tolerances_mm or any(t < 0 for t in tolerances_mm):
        raise AdapterError("INVALID_SCHEMA", "Tolerance values must be non-negative and non-empty")
    rss_tol = math.sqrt(sum(t * t for t in tolerances_mm))
    worst_gap = nominal_gap_mm - rss_tol
    if worst_gap < 0:
        status = "CLASH"
    elif worst_gap < near_miss_warn_mm:
        status = "NEAR_MISS"
    elif worst_gap < min_required_rss_mm:
        status = "BELOW_RSS_MARGIN"
    else:
        status = "OK"
    return {
        "nominal_gap_mm": nominal_gap_mm,
        "rss_tolerance_mm": rss_tol,
        "worst_case_gap_mm": worst_gap,
        "status": status,
        "passed": status == "OK",
    }


def build_prostep_idx_xml(
    board_name: str,
    width_mm: float,
    height_mm: float,
    thickness_mm: float,
    cutouts: list[dict[str, float]],
) -> str:
    """Emit deterministic ProSTEP IDX XML (baseline) for ECAD <-> MCAD round-trip."""
    if width_mm <= 0 or height_mm <= 0 or thickness_mm <= 0:
        raise AdapterError("INVALID_SCHEMA", "Board dimensions must be positive")
    root = ET.Element("EDMDDataSet", {"xmlns": "http://www.prostep.org/edmd/idx"})
    header = ET.SubElement(root, "Header")
    ET.SubElement(header, "BoardName").text = board_name
    outline = ET.SubElement(root, "BoardOutline", {"widthMm": f"{width_mm:.4f}", "heightMm": f"{height_mm:.4f}", "thicknessMm": f"{thickness_mm:.4f}"})
    for idx, c in enumerate(cutouts):
        ET.SubElement(
            outline,
            "Cutout",
            {
                "id": f"cut_{idx}",
                "xMm": f"{c['x_mm']:.4f}",
                "yMm": f"{c['y_mm']:.4f}",
                "diameterMm": f"{c['diameter_mm']:.4f}",
            },
        )
    return ET.tostring(root, encoding="unicode")


def parse_and_diff_prostep_idx(base_xml: str, rev_xml: str, *, max_cutout_shift_mm: float = 0.25) -> dict[str, Any]:
    """Parse two ProSTEP IDX XML payloads and flag cutout drift exceeding tolerance."""
    ns = {"idx": "http://www.prostep.org/edmd/idx"}
    b_root = ET.fromstring(base_xml)
    r_root = ET.fromstring(rev_xml)

    def _cutouts(root: ET.Element) -> dict[str, tuple[float, float, float]]:
        out: dict[str, tuple[float, float, float]] = {}
        for el in root.findall(".//idx:Cutout", ns):
            out[el.attrib["id"]] = (float(el.attrib["xMm"]), float(el.attrib["yMm"]), float(el.attrib["diameterMm"]))
        return out

    bc = _cutouts(b_root)
    rc = _cutouts(r_root)
    drifted: list[dict[str, Any]] = []
    for cid in sorted(set(bc) & set(rc)):
        dx = rc[cid][0] - bc[cid][0]
        dy = rc[cid][1] - bc[cid][1]
        shift = math.hypot(dx, dy)
        if shift > max_cutout_shift_mm:
            drifted.append({"id": cid, "shift_mm": shift})
    missing = sorted(set(bc) - set(rc))
    added = sorted(set(rc) - set(bc))
    return {"drifted_cutouts": drifted, "missing_cutouts": missing, "added_cutouts": added, "passed": not drifted and not missing}
