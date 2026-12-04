"""Canonical KiCad PCB copper geometry extraction & orientation-invariant SHA-256 hashing."""

from __future__ import annotations

import hashlib
import json
import logging
import pathlib
from typing import Any

try:
    from ..kicad_bridge import (
        _atom_or_str_val,
        _find_child,
        _find_children,
        mm_to_nm,
        parse_sexpr,
    )
except ImportError:
    from kicad_bridge import (  # type: ignore[no-redef]
        _atom_or_str_val,
        _find_child,
        _find_children,
        mm_to_nm,
        parse_sexpr,
    )

_LOG = logging.getLogger(__name__)


def _canonical_endpoint_pair(
    x1_nm: int,
    y1_nm: int,
    x2_nm: int,
    y2_nm: int,
    arc_mid_x_nm: int | None = None,
    arc_mid_y_nm: int | None = None,
) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int] | None]:
    p1 = (int(x1_nm), int(y1_nm))
    p2 = (int(x2_nm), int(y2_nm))
    mid = (int(arc_mid_x_nm), int(arc_mid_y_nm)) if (arc_mid_x_nm is not None and arc_mid_y_nm is not None) else None
    if p1 <= p2:
        return p1, p2, mid
    return p2, p1, mid


def _canonicalize_polygon_ring(pts: list[list[int]] | list[tuple[int, int]]) -> list[list[int]]:
    ring = [[int(p[0]), int(p[1])] for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2]
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    if not ring:
        return []
    # Rotate cyclic ring to start at lexicographically minimal vertex; pick deterministic winding direction
    min_idx = min(range(len(ring)), key=lambda i: (ring[i][0], ring[i][1]))
    fwd = ring[min_idx:] + ring[:min_idx]
    rev_ring = list(reversed(ring))
    min_rev = min(range(len(rev_ring)), key=lambda i: (rev_ring[i][0], rev_ring[i][1]))
    bwd = rev_ring[min_rev:] + rev_ring[:min_rev]
    return fwd if fwd <= bwd else bwd


def _hash_segment(seg: dict[str, Any]) -> str:
    p1, p2, mid = _canonical_endpoint_pair(
        int(seg["x1_nm"]),
        int(seg["y1_nm"]),
        int(seg["x2_nm"]),
        int(seg["y2_nm"]),
        seg.get("arc_mid_x_nm"),
        seg.get("arc_mid_y_nm"),
    )
    mid_part = f":{mid[0]}:{mid[1]}" if mid is not None else ""
    kind = "arc" if mid is not None else "seg"
    canonical = (
        f"{kind}:{seg['layer']}:{p1[0]}:{p1[1]}:{p2[0]}:{p2[1]}{mid_part}:"
        f"{int(seg['width_nm'])}:{seg['net_name']}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_via(via: dict[str, Any]) -> str:
    s_layer = str(via.get("start_layer") or "F.Cu")
    e_layer = str(via.get("end_layer") or "B.Cu")
    layers = sorted((s_layer, e_layer))
    canonical = (
        f"via:{int(via['x_nm'])}:{int(via['y_nm'])}:{int(via['size_nm'])}:{int(via['drill_nm'])}:"
        f"{layers[0]}:{layers[1]}:{via['net_name']}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_copper_zone(zone: dict[str, Any]) -> str:
    ring = _canonicalize_polygon_ring(zone.get("polygon_nm") or [])
    canonical = (
        f"zone:{zone.get('layer', 'F.Cu')}:{zone.get('zone_kind', 'pour')}:"
        f"{zone.get('net_name', '')}:{int(zone.get('priority', 0))}:{int(zone.get('clearance_nm', 200000))}:"
        f"{json.dumps(ring, separators=(',', ':'))}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_copper_geometry(
    pcb_path: pathlib.Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[int, str]]:
    trees = parse_sexpr(pcb_path.read_text(encoding="utf-8", errors="replace"))
    root = (
        trees[0]
        if (
            isinstance(trees, list)
            and trees
            and isinstance(trees[0], list)
            and _atom_or_str_val(trees[0][0]) == "kicad_pcb"
        )
        else trees
    )
    net_map: dict[int, str] = {}
    for net_n in _find_children(root, "net"):
        if len(net_n) >= 3:
            try:
                net_map[int(_atom_or_str_val(net_n[1]))] = str(_atom_or_str_val(net_n[2]))
            except (TypeError, ValueError, IndexError) as exc:
                _LOG.debug("Skipping malformed net node in PCB extract: %s", exc)

    segments: list[dict[str, Any]] = []
    for tag_name in ("segment", "arc"):
        for seg in _find_children(root, tag_name):
            st = _find_child(seg, "start")
            en = _find_child(seg, "end")
            mid_n = _find_child(seg, "mid")
            wd = _find_child(seg, "width")
            ly = _find_child(seg, "layer")
            nt = _find_child(seg, "net")
            uu = _find_child(seg, "uuid")
            if not (st and en and wd and ly):
                continue
            if tag_name == "arc" and not mid_n:
                continue
            n_idx = int(_atom_or_str_val(nt[1])) if (nt and len(nt) >= 2) else 0
            segments.append(
                {
                    "uuid": _atom_or_str_val(uu[1]) if (uu and len(uu) >= 2) else "",
                    "x1_nm": mm_to_nm(_atom_or_str_val(st[1])),
                    "y1_nm": mm_to_nm(_atom_or_str_val(st[2])),
                    "x2_nm": mm_to_nm(_atom_or_str_val(en[1])),
                    "y2_nm": mm_to_nm(_atom_or_str_val(en[2])),
                    "arc_mid_x_nm": mm_to_nm(_atom_or_str_val(mid_n[1])) if (mid_n and len(mid_n) >= 3) else None,
                    "arc_mid_y_nm": mm_to_nm(_atom_or_str_val(mid_n[2])) if (mid_n and len(mid_n) >= 3) else None,
                    "width_nm": mm_to_nm(_atom_or_str_val(wd[1])),
                    "layer": str(_atom_or_str_val(ly[1])),
                    "net_idx": n_idx,
                    "net_name": net_map.get(n_idx, ""),
                }
            )

    vias: list[dict[str, Any]] = []
    for via in _find_children(root, "via"):
        at_n = _find_child(via, "at")
        sz_n = _find_child(via, "size")
        dr_n = _find_child(via, "drill")
        ly_n = _find_child(via, "layers")
        nt = _find_child(via, "net")
        uu = _find_child(via, "uuid")
        if not (at_n and sz_n and dr_n):
            continue
        s_layer = str(_atom_or_str_val(ly_n[1])) if (ly_n and len(ly_n) >= 3) else "F.Cu"
        e_layer = str(_atom_or_str_val(ly_n[2])) if (ly_n and len(ly_n) >= 3) else "B.Cu"
        vias.append(
            {
                "uuid": _atom_or_str_val(uu[1]) if (uu and len(uu) >= 2) else "",
                "x_nm": mm_to_nm(_atom_or_str_val(at_n[1])),
                "y_nm": mm_to_nm(_atom_or_str_val(at_n[2])),
                "size_nm": mm_to_nm(_atom_or_str_val(sz_n[1])),
                "drill_nm": mm_to_nm(_atom_or_str_val(dr_n[1])),
                "start_layer": s_layer,
                "end_layer": e_layer,
                "net_name": net_map.get(int(_atom_or_str_val(nt[1])) if (nt and len(nt) >= 2) else 0, ""),
            }
        )

    zones: list[dict[str, Any]] = []
    for zone in _find_children(root, "zone"):
        uu = _find_child(zone, "uuid")
        ly_n = _find_child(zone, "layer")
        net_n = _find_child(zone, "net")
        net_name_n = _find_child(zone, "net_name")
        poly_n = _find_child(zone, "polygon")
        pts_n = _find_child(poly_n, "pts") if poly_n else None
        if not pts_n:
            continue
        pts_nm: list[list[int]] = []
        for xy in _find_children(pts_n, "xy"):
            if len(xy) >= 3:
                pts_nm.append([mm_to_nm(_atom_or_str_val(xy[1])), mm_to_nm(_atom_or_str_val(xy[2]))])
        if len(pts_nm) < 3:
            continue
        net_idx = int(_atom_or_str_val(net_n[1])) if (net_n and len(net_n) >= 2 and _atom_or_str_val(net_n[1]).lstrip("-").isdigit()) else 0
        net_name = str(_atom_or_str_val(net_name_n[1])) if (net_name_n and len(net_name_n) >= 2) else net_map.get(net_idx, "")
        prio_n = _find_child(zone, "priority")
        clr_n = _find_child(zone, "clearance")
        z_kind = "keepout_copper" if _find_child(zone, "keepout") is not None else "pour"
        zones.append(
            {
                "uuid": _atom_or_str_val(uu[1]) if (uu and len(uu) >= 2) else "",
                "layer": str(_atom_or_str_val(ly_n[1])) if (ly_n and len(ly_n) >= 2) else "F.Cu",
                "zone_kind": z_kind,
                "net_name": net_name,
                "priority": int(_atom_or_str_val(prio_n[1])) if (prio_n and len(prio_n) >= 2 and _atom_or_str_val(prio_n[1]).lstrip("-").isdigit()) else 0,
                "clearance_nm": mm_to_nm(_atom_or_str_val(clr_n[1])) if (clr_n and len(clr_n) >= 2) else 200000,
                "polygon_nm": pts_nm,
            }
        )

    return segments, vias, zones, net_map


def _extract_segments_and_vias(
    pcb_path: pathlib.Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, str]]:
    segs, vias, _zones, net_map = _extract_copper_geometry(pcb_path)
    return segs, vias, net_map
