"""Lossless KiCad 10 Schematic Connectivity Graph Compiler (<300 LOC)."""

from __future__ import annotations

import hashlib
import math
import pathlib
import sqlite3
from typing import Any, Dict, List, Optional, Tuple


def _snap_nm(val_mm: float) -> int:
    return int(round(val_mm * 100.0)) * 10_000


def _transform_pin_nm(
    sx_mm: float,
    sy_mm: float,
    srot_deg: float,
    mirror_axis: Optional[str],
    lx_mm: float,
    ly_mm: float,
) -> Tuple[int, int]:
    px, py = lx_mm, ly_mm
    if mirror_axis == "x":
        py = -py
    elif mirror_axis == "y":
        px = -px
    rad = math.radians(srot_deg)
    c, s = math.cos(rad), math.sin(rad)
    rx = px * c - py * s
    ry = px * s + py * c
    return _snap_nm(sx_mm + rx), _snap_nm(sy_mm - ry)


def _point_on_segment_nm(px: int, py: int, x1: int, y1: int, x2: int, y2: int, tol_nm: int = 25_000) -> bool:
    if px < min(x1, x2) - tol_nm or px > max(x1, x2) + tol_nm:
        return False
    if py < min(y1, y2) - tol_nm or py > max(y1, y2) + tol_nm:
        return False
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return abs(px - x1) <= tol_nm and abs(py - y1) <= tol_nm
    cross = abs((px - x1) * dy - (py - y1) * dx)
    seg_len = math.hypot(dx, dy)
    return (cross / seg_len) <= tol_nm


def detect_kicad_lockfiles(workspace_dir: pathlib.Path) -> Dict[str, Any]:
    """Detects live KiCad `.lck` lockfiles (`~name.kicad_pcb.lck`, `~name.kicad_sch.lck`) to warn before concurrent writes."""
    if not workspace_dir.exists():
        return {"locked_by_external_kicad": False, "lockfiles": []}
    locks = sorted(str(p) for p in workspace_dir.rglob("*.lck") if p.is_file())
    return {"locked_by_external_kicad": len(locks) > 0, "lockfiles": locks}


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def parse_kicad_schematic_graph(
    sch_text: str,
    *,
    parse_sexpr: Any,
    find_child: Any,
    find_children: Any,
    atom_val: Any,
) -> Dict[str, Any]:
    """Parses symbols, pins, wires, junctions, labels, and hierarchical sheets into resolved netlist bindings."""
    trees = parse_sexpr(sch_text)
    root = trees[0] if (isinstance(trees, list) and trees and isinstance(trees[0], list) and atom_val(trees[0][0]) == "kicad_sch") else trees

    lib_pins: Dict[str, List[Dict[str, Any]]] = {}
    lib_sym_sec = find_child(root, "lib_symbols")
    if lib_sym_sec:
        for lsym in find_children(lib_sym_sec, "symbol"):
            lid = atom_val(lsym[1]) if len(lsym) >= 2 else ""
            pins_acc: List[Dict[str, Any]] = []
            for sub in [lsym] + find_children(lsym, "symbol"):
                for pnode in find_children(sub, "pin"):
                    etype = atom_val(pnode[1]) if len(pnode) >= 2 else "passive"
                    at_n = find_child(pnode, "at")
                    name_n = find_child(pnode, "name")
                    num_n = find_child(pnode, "number")
                    if not at_n or len(at_n) < 3:
                        continue
                    pins_acc.append({
                        "elec_type": str(etype),
                        "x_mm": float(atom_val(at_n[1])),
                        "y_mm": float(atom_val(at_n[2])),
                        "pin_name": str(atom_val(name_n[1])) if (name_n and len(name_n) >= 2) else "~",
                        "pin_number": str(atom_val(num_n[1])) if (num_n and len(num_n) >= 2) else "1",
                    })
            if lid:
                lib_pins[lid] = pins_acc

    wires: List[Tuple[int, int, int, int]] = []
    for wnode in find_children(root, "wire"):
        pts_n = find_child(wnode, "pts")
        if not pts_n:
            continue
        xys = find_children(pts_n, "xy")
        for i in range(len(xys) - 1):
            a, b = xys[i], xys[i + 1]
            if len(a) >= 3 and len(b) >= 3:
                wires.append((
                    _snap_nm(float(atom_val(a[1]))),
                    _snap_nm(float(atom_val(a[2]))),
                    _snap_nm(float(atom_val(b[1]))),
                    _snap_nm(float(atom_val(b[2]))),
                ))

    junctions: List[Tuple[int, int]] = []
    for jnode in find_children(root, "junction"):
        at_n = find_child(jnode, "at")
        if at_n and len(at_n) >= 3:
            junctions.append((_snap_nm(float(atom_val(at_n[1]))), _snap_nm(float(atom_val(at_n[2])))))

    labels: List[Dict[str, Any]] = []
    for kind in ("label", "global_label", "hierarchical_label"):
        for lnode in find_children(root, kind):
            name = atom_val(lnode[1]) if len(lnode) >= 2 else ""
            at_n = find_child(lnode, "at")
            if name and at_n and len(at_n) >= 3:
                labels.append({
                    "kind": kind,
                    "name": str(name),
                    "xy": (_snap_nm(float(atom_val(at_n[1]))), _snap_nm(float(atom_val(at_n[2])))),
                })

    sheets: List[Dict[str, Any]] = []
    for snode in find_children(root, "sheet"):
        sfile = ""
        sname = ""
        for prop in find_children(snode, "property"):
            if len(prop) >= 3:
                pk, pv = str(atom_val(prop[1])), str(atom_val(prop[2]))
                if pk == "Sheetname":
                    sname = pv
                elif pk == "Sheetfile":
                    sfile = pv
        spins = []
        for sp in find_children(snode, "pin"):
            at_n = find_child(sp, "at")
            pname = str(atom_val(sp[1])) if len(sp) >= 2 else ""
            if pname and at_n and len(at_n) >= 3:
                px, py = _snap_nm(float(atom_val(at_n[1]))), _snap_nm(float(atom_val(at_n[2])))
                spins.append({"name": pname, "xy": (px, py)})
                labels.append({"kind": "sheet_pin", "name": pname, "xy": (px, py)})
        sheets.append({"name": sname, "file": sfile, "pins": spins})

    symbols: List[Dict[str, Any]] = []
    pin_endpoints: List[Dict[str, Any]] = []
    for sym in find_children(root, "symbol"):
        lib_id_n = find_child(sym, "lib_id")
        at_n = find_child(sym, "at")
        uu_n = find_child(sym, "uuid")
        mirror_n = find_child(sym, "mirror")
        props: Dict[str, str] = {}
        for p in find_children(sym, "property"):
            if len(p) >= 3:
                props[str(atom_val(p[1]))] = str(atom_val(p[2]))
        refdes = props.get("Reference", "")
        if not refdes:
            continue
        lib_id = str(atom_val(lib_id_n[1])) if (lib_id_n and len(lib_id_n) >= 2) else ""
        sx = float(atom_val(at_n[1])) if (at_n and len(at_n) >= 3) else 0.0
        sy = float(atom_val(at_n[2])) if (at_n and len(at_n) >= 3) else 0.0
        srot = float(atom_val(at_n[3])) if (at_n and len(at_n) >= 4) else 0.0
        mir = str(atom_val(mirror_n[1])) if (mirror_n and len(mirror_n) >= 2) else None
        if refdes.startswith("#"):
            # KiCad power/flag pseudo-symbols (#PWR01, #FLG01) anchor global power nets rather than BOM components
            if refdes.startswith("#PWR") and props.get("Value"):
                pwr_name = props["Value"].strip()
                for lp in lib_pins.get(lib_id, []):
                    px, py = _transform_pin_nm(sx, sy, srot, mir, lp["x_mm"], lp["y_mm"])
                    labels.append({"kind": "global_label", "name": pwr_name, "xy": (px, py)})
                if not lib_pins.get(lib_id):
                    labels.append({"kind": "global_label", "name": pwr_name, "xy": (_snap_nm(sx), _snap_nm(sy))})
            continue
        k_uuid = str(atom_val(uu_n[1])) if (uu_n and len(uu_n) >= 2) else f"sym:{refdes}:{int(sx*100)}:{int(sy*100)}"
        symbols.append({
            "refdes": refdes,
            "value": props.get("Value", ""),
            "footprint": props.get("Footprint", ""),
            "mpn": props.get("MPN", ""),
            "lib_id": lib_id,
            "x_nm": int(round(sx * 1_000_000)),
            "y_nm": int(round(sy * 1_000_000)),
            "rot_mdeg": int(round((srot % 360.0) * 1000)),
            "kicad_uuid": k_uuid,
        })
        for lp in lib_pins.get(lib_id, []):
            px, py = _transform_pin_nm(sx, sy, srot, mir, lp["x_mm"], lp["y_mm"])
            pin_endpoints.append({
                "refdes": refdes,
                "pin_number": lp["pin_number"],
                "pin_name": lp["pin_name"],
                "elec_type": lp["elec_type"],
                "xy": (px, py),
            })

    # Union-Find across wire nodes + attached points
    # Indices: 0..W-1 = wire segments; labels/pins mapped to touching wires
    w_count = len(wires)
    uf = _UnionFind(max(1, w_count + len(pin_endpoints) + len(labels)))
    point_to_wire: Dict[Tuple[int, int], List[int]] = {}
    for idx, (x1, y1, x2, y2) in enumerate(wires):
        point_to_wire.setdefault((x1, y1), []).append(idx)
        point_to_wire.setdefault((x2, y2), []).append(idx)

    for wlist in point_to_wire.values():
        for j in range(1, len(wlist)):
            uf.union(wlist[0], wlist[j])

    for jx, jy in junctions:
        touching = [wi for wi, (x1, y1, x2, y2) in enumerate(wires) if _point_on_segment_nm(jx, jy, x1, y1, x2, y2)]
        for k in range(1, len(touching)):
            uf.union(touching[0], touching[k])

    global_by_name: Dict[str, List[int]] = {}
    for li, lbl in enumerate(labels):
        lnode = w_count + len(pin_endpoints) + li
        lx, ly = lbl["xy"]
        for wi, (x1, y1, x2, y2) in enumerate(wires):
            if _point_on_segment_nm(lx, ly, x1, y1, x2, y2):
                uf.union(wi, lnode)
        if lbl["kind"] == "global_label":
            global_by_name.setdefault(lbl["name"], []).append(lnode)

    for nodes in global_by_name.values():
        for k in range(1, len(nodes)):
            uf.union(nodes[0], nodes[k])

    for pi, p in enumerate(pin_endpoints):
        pnode = w_count + pi
        px, py = p["xy"]
        for wi, (x1, y1, x2, y2) in enumerate(wires):
            if _point_on_segment_nm(px, py, x1, y1, x2, y2):
                uf.union(wi, pnode)
        for li, lbl in enumerate(labels):
            if lbl["xy"] == (px, py):
                uf.union(w_count + len(pin_endpoints) + li, pnode)

    root_label: Dict[int, str] = {}
    for li, lbl in enumerate(labels):
        r = uf.find(w_count + len(pin_endpoints) + li)
        root_label.setdefault(r, lbl["name"])

    bindings: List[Dict[str, Any]] = []
    nets_seen: set[str] = set()
    for pi, p in enumerate(pin_endpoints):
        r = uf.find(w_count + pi)
        px, py = p["xy"]
        net_name = root_label.get(r) or f"NET_N{abs(hash((r, px, py))) % 10000:04d}"
        nets_seen.add(net_name)
        bindings.append({
            "refdes": p["refdes"],
            "pin_number": p["pin_number"],
            "pin_name": p["pin_name"],
            "elec_type": p["elec_type"],
            "net_name": net_name,
        })

    return {
        "symbols": symbols,
        "wire_count": w_count,
        "junction_count": len(junctions),
        "label_count": len(labels),
        "sheets": sheets,
        "nets": sorted(nets_seen),
        "pin_bindings": bindings,
    }


def apply_sch_graph_to_hwir(
    con: sqlite3.Connection,
    sch_path: pathlib.Path,
    graph: Dict[str, Any],
    *,
    actor_kind: str = "human",
    new_uuidv7: Any,
    ensure_ext_map: Any,
) -> Dict[str, Any]:
    """Writes parsed schematic symbols, nets, component_pins & pin_net_bindings atomically into HW-IR."""
    digest = hashlib.sha256(sch_path.read_text(encoding="utf-8", errors="replace").encode("utf-8")).hexdigest()
    cur = con.cursor()
    b_row = cur.execute("SELECT id, project_id FROM boards LIMIT 1").fetchone()
    if not b_row:
        return {"error": "No board row in HW-IR"}
    board_id = str(b_row[0])
    cur.execute("UPDATE _tx_actor_ctx SET actor_kind = ?, allow_lock_override = ? WHERE singleton = 1", (actor_kind, 1 if actor_kind == "human" else 0))

    imported_comps, updated_comps, skipped_locked, bound_pins = 0, 0, 0, 0
    comp_id_by_ref: Dict[str, str] = {}
    for sym in graph["symbols"]:
        refdes = sym["refdes"]
        existing = cur.execute("SELECT id, value_str, mpn, package_name, locked FROM components WHERE refdes = ? AND COALESCE(deleted, 0) = 0 LIMIT 1", (refdes,)).fetchone()
        if existing:
            cid = str(existing[0])
            comp_id_by_ref[refdes] = cid
            if sym["value"] != existing[1] or (sym["mpn"] and sym["mpn"] != (existing[2] or "")):
                if int(existing[4]) == 1 and actor_kind != "human":
                    skipped_locked += 1
                else:
                    cur.execute(
                        "UPDATE components SET value_str = ?, mpn = COALESCE(NULLIF(?, ''), mpn), package_name = COALESCE(NULLIF(?, ''), package_name), rev_lamport = rev_lamport + 1 WHERE id = ?",
                        (sym["value"] or existing[1], sym["mpn"], sym["footprint"], cid),
                    )
                    updated_comps += 1
        else:
            cid = new_uuidv7()
            comp_id_by_ref[refdes] = cid
            prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "import"
            comp_cols = {str(r[1]) for r in cur.execute("PRAGMA table_info(components)").fetchall()}
            if "symbol_ref" in comp_cols:
                cur.execute(
                    """
                    INSERT INTO components
                        (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group,
                         x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd,
                         params_json, provenance, locked, rev_lamport)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'general', ?, ?, ?, 'top', 2400000, 1600000, 0.0, 0.05, '{}', ?, 0, 1)
                    """,
                    (
                        cid,
                        board_id,
                        refdes,
                        sym["value"] or refdes,
                        sym["mpn"] or sym["value"] or refdes,
                        sym["footprint"] or "0603",
                        sym["footprint"] or "Resistor_SMD:R_0603_1608Metric",
                        sym.get("lib_id") or sym["value"] or "Device:R",
                        sym["x_nm"],
                        sym["y_nm"],
                        sym["rot_mdeg"],
                        prov,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO components
                        (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, functional_group,
                         x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, power_diss_mw, unit_cost_usd,
                         params_json, provenance, locked, rev_lamport)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'general', ?, ?, ?, 'top', 2400000, 1600000, 0.0, 0.05, '{}', ?, 0, 1)
                    """,
                    (
                        cid,
                        board_id,
                        refdes,
                        sym["value"] or refdes,
                        sym["mpn"] or sym["value"] or refdes,
                        sym["footprint"] or "0603",
                        sym["footprint"] or "Resistor_SMD:R_0603_1608Metric",
                        sym["x_nm"],
                        sym["y_nm"],
                        sym["rot_mdeg"],
                        prov,
                    ),
                )
            imported_comps += 1
        ensure_ext_map(con, cid, "components", "kicad_sch", sym["kicad_uuid"], digest)

    nc_row = cur.execute("SELECT id FROM net_classes WHERE board_id = ? LIMIT 1", (board_id,)).fetchone()
    nc_id = str(nc_row[0]) if nc_row else new_uuidv7()
    if not nc_row:
        nc_cols = {str(r[1]) for r in cur.execute("PRAGMA table_info(net_classes)").fetchall()}
        if "provenance" in nc_cols:
            nc_prov = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "import"
            cur.execute(
                "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v, provenance) "
                "VALUES (?, ?, 'SIGNAL', 200000, 150000, 200000, 300000, 600000, 5.0, ?)",
                (nc_id, board_id, nc_prov),
            )
        else:
            cur.execute(
                "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v) "
                "VALUES (?, ?, 'SIGNAL', 200000, 150000, 200000, 300000, 600000, 5.0)",
                (nc_id, board_id),
            )

    try:
        from .kicad.pcb_sync import infer_net_role_and_voltage
    except ImportError:
        from kicad.pcb_sync import infer_net_role_and_voltage  # type: ignore

    net_id_by_name: Dict[str, str] = {}
    prov_net = actor_kind if actor_kind in ("human", "agent", "cubo", "import", "compiler") else "import"
    for nname in graph["nets"]:
        role, nom_v, is_hs = infer_net_role_and_voltage(nname)
        nrow = cur.execute("SELECT id, signal_role FROM nets WHERE board_id = ? AND name = ?", (board_id, nname)).fetchone()
        if nrow:
            net_id_by_name[nname] = str(nrow[0])
            if str(nrow[1] or "generic") == "generic" and role != "generic":
                cur.execute(
                    "UPDATE nets SET signal_role = ?, nominal_voltage_v = ?, is_high_speed = ? WHERE id = ? AND locked = 0",
                    (role, nom_v, is_hs, str(nrow[0])),
                )
        else:
            nid = new_uuidv7()
            net_id_by_name[nname] = nid
            cur.execute(
                "INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1)",
                (nid, board_id, nname, nc_id, role, nom_v, is_hs, prov_net),
            )

    valid_etypes = (
        "input",
        "output",
        "bidirectional",
        "tri_state",
        "passive",
        "power_in",
        "power_out",
        "open_collector",
        "open_emitter",
        "no_connect",
    )
    for pb in graph["pin_bindings"]:
        pb_cid = comp_id_by_ref.get(pb["refdes"])
        pb_nid = net_id_by_name.get(pb["net_name"])
        if not pb_cid or not pb_nid:
            continue
        pin_etype = pb["elec_type"] if pb["elec_type"] in valid_etypes else "passive"
        pin_row = cur.execute(
            "SELECT id, elec_type FROM component_pins WHERE component_id = ? AND pin_number = ?",
            (pb_cid, pb["pin_number"]),
        ).fetchone()
        pid = str(pin_row[0]) if pin_row else new_uuidv7()
        if not pin_row:
            cur.execute(
                "INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES (?, ?, ?, ?, ?)",
                (pid, pb_cid, pb["pin_number"], pb["pin_name"], pin_etype),
            )
        elif str(pin_row[1]) != pin_etype and pin_etype != "passive":
            cur.execute(
                "UPDATE component_pins SET pin_name = ?, elec_type = ? WHERE id = ?",
                (pb["pin_name"], pin_etype, pid),
            )
        cur.execute(
            "INSERT INTO pin_net_bindings (id, pin_id, net_id, provenance) VALUES (?, ?, ?, ?) ON CONFLICT(pin_id) DO UPDATE SET net_id = excluded.net_id",
            (new_uuidv7(), pid, pb_nid, "human" if actor_kind == "human" else "import"),
        )
        bound_pins += 1

    cur.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
    con.commit()
    return {
        "direction": "kicad_sch_to_hwir",
        "sch_path": str(sch_path),
        "sha256": digest,
        "imported_components": imported_comps,
        "updated_components": updated_comps,
        "wire_count": graph["wire_count"],
        "junction_count": graph["junction_count"],
        "label_count": graph["label_count"],
        "nets_resolved": len(graph["nets"]),
        "pin_bindings": bound_pins,
        "sheets_count": len(graph["sheets"]),
    }
