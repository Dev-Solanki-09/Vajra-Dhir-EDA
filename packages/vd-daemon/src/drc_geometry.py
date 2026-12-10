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


def _uf_find(parent: List[int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def _uf_union(parent: List[int], a: int, b: int) -> None:
    ra, rb = _uf_find(parent, a), _uf_find(parent, b)
    if ra != rb:
        parent[rb] = ra


def _nodes_connected(n1: Tuple[str, Dict[str, Any]], n2: Tuple[str, Dict[str, Any]], tol_nm: int = 50_000) -> bool:
    k1, d1 = n1
    k2, d2 = n2
    if k1 == "zone" or k2 == "zone":
        return False
    if k1 == "pad" and k2 == "trace":
        p = (int(d1["x_nm"]), int(d1["y_nm"]))
        a = (int(d2["x1_nm"]), int(d2["y1_nm"]))
        b = (int(d2["x2_nm"]), int(d2["y2_nm"]))
        return _point_to_segment_distance_nm(p, a, b) <= tol_nm + int(d2.get("width_nm") or 0) / 2.0
    if k1 == "trace" and k2 == "pad":
        return _nodes_connected(n2, n1, tol_nm)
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
        return _nodes_connected(n2, n1, tol_nm)
    return False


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

        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                if _nodes_connected(nodes[i], nodes[j], tol_nm):
                    _uf_union(parent, i, j)

        pad_roots = {_uf_find(parent, idx) for idx in range(len(pad_list))}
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


def _layers_overlap(a: str, b: str) -> bool:
    return a == b or "*" in a or "*" in b


def _point_to_box_dist_nm(px: int, py: int, x1: int, y1: int, x2: int, y2: int) -> float:
    dx = (x1 - px) if px < x1 else ((px - x2) if px > x2 else 0)
    dy = (y1 - py) if py < y1 else ((py - y2) if py > y2 else 0)
    return math.hypot(dx, dy)


def _box_to_box_dist_nm(
    ax1: int, ay1: int, ax2: int, ay2: int, bx1: int, by1: int, bx2: int, by2: int
) -> float:
    dx = (bx1 - ax2) if ax2 < bx1 else ((ax1 - bx2) if bx2 < ax1 else 0)
    dy = (by1 - ay2) if ay2 < by1 else ((ay1 - by2) if by2 < ay1 else 0)
    return math.hypot(dx, dy)


def _seg_to_box_dist_nm(a: PointNm, b: PointNm, x1: int, y1: int, x2: int, y2: int) -> float:
    edges = [((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))]
    best = min(
        _point_to_box_dist_nm(a[0], a[1], x1, y1, x2, y2),
        _point_to_box_dist_nm(b[0], b[1], x1, y1, x2, y2),
    )
    for e1, e2 in edges:
        best = min(best, float(segment_to_segment_distance_nm(a, b, e1, e2)))
    return best


def run_full_copper_drc(
    *,
    pads: Iterable[Dict[str, Any]],
    traces: Iterable[Dict[str, Any]],
    vias: Iterable[Dict[str, Any]],
    zones: Iterable[Dict[str, Any]],
    components: Iterable[Dict[str, Any]],
    outline: Optional[Dict[str, int]] = None,
    min_clearance_nm: int = 200_000,
) -> Dict[str, Any]:
    """Python parity mirror of Rust `vd-cad-geom::full_copper_drc` (all 9 checks)."""
    pad_list = list(pads)
    trace_list = list(traces)
    via_list = list(vias)
    zone_list = list(zones)
    comp_list = list(components)
    clr = max(100_000, int(min_clearance_nm))
    violations: List[Dict[str, Any]] = []

    # 1. Trace-Trace
    for v in check_trace_clearances(trace_list, min_clearance_nm=clr):
        violations.append({**v, "code": "TRACE_TRACE_SHORT"})

    # 2. Trace-Pad
    for t in trace_list:
        t_net = str(t.get("net_id") or "")
        t_layer = str(t.get("layer_name") or t.get("layer") or "F.Cu")
        a = (int(t["x1_nm"]), int(t["y1_nm"]))
        b = (int(t["x2_nm"]), int(t["y2_nm"]))
        hw = int(t.get("width_nm") or 0) / 2.0
        for p in pad_list:
            p_net = str(p.get("net_id") or "")
            p_layer = str(p.get("layer") or p.get("layer_name") or "F.Cu")
            if p_net == t_net or not _layers_overlap(p_layer, t_layer):
                continue
            px, py = int(p["x_nm"]), int(p["y_nm"])
            hx = int(p.get("size_x_nm") or 500_000) // 2
            hy = int(p.get("size_y_nm") or 500_000) // 2
            dist = _seg_to_box_dist_nm(a, b, px - hx, py - hy, px + hx, py + hy)
            if dist - hw < clr:
                violations.append({
                    "code": "TRACE_PAD_SHORT",
                    "severity": "error",
                    "passed": False,
                    "entity_ids": [str(t.get("id") or "TRACE"), str(p.get("id") or "PAD")],
                    "message": f"Trace {t.get('id')} shorts/violates clearance to pad {p.get('id')}",
                })

    # 3 & 4. Pad-Pad & Drill-Pad
    for i, p1 in enumerate(pad_list):
        p1x, p1y = int(p1["x_nm"]), int(p1["y_nm"])
        p1hx, p1hy = int(p1.get("size_x_nm") or 500_000) // 2, int(p1.get("size_y_nm") or 500_000) // 2
        p1_net = str(p1.get("net_id") or "")
        p1_layer = str(p1.get("layer") or p1.get("layer_name") or "F.Cu")
        p1_drill = int(p1.get("drill_nm") or 0)
        for p2 in pad_list[i + 1:]:
            p2x, p2y = int(p2["x_nm"]), int(p2["y_nm"])
            p2hx, p2hy = int(p2.get("size_x_nm") or 500_000) // 2, int(p2.get("size_y_nm") or 500_000) // 2
            p2_net = str(p2.get("net_id") or "")
            p2_layer = str(p2.get("layer") or p2.get("layer_name") or "F.Cu")
            p2_drill = int(p2.get("drill_nm") or 0)
            if p1_net != p2_net:
                if p1_drill > 0:
                    d_drill = _point_to_box_dist_nm(p1x, p1y, p2x - p2hx, p2y - p2hy, p2x + p2hx, p2y + p2hy)
                    if d_drill < (p1_drill / 2.0) + clr:
                        violations.append({
                            "code": "DRILL_PAD_COLLISION",
                            "severity": "error",
                            "passed": False,
                            "entity_ids": [str(p1.get("id")), str(p2.get("id"))],
                            "message": f"Drill on {p1.get('id')} collides with pad {p2.get('id')}",
                        })
                if p2_drill > 0:
                    d_drill = _point_to_box_dist_nm(p2x, p2y, p1x - p1hx, p1y - p1hy, p1x + p1hx, p1y + p1hy)
                    if d_drill < (p2_drill / 2.0) + clr:
                        violations.append({
                            "code": "DRILL_PAD_COLLISION",
                            "severity": "error",
                            "passed": False,
                            "entity_ids": [str(p2.get("id")), str(p1.get("id"))],
                            "message": f"Drill on {p2.get('id')} collides with pad {p1.get('id')}",
                        })
                if _layers_overlap(p1_layer, p2_layer):
                    gap = _box_to_box_dist_nm(p1x - p1hx, p1y - p1hy, p1x + p1hx, p1y + p1hy, p2x - p2hx, p2y - p2hy, p2x + p2hx, p2y + p2hy)
                    if gap < clr:
                        violations.append({
                            "code": "PAD_PAD_SHORT",
                            "severity": "error",
                            "passed": False,
                            "entity_ids": [str(p1.get("id")), str(p2.get("id"))],
                            "message": f"Pad {p1.get('id')} shorts/violates clearance to pad {p2.get('id')}",
                        })

    # 5. Unplugged via-in-pad
    for via in via_list:
        if bool(via.get("plugged", False)):
            continue
        vx, vy = int(via["x_nm"]), int(via["y_nm"])
        for pad in pad_list:
            if not bool(pad.get("is_smd", int(pad.get("drill_nm") or 0) == 0)):
                continue
            px, py = int(pad["x_nm"]), int(pad["y_nm"])
            hx = int(pad.get("size_x_nm") or 500_000) // 2
            hy = int(pad.get("size_y_nm") or 500_000) // 2
            if abs(vx - px) <= hx and abs(vy - py) <= hy:
                violations.append({
                    "code": "FG15_UNPLUGGED_VIA_IN_PAD",
                    "severity": "error",
                    "passed": False,
                    "entity_ids": [str(via.get("id")), str(pad.get("id"))],
                    "message": f"Unplugged via {via.get('id')} inside SMD pad {pad.get('id')}",
                })

    # 6 & 7. Courtyard OBB overlap & Edge.Cuts overhang
    violations.extend(check_courtyard_obb_overlaps(comp_list))
    if outline is not None:
        ox1, oy1 = int(outline["min_x_nm"]), int(outline["min_y_nm"])
        ox2, oy2 = int(outline["max_x_nm"]), int(outline["max_y_nm"])
        for c in comp_list:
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
            if any(px < ox1 or px > ox2 or py < oy1 or py > oy2 for px, py in corners):
                violations.append({
                    "code": "EDGE_CUTS_OVERHANG",
                    "severity": "error",
                    "passed": False,
                    "entity_ids": [str(c.get("id") or c.get("refdes"))],
                    "message": f"Component {c.get('refdes') or c.get('id')} courtyard overhangs Edge.Cuts",
                })

    # 8. 90-deg / acute bends (acid traps)
    tol_nm = 25_000
    for i in range(len(trace_list)):
        tr_a = trace_list[i]
        for tr_b in trace_list[i + 1:]:
            if tr_a.get("layer_name") != tr_b.get("layer_name") or tr_a.get("net_id") != tr_b.get("net_id"):
                continue
            pts_a = [
                (int(tr_a["x1_nm"]), int(tr_a["y1_nm"]), int(tr_a["x2_nm"]), int(tr_a["y2_nm"])),
                (int(tr_a["x2_nm"]), int(tr_a["y2_nm"]), int(tr_a["x1_nm"]), int(tr_a["y1_nm"])),
            ]
            pts_b = [
                (int(tr_b["x1_nm"]), int(tr_b["y1_nm"]), int(tr_b["x2_nm"]), int(tr_b["y2_nm"])),
                (int(tr_b["x2_nm"]), int(tr_b["y2_nm"]), int(tr_b["x1_nm"]), int(tr_b["y1_nm"])),
            ]
            for ax, ay, ax2, ay2 in pts_a:
                for bx, by, bx2, by2 in pts_b:
                    if abs(ax - bx) <= tol_nm and abs(ay - by) <= tol_nm:
                        vax, vay = float(ax2 - ax), float(ay2 - ay)
                        vbx, vby = float(bx2 - bx), float(by2 - by)
                        mag = math.hypot(vax, vay) * math.hypot(vbx, vby)
                        if mag > 0:
                            cos_ang = max(-1.0, min(1.0, (vax * vbx + vay * vby) / mag))
                            if -0.09 <= cos_ang < 0.99:
                                violations.append({
                                    "code": "ACID_TRAP_90_DEG",
                                    "severity": "warning",
                                    "passed": False,
                                    "entity_ids": [str(tr_a.get("id")), str(tr_b.get("id"))],
                                    "message": f"90-deg/acute bend between {tr_a.get('id')} and {tr_b.get('id')}",
                                })

    # 9. Split nets & floating GND islands across F.Cu/B.Cu/zones
    split_nets: Dict[str, int] = {}
    all_nets = sorted({str(p.get("net_id") or "").strip() for p in pad_list if str(p.get("net_id") or "").strip()})
    for net_id in all_nets:
        npads = [p for p in pad_list if str(p.get("net_id") or "") == net_id]
        if len(npads) < 2:
            continue
        ntraces = [t for t in trace_list if str(t.get("net_id") or "") == net_id]
        nvias = [v for v in via_list if str(v.get("net_id") or "") == net_id]
        nzones = [z for z in zone_list if str(z.get("net_id") or "") == net_id]
        nodes: List[Tuple[str, Dict[str, Any]]] = (
            [("pad", p) for p in npads]
            + [("trace", t) for t in ntraces]
            + [("via", v) for v in nvias]
            + [("zone", z) for z in nzones]
        )
        parent = list(range(len(nodes)))
        for idx_i in range(len(nodes)):
            for idx_j in range(idx_i + 1, len(nodes)):
                k1, d1 = nodes[idx_i]
                k2, d2 = nodes[idx_j]
                conn = False
                if {k1, k2} == {"pad", "zone"}:
                    pad_d, zone_d = (d1, d2) if k1 == "pad" else (d2, d1)
                    pl = str(pad_d.get("layer") or pad_d.get("layer_name") or "F.Cu")
                    zl = str(zone_d.get("layer") or zone_d.get("layer_name") or "F.Cu")
                    px, py = int(pad_d["x_nm"]), int(pad_d["y_nm"])
                    if _layers_overlap(pl, zl) and int(zone_d["min_x_nm"]) <= px <= int(zone_d["max_x_nm"]) and int(zone_d["min_y_nm"]) <= py <= int(zone_d["max_y_nm"]):
                        conn = True
                elif {k1, k2} == {"via", "zone"}:
                    via_d, zone_d = (d1, d2) if k1 == "via" else (d2, d1)
                    sl, el = str(via_d.get("start_layer") or "F.Cu"), str(via_d.get("end_layer") or "B.Cu")
                    zl = str(zone_d.get("layer") or zone_d.get("layer_name") or "F.Cu")
                    vx, vy = int(via_d["x_nm"]), int(via_d["y_nm"])
                    if (sl == zl or el == zl or "*" in sl) and int(zone_d["min_x_nm"]) <= vx <= int(zone_d["max_x_nm"]) and int(zone_d["min_y_nm"]) <= vy <= int(zone_d["max_y_nm"]):
                        conn = True
                elif _nodes_connected((k1, d1), (k2, d2), 50_000):
                    conn = True
                if conn:
                    _uf_union(parent, idx_i, idx_j)
        islands = len({_uf_find(parent, k) for k in range(len(npads))})
        if islands > 1:
            split_nets[net_id] = islands
            violations.append({
                "code": "VD-DRC-UNROUTED_NET",
                "severity": "error",
                "passed": False,
                "entity_ids": [net_id],
                "message": f"Net {net_id} split into {islands} disconnected copper islands",
            })

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "split_nets": split_nets,
    }


def check_sch_pcb_netlist_parity(
    *,
    sch_pin_nets: Dict[Tuple[str, str], str],
    pcb_pad_nets: Dict[Tuple[str, str], str],
) -> Dict[str, Any]:
    """Compare schematic pin->net map against PCB pad->net map for swaps/mismatches."""
    violations: List[Dict[str, Any]] = []
    for key in sorted(set(sch_pin_nets.keys()) | set(pcb_pad_nets.keys())):
        s_net = sch_pin_nets.get(key)
        p_net = pcb_pad_nets.get(key)
        if s_net != p_net:
            violations.append({
                "code": "SCH_PCB_NETLIST_MISMATCH",
                "severity": "error",
                "entity_ids": [f"{key[0]}.{key[1]}"],
                "message": f"Pin {key[0]}.{key[1]} mismatch: schematic={s_net!r} vs pcb={p_net!r}",
            })
    return {"passed": len(violations) == 0, "violations": violations}
