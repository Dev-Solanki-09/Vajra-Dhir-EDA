"""Exact integer-grounded geometric DRC checks (segment-to-segment, OBB SAT, Union-Find)."""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

PointNm = Tuple[int, int]


def _orient(a: PointNm, b: PointNm, c: PointNm) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: PointNm, b: PointNm, p: PointNm) -> bool:
    return (
        min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
        and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
    )


def segments_intersect(a1: PointNm, a2: PointNm, b1: PointNm, b2: PointNm) -> bool:
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)

    if (o1 > 0 and o2 < 0 or o1 < 0 and o2 > 0) and (o3 > 0 and o4 < 0 or o3 < 0 and o4 > 0):
        return True
    if o1 == 0 and _on_segment(a1, a2, b1):
        return True
    if o2 == 0 and _on_segment(a1, a2, b2):
        return True
    if o3 == 0 and _on_segment(b1, b2, a1):
        return True
    if o4 == 0 and _on_segment(b1, b2, a2):
        return True
    return False


def _point_to_segment_distance_nm(p: PointNm, a: PointNm, b: PointNm) -> float:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    proj_x = a[0] + t * dx
    proj_y = a[1] + t * dy
    return math.hypot(p[0] - proj_x, p[1] - proj_y)


def segment_to_segment_distance_nm(a1: PointNm, a2: PointNm, b1: PointNm, b2: PointNm) -> int:
    if segments_intersect(a1, a2, b1, b2):
        return 0
    d = min(
        _point_to_segment_distance_nm(a1, b1, b2),
        _point_to_segment_distance_nm(a2, b1, b2),
        _point_to_segment_distance_nm(b1, a1, a2),
        _point_to_segment_distance_nm(b2, a1, a2),
    )
    return int(round(d))


def check_trace_clearances(traces: Iterable[Dict[str, Any]], min_clearance_nm: int = 150_000) -> List[Dict[str, Any]]:
    items = list(traces)
    findings: List[Dict[str, Any]] = []
    for i in range(len(items)):
        t1 = items[i]
        for j in range(i + 1, len(items)):
            t2 = items[j]
            if t1.get("layer_name") != t2.get("layer_name") or t1.get("net_id") == t2.get("net_id"):
                continue
            a1 = (int(t1["x1_nm"]), int(t1["y1_nm"]))
            a2 = (int(t1["x2_nm"]), int(t1["y2_nm"]))
            b1 = (int(t2["x1_nm"]), int(t2["y1_nm"]))
            b2 = (int(t2["x2_nm"]), int(t2["y2_nm"]))
            center_dist = segment_to_segment_distance_nm(a1, a2, b1, b2)
            edge_gap_nm = center_dist - (int(t1.get("width_nm") or 0) + int(t2.get("width_nm") or 0)) / 2.0
            if center_dist == 0 or edge_gap_nm < min_clearance_nm:
                code = "DRC-SHORT" if center_dist == 0 else "DRC-CLEARANCE"
                findings.append({
                    "code": code,
                    "severity": "error",
                    "passed": False,
                    "entity_ids": [str(t1.get("id") or "TRACE1"), str(t2.get("id") or "TRACE2")],
                    "message": (
                        f"Copper short between {t1.get('net_id')} and {t2.get('net_id')} on {t1.get('layer_name')}"
                        if center_dist == 0
                        else f"Different-net trace clearance {max(0.0, edge_gap_nm / 1e6):.3f} mm < {min_clearance_nm / 1e6:.3f} mm"
                    ),
                    "remediation": "Separate traces by >= 0.150 mm clearance",
                })
    return findings


def _obb_corners(cx: float, cy: float, w: float, h: float, rot_mdeg: int) -> List[Tuple[float, float]]:
    rad = math.radians(rot_mdeg / 1000.0)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    hw, hh = w / 2.0, h / 2.0
    return [
        (cx + dx * cos_a - dy * sin_a, cy + dx * sin_a + dy * cos_a)
        for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    ]


def _obb_axes(corners: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    axes = []
    for idx in (0, 1):
        p1, p2 = corners[idx], corners[(idx + 1) % 4]
        ex, ey = p2[0] - p1[0], p2[1] - p1[1]
        norm = math.hypot(ex, ey) or 1.0
        axes.append((-ey / norm, ex / norm))
    return axes


def _obb_overlap(c1: List[Tuple[float, float]], c2: List[Tuple[float, float]]) -> bool:
    for ax, ay in _obb_axes(c1) + _obb_axes(c2):
        p1 = [x * ax + y * ay for x, y in c1]
        p2 = [x * ax + y * ay for x, y in c2]
        if max(p1) <= min(p2) or max(p2) <= min(p1):
            return False
    return True


def _infer_courtyard_nm(comp: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    w = comp.get("courtyard_w_nm")
    h = comp.get("courtyard_h_nm")
    if w and h:
        return int(w), int(h)
    fp = str(comp.get("footprint") or comp.get("footprint_name") or "").lower()
    if "led_d5.0mm" in fp:
        return 5_800_000, 5_800_000
    if "0402" in fp:
        return 1_600_000, 900_000
    if "0603" in fp:
        return 2_200_000, 1_300_000
    if "0805" in fp:
        return 2_800_000, 1_800_000
    return None


def check_courtyard_obb_overlaps(components: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = list(components)
    boxes: List[Tuple[Dict[str, Any], List[Tuple[float, float]], str]] = []
    for c in items:
        dims = _infer_courtyard_nm(c)
        if dims is None:
            continue
        corners = _obb_corners(
            float(c.get("x_nm") or 0),
            float(c.get("y_nm") or 0),
            float(dims[0]),
            float(dims[1]),
            int(c.get("rot_mdeg") or 0),
        )
        side = str(c.get("side") or "top").lower()
        boxes.append((c, corners, side))

    findings: List[Dict[str, Any]] = []
    for i in range(len(boxes)):
        c1, b1, s1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            c2, b2, s2 = boxes[j]
            if s1 != s2:
                continue
            if _obb_overlap(b1, b2):
                findings.append({
                    "code": "VD-DRC-COURTYARD_OVERLAP",
                    "severity": "error",
                    "passed": False,
                    "entity_ids": [str(c1.get("id") or c1.get("refdes")), str(c2.get("id") or c2.get("refdes"))],
                    "message": f"Courtyard overlap between {c1.get('refdes')} and {c2.get('refdes')}",
                    "remediation": "Increase component spacing so F.CrtYd courtyards do not intersect",
                })
    return findings


def check_unrouted_nets(
    pads: Iterable[Dict[str, Any]],
    traces: Iterable[Dict[str, Any]],
    vias: Iterable[Dict[str, Any]],
    zones: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    by_net: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for p in pads:
        nid = str(p.get("net_id") or "").strip()
        if nid:
            by_net.setdefault(nid, {"pads": [], "traces": [], "vias": [], "zones": []})["pads"].append(p)
    for t in traces:
        nid = str(t.get("net_id") or "").strip()
        if nid:
            by_net.setdefault(nid, {"pads": [], "traces": [], "vias": [], "zones": []})["traces"].append(t)
    for v in vias:
        nid = str(v.get("net_id") or "").strip()
        if nid:
            by_net.setdefault(nid, {"pads": [], "traces": [], "vias": [], "zones": []})["vias"].append(v)
    for z in zones:
        nid = str(z.get("net_id") or "").strip()
        if nid:
            by_net.setdefault(nid, {"pads": [], "traces": [], "vias": [], "zones": []})["zones"].append(z)

    findings: List[Dict[str, Any]] = []
    tol_nm = 50_000
    for net_id, elems in by_net.items():
        pad_list = elems["pads"]
        if len(pad_list) < 2:
            continue
        nodes: List[Tuple[str, Dict[str, Any]]] = [("pad", p) for p in pad_list]
        nodes.extend(("trace", t) for t in elems["traces"])
        nodes.extend(("via", v) for v in elems["vias"])
        nodes.extend(("zone", z) for z in elems["zones"])
        parent = list(range(len(nodes)))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        def _connected(n1: Tuple[str, Dict[str, Any]], n2: Tuple[str, Dict[str, Any]]) -> bool:
            k1, d1 = n1
            k2, d2 = n2
            if k1 == "zone" or k2 == "zone":
                return False  # Explicit zone polygon connectivity can be added when polygons are present
            if k1 == "pad" and k2 == "trace":
                p = (int(d1["x_nm"]), int(d1["y_nm"]))
                a = (int(d2["x1_nm"]), int(d2["y1_nm"]))
                b = (int(d2["x2_nm"]), int(d2["y2_nm"]))
                return _point_to_segment_distance_nm(p, a, b) <= tol_nm + int(d2.get("width_nm") or 0) / 2.0
            if k1 == "trace" and k2 == "pad":
                return _connected(n2, n1)
            if k1 == "trace" and k2 == "trace":
                if d1.get("layer_name") != d2.get("layer_name"):
                    return False
                a1, a2 = (int(d1["x1_nm"]), int(d1["y1_nm"])), (int(d1["x2_nm"]), int(d1["y2_nm"]))
                b1, b2 = (int(d2["x1_nm"]), int(d2["y1_nm"])), (int(d2["x2_nm"]), int(d2["y2_nm"]))
                return segment_to_segment_distance_nm(a1, a2, b1, b2) <= tol_nm
            if k1 == "via" and k2 in ("pad", "trace"):
                vx, vy = int(d1["x_nm"]), int(d1["y_nm"])
                if k2 == "pad":
                    return math.hypot(vx - int(d2["x_nm"]), vy - int(d2["y_nm"])) <= tol_nm
                a = (int(d2["x1_nm"]), int(d2["y1_nm"]))
                b = (int(d2["x2_nm"]), int(d2["y2_nm"]))
                return _point_to_segment_distance_nm((vx, vy), a, b) <= tol_nm + int(d2.get("width_nm") or 0) / 2.0
            if k2 == "via" and k1 in ("pad", "trace"):
                return _connected(n2, n1)
            return False

        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                if _connected(nodes[i], nodes[j]):
                    union(i, j)

        pad_roots = {find(idx) for idx in range(len(pad_list))}
        if len(pad_roots) > 1:
            findings.append({
                "code": "VD-DRC-UNROUTED_NET",
                "severity": "error",
                "passed": False,
                "entity_ids": [str(p.get("id") or net_id) for p in pad_list],
                "message": f"Net {net_id} has {len(pad_roots)} disconnected copper islands",
                "remediation": f"Route connecting copper or GND pour across all pads of {net_id}",
            })
    return findings
