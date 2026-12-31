"""KiCad PCB geometry extraction, pad world-transform, and net role/voltage inference."""

from __future__ import annotations

import json
import math
import re
import sqlite3

from .cst_store import deg_to_mdeg, mm_to_nm, new_uuidv7
from .sexpr import _atom_or_str_val, _find_child, _find_children


def infer_net_role_and_voltage(net_name: str) -> tuple[str, float, int]:
    """Infer HW-IR (signal_role, nominal_voltage_v, is_high_speed) matching 001_init.sql CHECK."""
    up = (net_name or "").strip().upper()
    if not up or up.startswith("NET_") or up.startswith("UNCONNECTED"):
        return ("generic", 0.0, 0)
    if any(tok in up for tok in ("GND", "AGND", "DGND", "PGND", "VSS")):
        return ("gnd_ref", 0.0, 0)
    if any(tok in up for tok in ("SW_NODE", "BUCK_SW", "_SW", "PHASE")) or up == "SW":
        return ("switch_node", 12.0, 1)
    if any(tok in up for tok in ("BOOT", "BST")):
        return ("bootstrap", 12.0, 0)
    if any(tok in up for tok in ("D+", "DP", "TX+", "RX+", "CANH", "_P")) or up.endswith("+"):
        return ("diff_pos", 3.3, 1)
    if any(tok in up for tok in ("D-", "DM", "TX-", "RX-", "CANL", "_N")) or up.endswith("-"):
        return ("diff_neg", 3.3, 1)
    if any(tok in up for tok in ("CLK", "XTAL", "HSE", "LSE")):
        return ("clock", 3.3, 1)
    if any(tok in up for tok in ("MOSI", "MISO", "SCK", "SPI_")):
        return ("spi", 3.3, 1)
    if "SDA" in up:
        return ("i2c_sda", 3.3, 0)
    if "SCL" in up:
        return ("i2c_scl", 3.3, 0)
    if "UART_TX" in up or up.endswith("_TX"):
        return ("uart_tx", 3.3, 0)
    if "UART_RX" in up or up.endswith("_RX"):
        return ("uart_rx", 3.3, 0)
    if "RF_" in up or "ANT" in up:
        return ("rf_50", 0.0, 1)
    if "RST" in up or "RESET" in up or "NRST" in up:
        return ("reset", 3.3, 0)
    if any(tok in up for tok in ("FB", "VREF", "SENSE", "AIN", "ADC")):
        return ("analog_low_noise", 0.8, 0)
    m_v = re.search(r"(\d+)[Vv](\d+)", up)
    if m_v:
        return ("power_rail", float(f"{m_v.group(1)}.{m_v.group(2)}"), 0)
    m_int = re.search(r"(?:^|[+_])(\d{1,3})V(?:$|[_A-Z])", up)
    if m_int:
        return ("power_rail", float(m_int.group(1)), 0)
    if any(tok in up for tok in ("VBUS", "VCC", "VDD", "VIN", "VOUT", "VBAT", "VSYS", "PWR")):
        return ("power_rail", 5.0, 0)
    return ("generic", 0.0, 0)


def extract_edge_cuts_polygon_nm(root: list) -> list[list[int]] | None:
    """Extract board Edge.Cuts closed polygon from gr_rect, gr_poly, gr_circle, or gr_line."""
    for gr in _find_children(root, "gr_rect"):
        ly = _find_child(gr, "layer")
        if ly and len(ly) >= 2 and _atom_or_str_val(ly[1]) == "Edge.Cuts":
            st = _find_child(gr, "start")
            en = _find_child(gr, "end")
            if st and en and len(st) >= 3 and len(en) >= 3:
                x1, y1 = mm_to_nm(_atom_or_str_val(st[1])), mm_to_nm(_atom_or_str_val(st[2]))
                x2, y2 = mm_to_nm(_atom_or_str_val(en[1])), mm_to_nm(_atom_or_str_val(en[2]))
                return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    for gp in _find_children(root, "gr_poly"):
        ly = _find_child(gp, "layer")
        pts_n = _find_child(gp, "pts")
        if ly and len(ly) >= 2 and _atom_or_str_val(ly[1]) == "Edge.Cuts" and pts_n:
            pts = [
                [mm_to_nm(_atom_or_str_val(xy[1])), mm_to_nm(_atom_or_str_val(xy[2]))]
                for xy in _find_children(pts_n, "xy")
                if len(xy) >= 3
            ]
            if len(pts) >= 3:
                return pts
    for gc in _find_children(root, "gr_circle"):
        ly = _find_child(gc, "layer")
        if ly and len(ly) >= 2 and _atom_or_str_val(ly[1]) == "Edge.Cuts":
            ct = _find_child(gc, "center")
            en = _find_child(gc, "end")
            if ct and en and len(ct) >= 3 and len(en) >= 3:
                cx, cy = mm_to_nm(_atom_or_str_val(ct[1])), mm_to_nm(_atom_or_str_val(ct[2]))
                ex, ey = mm_to_nm(_atom_or_str_val(en[1])), mm_to_nm(_atom_or_str_val(en[2]))
                r = int(round(math.hypot(ex - cx, ey - cy)))
                return [[cx - r, cy - r], [cx + r, cy - r], [cx + r, cy + r], [cx - r, cy + r]]
    edge_pts: list[tuple[int, int]] = []
    for gl in _find_children(root, "gr_line"):
        ly = _find_child(gl, "layer")
        if ly and len(ly) >= 2 and _atom_or_str_val(ly[1]) == "Edge.Cuts":
            st = _find_child(gl, "start")
            en = _find_child(gl, "end")
            if st and en and len(st) >= 3 and len(en) >= 3:
                edge_pts.append((mm_to_nm(_atom_or_str_val(st[1])), mm_to_nm(_atom_or_str_val(st[2]))))
                edge_pts.append((mm_to_nm(_atom_or_str_val(en[1])), mm_to_nm(_atom_or_str_val(en[2]))))
    if edge_pts:
        xs = [p[0] for p in edge_pts]
        ys = [p[1] for p in edge_pts]
        if max(xs) > min(xs) and max(ys) > min(ys):
            return [[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]]
    return None


def extract_courtyard_nm(fp_node: list) -> tuple[int, int] | None:
    """Extract courtyard width/height in nm from fp_circle, fp_rect, fp_line, fp_poly on *.CrtYd."""
    xs: list[int] = []
    ys: list[int] = []
    for tag in ("fp_rect", "fp_line"):
        for node in _find_children(fp_node, tag):
            ly = _find_child(node, "layer")
            if ly and len(ly) >= 2 and "CrtYd" in _atom_or_str_val(ly[1]):
                st = _find_child(node, "start")
                en = _find_child(node, "end")
                if st and en and len(st) >= 3 and len(en) >= 3:
                    xs.extend([mm_to_nm(_atom_or_str_val(st[1])), mm_to_nm(_atom_or_str_val(en[1]))])
                    ys.extend([mm_to_nm(_atom_or_str_val(st[2])), mm_to_nm(_atom_or_str_val(en[2]))])
    for fc in _find_children(fp_node, "fp_circle"):
        ly = _find_child(fc, "layer")
        if ly and len(ly) >= 2 and "CrtYd" in _atom_or_str_val(ly[1]):
            ct = _find_child(fc, "center")
            en = _find_child(fc, "end")
            if ct and en and len(ct) >= 3 and len(en) >= 3:
                cx, cy = mm_to_nm(_atom_or_str_val(ct[1])), mm_to_nm(_atom_or_str_val(ct[2]))
                ex, ey = mm_to_nm(_atom_or_str_val(en[1])), mm_to_nm(_atom_or_str_val(en[2]))
                r = int(round(math.hypot(ex - cx, ey - cy)))
                xs.extend([cx - r, cx + r])
                ys.extend([cy - r, cy + r])
    for fp_poly in _find_children(fp_node, "fp_poly"):
        ly = _find_child(fp_poly, "layer")
        pts_n = _find_child(fp_poly, "pts")
        if ly and len(ly) >= 2 and "CrtYd" in _atom_or_str_val(ly[1]) and pts_n:
            for xy in _find_children(pts_n, "xy"):
                if len(xy) >= 3:
                    xs.append(mm_to_nm(_atom_or_str_val(xy[1])))
                    ys.append(mm_to_nm(_atom_or_str_val(xy[2])))
    if xs and ys:
        return max(100_000, max(xs) - min(xs)), max(100_000, max(ys) - min(ys))
    return None


def sync_footprint_pads_to_hwir(
    cur: sqlite3.Cursor,
    *,
    fp_node: list,
    component_id: str,
    comp_x_nm: int,
    comp_y_nm: int,
    comp_rot_mdeg: int,
    comp_side: str,
    kicad_nets: dict[int, str],
) -> None:
    """Transform footprint-local pads into world i64 nm and persist in `component_pads`."""
    has_pads_tbl = bool(
        cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='component_pads'").fetchone()
    )
    if not has_pads_tbl:
        return
    cur.execute("DELETE FROM component_pads WHERE component_id = ?", (component_id,))
    rad = math.radians(comp_rot_mdeg / 1000.0)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    for pad in _find_children(fp_node, "pad"):
        if len(pad) < 4:
            continue
        pad_num = _atom_or_str_val(pad[1])
        pad_type = _atom_or_str_val(pad[2])
        pad_shape = _atom_or_str_val(pad[3])
        at_n = _find_child(pad, "at")
        lx_nm = mm_to_nm(_atom_or_str_val(at_n[1])) if (at_n and len(at_n) >= 3) else 0
        ly_nm = mm_to_nm(_atom_or_str_val(at_n[2])) if (at_n and len(at_n) >= 3) else 0
        if comp_side == "bottom":
            lx_nm = -lx_nm
        lrot_mdeg = deg_to_mdeg(float(_atom_or_str_val(at_n[3]))) if (at_n and len(at_n) >= 4) else comp_rot_mdeg
        wx_nm = comp_x_nm + int(round(lx_nm * cos_a + ly_nm * sin_a))
        wy_nm = comp_y_nm + int(round(-lx_nm * sin_a + ly_nm * cos_a))
        sz_n = _find_child(pad, "size")
        sx_nm = mm_to_nm(_atom_or_str_val(sz_n[1])) if (sz_n and len(sz_n) >= 3) else 500_000
        sy_nm = mm_to_nm(_atom_or_str_val(sz_n[2])) if (sz_n and len(sz_n) >= 3) else sx_nm
        dr_n = _find_child(pad, "drill")
        drill_nm = mm_to_nm(_atom_or_str_val(dr_n[1])) if (dr_n and len(dr_n) >= 2 and _atom_or_str_val(dr_n[1]) != "oval") else (
            mm_to_nm(_atom_or_str_val(dr_n[2])) if (dr_n and len(dr_n) >= 3) else 0
        )
        ly_n = _find_child(pad, "layers")
        layers = [_atom_or_str_val(x) for x in ly_n[1:]] if ly_n else ["F.Cu"]
        nt_n = _find_child(pad, "net")
        net_id = None
        if nt_n and len(nt_n) >= 2 and _atom_or_str_val(nt_n[1]).lstrip("-").isdigit():
            net_id = kicad_nets.get(int(_atom_or_str_val(nt_n[1])))
        cur.execute(
            """
            INSERT INTO component_pads (
                id, component_id, pad_number, net_id, x_nm, y_nm,
                size_x_nm, size_y_nm, rot_mdeg, drill_nm, pad_type, pad_shape, layers_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_uuidv7(),
                component_id,
                pad_num,
                net_id,
                wx_nm,
                wy_nm,
                sx_nm,
                sy_nm,
                lrot_mdeg % 360_000,
                drill_nm,
                pad_type,
                pad_shape,
                json.dumps(layers),
            ),
        )
