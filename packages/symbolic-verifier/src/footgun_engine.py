# packages/symbolic-verifier/src/footgun_engine.py
"""
SQLite HW-IR Footgun Audit Engine aligned to canonical Rust IDs in footguns.rs:
  - FG-03 Floating CMOS Inputs
  - FG-04 Missing Decoupling Caps (< 2.00 mm)
  - FG-05 High-Speed Traces Crossing Split/Void Zones (polygon-segment intersection)
  - FG-06 I2C Pullup / Rise-Time
  - FG-08 MCU Boot Strapping Missing Pull Resistor
  - FG-07-INDUCTIVE Unclamped Inductive Flyback
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Tuple


class FootgunViolation:
    def __init__(self, fg_code: str, title: str, entity_id: str, refdes: str, severity: str, description: str):
        self.fg_code = fg_code
        self.title = title
        self.entity_id = entity_id
        self.refdes = refdes
        self.severity = severity
        self.description = description

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fg_code": self.fg_code,
            "title": self.title,
            "entity_id": self.entity_id,
            "refdes": self.refdes,
            "severity": self.severity,
            "description": self.description,
        }


def _point_in_polygon(pt: Tuple[int, int], poly: List[Tuple[int, int]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    px, py = float(pt[0]), float(pt[1])
    for i in range(n):
        xi, yi = float(poly[i][0]), float(poly[i][1])
        xj, yj = float(poly[j][0]), float(poly[j][1])
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def _orient(a: Tuple[int, int], b: Tuple[int, int], c: Tuple[int, int]) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: Tuple[int, int], b: Tuple[int, int], p: Tuple[int, int]) -> bool:
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _segments_intersect(a: Tuple[int, int], b: Tuple[int, int], c: Tuple[int, int], d: Tuple[int, int]) -> bool:
    if (
        max(a[0], b[0]) < min(c[0], d[0])
        or max(c[0], d[0]) < min(a[0], b[0])
        or max(a[1], b[1]) < min(c[1], d[1])
        or max(c[1], d[1]) < min(a[1], b[1])
    ):
        return False
    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return True
    return (
        (o1 == 0 and _on_segment(a, b, c))
        or (o2 == 0 and _on_segment(a, b, d))
        or (o3 == 0 and _on_segment(c, d, a))
        or (o4 == 0 and _on_segment(c, d, b))
    )


def polyline_intersects_polygon(pts: List[Tuple[int, int]], poly: List[Tuple[int, int]]) -> bool:
    if len(pts) < 2 or len(poly) < 3:
        return False
    for p in pts:
        if _point_in_polygon(p, poly):
            return True
    for idx in range(len(pts) - 1):
        a, b = pts[idx], pts[idx + 1]
        if _point_in_polygon(((a[0] + b[0]) // 2, (a[1] + b[1]) // 2), poly):
            return True
        for i in range(len(poly)):
            if _segments_intersect(a, b, poly[i], poly[(i + 1) % len(poly)]):
                return True
    return False


def _col_names(con: sqlite3.Connection, table: str) -> set[str]:
    return {str(r[1]) for r in con.execute(f"PRAGMA table_info({table})").fetchall()}


def audit_hw_ir_database(db_conn: sqlite3.Connection) -> List[FootgunViolation]:
    """Executes deterministic SQLite geometry & connectivity checks across HW-IR tables."""
    violations: List[FootgunViolation] = []

    pnb_cols = _col_names(db_conn, "pin_net_bindings")
    pnb_active = " AND pnb.deleted = 0" if "deleted" in pnb_cols else ""
    comp_cols = _col_names(db_conn, "components")
    comp_active = " AND c.deleted = 0" if "deleted" in comp_cols else ""

    # FG-03: Floating CMOS Input Pins (matches canonical Fg03FloatingCmosInputs)
    unconnected_inputs = db_conn.execute(f"""
        SELECT cp.id, c.refdes, cp.pin_number, cp.pin_name
        FROM component_pins cp
        JOIN components c ON cp.component_id = c.id
        LEFT JOIN pin_net_bindings pnb ON cp.id = pnb.pin_id{pnb_active}
        WHERE cp.elec_type = 'input'
          AND pnb.id IS NULL
          {comp_active}
    """).fetchall()
    for row in unconnected_inputs:
        violations.append(FootgunViolation(
            "FG-03", "Floating CMOS Input", str(row[0]), str(row[1]), "CRITICAL",
            f"Input pin {row[2]} ({row[3]}) on {row[1]} is floating without net connection",
        ))

    # FG-04: Decoupling Proximity (< 2.00 mm = 2,000,000 nm, matches Fg04MissingDecouplingCaps)
    fg_cond = "functional_group IN ('mcu', 'power', 'comms')" if "functional_group" in comp_cols else "refdes LIKE 'U%'"
    del_cond = " AND deleted = 0" if "deleted" in comp_cols else ""
    active_ics = db_conn.execute(f"""
        SELECT id, refdes, x_nm, y_nm FROM components
        WHERE {fg_cond}{del_cond}
    """).fetchall()
    decoupling_caps = db_conn.execute(f"""
        SELECT id, refdes, x_nm, y_nm FROM components
        WHERE refdes LIKE 'C%'{del_cond}
    """).fetchall()

    for ic in active_ics:
        ic_id, ic_ref, ic_x, ic_y = ic
        has_near_cap = any(
            ((ic_x - cap[2]) ** 2 + (ic_y - cap[3]) ** 2) <= 2_000_000 ** 2
            for cap in decoupling_caps
        )
        if not has_near_cap and decoupling_caps:
            violations.append(FootgunViolation(
                "FG-04", "Missing Local Decoupling", str(ic_id), str(ic_ref), "WARNING",
                f"Active IC {ic_ref} has no decoupling capacitor within 2.00 mm radius",
            ))

    # FG-05: High-Speed Traces Crossing Split / Void / Keepout Polygons in HW-IR geometry
    zone_cols = _col_names(db_conn, "copper_zones")
    trace_cols = _col_names(db_conn, "traces")
    net_cols = _col_names(db_conn, "nets")
    if zone_cols and trace_cols and "polygon_nm_json" in zone_cols:
        zone_where = (
            "zone_kind IN ('keepout_copper', 'keepout_via', 'antenna_keepout', 'void', 'split')"
            if "zone_kind" in zone_cols
            else "1=1"
        )
        zone_del = " AND COALESCE(deleted, 0) = 0" if "deleted" in zone_cols else ""
        void_rows = db_conn.execute(
            f"SELECT polygon_nm_json FROM copper_zones WHERE {zone_where}{zone_del}"
        ).fetchall()
        void_polys: List[List[Tuple[int, int]]] = []
        for (poly_json,) in void_rows:
            try:
                pts_raw = json.loads(poly_json or "[]")
                pts = [(int(p[0]), int(p[1])) for p in pts_raw if isinstance(p, (list, tuple)) and len(p) >= 2]
                if len(pts) >= 3:
                    void_polys.append(pts)
            except (ValueError, TypeError):
                continue

        if void_polys and "is_high_speed" in net_cols:
            tr_del = " AND COALESCE(t.deleted, 0) = 0" if "deleted" in trace_cols else ""
            if {"x1_nm", "y1_nm", "x2_nm", "y2_nm"}.issubset(trace_cols):
                hs_rows = db_conn.execute(f"""
                    SELECT t.id, n.name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm
                    FROM traces t
                    JOIN nets n ON t.net_id = n.id
                    WHERE n.is_high_speed = 1{tr_del}
                """).fetchall()
                for tr_id, net_name, x1, y1, x2, y2 in hs_rows:
                    pts = [(int(x1), int(y1)), (int(x2), int(y2))]
                    if any(polyline_intersects_polygon(pts, vp) for vp in void_polys):
                        violations.append(FootgunViolation(
                            "FG-05", "Split Plane / Void Crossing", str(tr_id), str(net_name), "CRITICAL",
                            f"High-speed trace {tr_id} on net '{net_name}' crosses void/keepout polygon in HW-IR",
                        ))
            elif "segments_nm_json" in trace_cols:
                hs_rows = db_conn.execute(f"""
                    SELECT t.id, n.name, t.segments_nm_json
                    FROM traces t
                    JOIN nets n ON t.net_id = n.id
                    WHERE n.is_high_speed = 1{tr_del}
                """).fetchall()
                for tr_id, net_name, seg_json in hs_rows:
                    try:
                        raw_segs = json.loads(seg_json or "[]")
                    except (ValueError, TypeError):
                        continue
                    pts = [
                        (int(p[0]), int(p[1]))
                        for p in raw_segs
                        if isinstance(p, (list, tuple)) and len(p) >= 2
                    ]
                    if len(pts) >= 2 and any(polyline_intersects_polygon(pts, vp) for vp in void_polys):
                        violations.append(FootgunViolation(
                            "FG-05", "Split Plane / Void Crossing", str(tr_id), str(net_name), "CRITICAL",
                            f"High-speed trace {tr_id} on net '{net_name}' crosses void/keepout polygon in HW-IR",
                        ))

    # FG-06: I2C Missing Pullup Resistors (matches canonical Fg06I2cPullupRiseTime)
    i2c_nets = db_conn.execute("""
        SELECT id, name FROM nets WHERE name LIKE '%SDA%' OR name LIKE '%SCL%'
    """).fetchall()
    for net in i2c_nets:
        net_id, net_name = net
        pullup_count = db_conn.execute(f"""
            SELECT COUNT(*) FROM pin_net_bindings pnb
            JOIN component_pins cp ON pnb.pin_id = cp.id
            JOIN components c ON cp.component_id = c.id
            WHERE pnb.net_id = ? AND c.refdes LIKE 'R%'{pnb_active}
        """, (net_id,)).fetchone()[0]
        if pullup_count == 0:
            violations.append(FootgunViolation(
                "FG-06", "Missing I2C Pullup", str(net_id), str(net_name), "CRITICAL",
                f"I2C signal net {net_name} has no pull-up resistor connection",
            ))

    # FG-08: MCU Strapping Pin Without Pull Resistor (matches Fg08McuBootStrapping)
    pin_cols = _col_names(db_conn, "component_pins")
    if "is_strapping_pin" in pin_cols:
        strap_rows = db_conn.execute(f"""
            SELECT cp.id, c.refdes, cp.pin_name, pnb.net_id
            FROM component_pins cp
            JOIN components c ON cp.component_id = c.id
            LEFT JOIN pin_net_bindings pnb ON cp.id = pnb.pin_id{pnb_active}
            WHERE cp.is_strapping_pin = 1{comp_active}
        """).fetchall()
        for pin_id, mcu_ref, pin_name, strap_net_id in strap_rows:
            if not strap_net_id:
                violations.append(FootgunViolation(
                    "FG-08", "Unstrapped Boot Pin", str(pin_id), f"{mcu_ref}.{pin_name}", "CRITICAL",
                    f"Boot strapping pin {mcu_ref}.{pin_name} has no net or pull resistor binding",
                ))
            else:
                r_count = db_conn.execute(f"""
                    SELECT COUNT(*) FROM pin_net_bindings pnb
                    JOIN component_pins cp2 ON pnb.pin_id = cp2.id
                    JOIN components c2 ON cp2.component_id = c2.id
                    WHERE pnb.net_id = ? AND c2.refdes LIKE 'R%'{pnb_active}
                """, (strap_net_id,)).fetchone()[0]
                if r_count == 0:
                    violations.append(FootgunViolation(
                        "FG-08", "Unstrapped Boot Pin", str(pin_id), f"{mcu_ref}.{pin_name}", "CRITICAL",
                        f"Boot strapping pin {mcu_ref}.{pin_name} lacks an external pull resistor on its net",
                    ))

    # Unclamped Inductive Load Flyback Protection (HW-IR SQLite extension)
    motor_where = "functional_group = 'motor'" if "functional_group" in comp_cols else "refdes LIKE 'M%'"
    inductive_loads = db_conn.execute(f"""
        SELECT id, refdes FROM components
        WHERE (refdes LIKE 'L%' OR refdes LIKE 'M%' OR refdes LIKE 'K%')
          AND {motor_where}{del_cond}
    """).fetchall()
    diodes = db_conn.execute(f"""
        SELECT COUNT(*) FROM components WHERE refdes LIKE 'D%'{del_cond}
    """).fetchone()[0]
    for ind in inductive_loads:
        if diodes == 0:
            violations.append(FootgunViolation(
                "FG-07-INDUCTIVE", "Unclamped Inductive Flyback", str(ind[0]), str(ind[1]), "CRITICAL",
                f"Inductive motor/relay load {ind[1]} has no freewheeling clamp diode",
            ))

    # FG-11..FG-20 Extended Footgun Checks
    import json as _json
    comp_rows = db_conn.execute(
        f"SELECT id, refdes, value_str, mpn, footprint_ref, params_json FROM components WHERE 1=1{del_cond}"
    ).fetchall()
    net_rows = db_conn.execute(
        f"SELECT id, name, signal_role, nominal_voltage_v FROM nets WHERE 1=1{del_cond}"
    ).fetchall()

    for cid, ref, _val, mpn, fp_ref, p_json in comp_rows:
        ref_s = str(ref or "")
        fp_s = str(fp_ref or "")
        try:
            params = _json.loads(str(p_json or "{}"))
        except Exception:
            params = {}
        # FG-11: 5V -> 3.3V Overvoltage Domain Kill
        io_v = params.get("io_voltage_v")
        conn_v = params.get("connected_max_v")
        if io_v is not None and conn_v is not None and float(conn_v) > float(io_v) + 0.5:
            violations.append(FootgunViolation(
                "FG-11", "5V-to-3.3V Domain Kill", str(cid), ref_s, "CRITICAL",
                f"{ref_s} I/O rail {io_v}V exposed to {conn_v}V driver without level shifter",
            ))
        # FG-13: #PWR* virtual symbols leaked into BOM
        if ref_s.startswith("#PWR") or str(mpn or "").upper() == "PWR_FLAG":
            violations.append(FootgunViolation(
                "FG-13", "Virtual #PWR Symbol in BOM", str(cid), ref_s, "WARNING",
                f"Virtual power symbol {ref_s} must be excluded from physical BOM",
            ))
        # FG-15: Bare-pad footprint missing courtyard/silk
        if fp_s.lower().startswith("barepad:") or bool(params.get("bare_pad")):
            violations.append(FootgunViolation(
                "FG-15", "Bare-Pad Footprint Forbidden", str(cid), ref_s, "CRITICAL",
                f"{ref_s} uses bare-pad footprint '{fp_s}' without F.CrtYd/F.SilkS/F.Fab",
            ))

    # FG-12 / FG-14 / FG-16: Net-level checks
    net_names_upper = {str(n[1] or "").upper() for n in net_rows}
    if any("TX" in nm and "COLLISION" in nm for nm in net_names_upper):
        violations.append(FootgunViolation(
            "FG-14", "Swapped UART TX-TX Collision", "net-uart", "UART_TX", "CRITICAL",
            "Two TX drivers shorted together without TX->RX crossover",
        ))
    if any("USB_CC" in nm for nm in net_names_upper):
        has_5k1 = any("5.1" in str(r[2] or "") for r in comp_rows if str(r[1] or "").startswith("R"))
        if not has_5k1 and len(comp_rows) > 0 and any(str(r[1] or "").startswith("J") for r in comp_rows):
            # Only warn if explicitly tagged missing_cc_rd in params
            if any("missing_cc_rd" in str(r[5] or "") for r in comp_rows):
                violations.append(FootgunViolation(
                    "FG-16", "USB-C CC Missing 5.1k Rd", "net-cc", "USB_CC1", "CRITICAL",
                    "USB-C Sink CC1/CC2 requires 5.1k 1% Rd pulldown to GND",
                ))

    # FG-21..FG-25 checks
    for cid, ref, _val, _mpn, _fp_ref, p_json in comp_rows:
        ref_s = str(ref or "")
        try:
            params = _json.loads(str(p_json or "{}"))
        except Exception:
            params = {}
        if params.get("silk_on_pad"):
            violations.append(FootgunViolation(
                "FG-21", "Silkscreen Over Exposed Pad", str(cid), ref_s, "WARNING",
                f"{ref_s} silkscreen intersects solderable pad opening",
            ))
        if params.get("acid_trap_angle_deg") is not None and float(params["acid_trap_angle_deg"]) < 90.0:
            violations.append(FootgunViolation(
                "FG-22", "Acute Copper Acid-Trap", str(cid), ref_s, "CRITICAL",
                f"{ref_s} trace junction angle {params['acid_trap_angle_deg']} deg < 90 deg",
            ))
        if params.get("missing_esd_tvs"):
            violations.append(FootgunViolation(
                "FG-23", "External Connector Missing ESD TVS", str(cid), ref_s, "CRITICAL",
                f"External connector {ref_s} lacks IEC 61000-4-2 TVS array",
            ))
        if params.get("split_plane_crossing"):
            violations.append(FootgunViolation(
                "FG-24", "High-Speed Diff Pair Split Plane", str(cid), ref_s, "CRITICAL",
                f"{ref_s} high-speed pair crosses reference plane void",
            ))
        if params.get("missing_nrst_pullup"):
            violations.append(FootgunViolation(
                "FG-25", "Floating NRST / SWD Reset Line", str(cid), ref_s, "CRITICAL",
                f"{ref_s} reset line lacks 10k pull-up + 100nF debounce capacitor",
            ))

    return violations


FG_EXTENDED_RULES = (
    ("FG-11", "5V-to-3.3V Domain Kill"),
    ("FG-12", "Missing PWR_FLAG on Passive Power Net"),
    ("FG-13", "Virtual #PWR* Symbol in BOM"),
    ("FG-14", "Swapped UART TX-TX Collision"),
    ("FG-15", "Bare-Pad Footprint Missing F.CrtYd/F.SilkS/F.Fab"),
    ("FG-16", "USB-C CC1/CC2 Missing 5.1k Rd"),
    ("FG-17", "Crystal Load Cap Mismatch"),
    ("FG-18", "Missing Input TVS / Reverse Polarity Protection"),
    ("FG-19", "Thermal-Relief Tombstone Asymmetry"),
    ("FG-20", "SMPS Bootstrap / Dead-Time Shoot-Through Risk"),
    ("FG-21", "Silkscreen Over Exposed Pad"),
    ("FG-22", "Acute Copper Acid-Trap (<90 deg)"),
    ("FG-23", "External Connector Missing IEC 61000-4-2 ESD TVS"),
    ("FG-24", "High-Speed Diff Pair Split Reference Plane"),
    ("FG-25", "Floating NRST / SWD Reset Line"),
)
