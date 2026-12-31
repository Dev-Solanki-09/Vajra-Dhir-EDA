"""Bidirectional HW-IR <-> .kicad_pcb S-expression sync."""
from __future__ import annotations
import json
import pathlib
import sqlite3
import uuid
from typing import Any
from .cst_store import (
    EchoSuppressionRing, _ensure_external_mapping, _extract_fp_ref_and_val,
    _guard_no_pcbnew, _load_cst_passthrough, _set_fp_at_and_lock,
    _store_cst_passthrough, _table_columns, deg_to_mdeg, ensure_external_id_map,
    mdeg_to_deg_str, mm_to_nm, new_uuidv7, nm_to_mm_str, sha256_text, write_text_atomic,
)
from .geometry_extract import (
    extract_courtyard_nm as _extract_courtyard_nm,
    extract_edge_cuts_polygon_nm as _extract_edge_cuts_polygon_nm,
    infer_net_role_and_voltage,
    sync_footprint_pads_to_hwir as _sync_footprint_pads_to_hwir,
)
from .sexpr import (
    SAtom, SStr, _atom_or_str_val, _find_child, _find_children, _head_tag, format_sexpr, parse_sexpr,
)


def _is_valid_uuidv7(raw: str) -> bool:
    try:
        return uuid.UUID(str(raw)).version == 7
    except (ValueError, TypeError, AttributeError):
        return False

def sync_hwir_to_kicad_pcb(
    con: sqlite3.Connection,
    pcb_path: pathlib.Path,
    echo_ring: EchoSuppressionRing | None = None,
) -> dict[str, Any]:
    """
    Channel A: Patch an existing `.kicad_pcb` (or create one if missing) from HW-IR SQLite
    while preserving 100% of external_id_map UUID bindings and exact i64 nm coordinates.
    """
    _guard_no_pcbnew()
    ensure_external_id_map(con)
    pcb_path = pathlib.Path(pcb_path)
    cur = con.cursor()
    b_cols = {str(r[1]) for r in cur.execute("PRAGMA table_info(boards)").fetchall()}
    if "width_nm" in b_cols and "height_nm" in b_cols:
        board = cur.execute(
            "SELECT id, width_nm, height_nm, thickness_nm FROM boards LIMIT 1"
        ).fetchone()
        if not board:
            raise ValueError("No board found in HW-IR database")
        board_id, board_w_nm, board_h_nm, board_t_nm = str(board[0]), int(board[1]), int(board[2]), int(board[3])
    else:
        board = cur.execute(
            "SELECT id, outline_polygon_nm, thickness_nm FROM boards LIMIT 1"
        ).fetchone()
        if not board:
            raise ValueError("No board found in HW-IR database")
        board_id = str(board[0])
        board_t_nm = int(board[2]) if board[2] is not None else 1_600_000
        try:
            poly = json.loads(board[1] or "[]")
            xs = [int(pt[0]) for pt in poly if isinstance(pt, (list, tuple)) and len(pt) >= 2]
            ys = [int(pt[1]) for pt in poly if isinstance(pt, (list, tuple)) and len(pt) >= 2]
            board_w_nm = (max(xs) - min(xs)) if xs else 60_000_000
            board_h_nm = (max(ys) - min(ys)) if ys else 40_000_000
        except Exception:
            board_w_nm, board_h_nm = 60_000_000, 40_000_000

    comps = cur.execute(
        """
        SELECT id, refdes, value_str, footprint_ref, x_nm, y_nm, rot_mdeg, side, locked
        FROM components WHERE board_id = ? AND deleted = 0 ORDER BY refdes
        """,
        (board_id,),
    ).fetchall()
    traces = cur.execute(
        """
        SELECT t.id, t.layer_name, t.x1_nm, t.y1_nm, t.x2_nm, t.y2_nm, t.width_nm, t.locked, n.name
        FROM traces t JOIN nets n ON n.id = t.net_id
        WHERE t.board_id = ? AND t.deleted = 0
        """,
        (board_id,),
    ).fetchall()
    vias = cur.execute(
        """
        SELECT v.id, v.x_nm, v.y_nm, v.diameter_nm, v.drill_nm, v.start_layer, v.end_layer, v.locked, n.name
        FROM vias v JOIN nets n ON n.id = v.net_id
        WHERE v.board_id = ? AND v.deleted = 0
        """,
        (board_id,),
    ).fetchall()

    if pcb_path.exists():
        raw_text = pcb_path.read_text(encoding="utf-8")
        trees = parse_sexpr(raw_text)
        root = trees[0]
    elif (cached_cst := _load_cst_passthrough(con, str(board_id), "kicad_pcb")) is not None:
        trees = parse_sexpr(cached_cst)
        root = trees[0]
    else:
        root = [
            SAtom("kicad_pcb"),
            [SAtom("version"), SAtom("20260101")],
            [SAtom("generator"), SStr("vajra-dhir-eda")],
            [SAtom("generator_version"), SStr("0.0.2")],
            [SAtom("general"), [SAtom("thickness"), SAtom(nm_to_mm_str(board_t_nm))]],
            [
                SAtom("layers"),
                [SAtom("0"), SStr("F.Cu"), SAtom("signal")],
                [SAtom("31"), SStr("B.Cu"), SAtom("signal")],
                [SAtom("44"), SStr("Edge.Cuts"), SAtom("user")],
            ],
            [SAtom("net"), SAtom("0"), SStr("")],
            [
                SAtom("gr_rect"),
                [SAtom("start"), SAtom("0"), SAtom("0")],
                [
                    SAtom("end"),
                    SAtom(nm_to_mm_str(board_w_nm)),
                    SAtom(nm_to_mm_str(board_h_nm)),
                ],
                [
                    SAtom("stroke"),
                    [SAtom("width"), SAtom("0.15")],
                    [SAtom("type"), SAtom("solid")],
                ],
                [SAtom("fill"), SAtom("none")],
                [SAtom("layer"), SStr("Edge.Cuts")],
                [SAtom("uuid"), SStr(new_uuidv7())],
            ],
        ]
        trees = [root]

    # Index existing footprints by UUID and Reference
    fp_by_uuid: dict[str, list] = {}
    fp_by_ref: dict[str, list] = {}
    for fp in _find_children(root, "footprint"):
        u_node = _find_child(fp, "uuid")
        if u_node and len(u_node) >= 2:
            fp_by_uuid[_atom_or_str_val(u_node[1])] = fp
        ref, _ = _extract_fp_ref_and_val(fp)
        if ref:
            fp_by_ref[ref] = fp

    ext_rows = cur.execute(
        "SELECT hwir_uuid, external_key FROM external_id_map WHERE external_system = 'kicad_pcb'"
    ).fetchall()
    hwir_to_kicad = {str(r[0]): str(r[1]) for r in ext_rows}

    updated_fps = 0
    added_fps = 0
    for cid, refdes, val, fp_ref, x_nm, y_nm, rot_mdeg, side, locked in comps:
        mapped_uuid = hwir_to_kicad.get(cid)
        fp_node = fp_by_uuid.get(mapped_uuid or "") or fp_by_ref.get(refdes)
        if fp_node is not None:
            u_node = _find_child(fp_node, "uuid")
            k_uuid = (
                _atom_or_str_val(u_node[1])
                if (u_node and len(u_node) >= 2)
                else (mapped_uuid or cid)
            )
            if u_node is None:
                fp_node.insert(3, [SAtom("uuid"), SStr(k_uuid)])
            _set_fp_at_and_lock(
                fp_node, int(x_nm), int(y_nm), int(rot_mdeg), str(side), bool(locked)
            )
            updated_fps += 1
        else:
            k_uuid = mapped_uuid or cid
            layer = "F.Cu" if side == "top" else "B.Cu"
            fp_low = str(fp_ref or "").lower()
            pad_nodes: list[Any] = []
            if (
                "sot-23-6" in fp_low
                or "essop" in fp_low
                or "soic" in fp_low
                or "qfn" in fp_low
            ):
                cnt = 6 if "sot-23-6" in fp_low else (10 if "essop-10" in fp_low else 8)
                half = cnt // 2
                for idx_p in range(cnt):
                    col = idx_p % half
                    row_s = -1.2 if idx_p < half else 1.2
                    px = round((col - (half - 1) / 2.0) * 0.95, 3)
                    pnum = str(idx_p + 1)
                    pad_nodes.append(
                        [
                            SAtom("pad"),
                            SStr(pnum),
                            SAtom("smd"),
                            SAtom("roundrect"),
                            [SAtom("at"), SAtom(str(px)), SAtom(str(row_s))],
                            [SAtom("size"), SAtom("0.6"), SAtom("1.0")],
                            [
                                SAtom("layers"),
                                SStr("F.Cu"),
                                SStr("F.Paste"),
                                SStr("F.Mask"),
                            ],
                        ]
                    )
            else:
                pad_nodes = [
                    [
                        SAtom("pad"),
                        SStr("1"),
                        SAtom("smd"),
                        SAtom("roundrect"),
                        [SAtom("at"), SAtom("-0.8"), SAtom("0")],
                        [SAtom("size"), SAtom("0.9"), SAtom("0.9")],
                        [
                            SAtom("layers"),
                            SStr("F.Cu"),
                            SStr("F.Paste"),
                            SStr("F.Mask"),
                        ],
                    ],
                    [
                        SAtom("pad"),
                        SStr("2"),
                        SAtom("smd"),
                        SAtom("roundrect"),
                        [SAtom("at"), SAtom("0.8"), SAtom("0")],
                        [SAtom("size"), SAtom("0.9"), SAtom("0.9")],
                        [
                            SAtom("layers"),
                            SStr("F.Cu"),
                            SStr("F.Paste"),
                            SStr("F.Mask"),
                        ],
                    ],
                ]
            new_fp: list[Any] = [
                SAtom("footprint"),
                SStr(fp_ref),
                [SAtom("layer"), SStr(layer)],
                [SAtom("uuid"), SStr(k_uuid)],
                [
                    SAtom("at"),
                    SAtom(nm_to_mm_str(x_nm)),
                    SAtom(nm_to_mm_str(y_nm)),
                    SAtom(mdeg_to_deg_str(rot_mdeg)),
                ],
                [
                    SAtom("property"),
                    SStr("Reference"),
                    SStr(refdes),
                    [SAtom("at"), SAtom("0"), SAtom("-2")],
                    [SAtom("layer"), SStr("F.SilkS")],
                    [SAtom("uuid"), SStr(new_uuidv7())],
                ],
                [
                    SAtom("property"),
                    SStr("Value"),
                    SStr(val),
                    [SAtom("at"), SAtom("0"), SAtom("2")],
                    [SAtom("layer"), SStr("F.Fab")],
                    [SAtom("uuid"), SStr(new_uuidv7())],
                ],
                *pad_nodes,
            ]
            if locked:
                new_fp.insert(4, [SAtom("locked"), SAtom("yes")])
            root.append(new_fp)
            added_fps += 1
        _ensure_external_mapping(con, cid, "components", "kicad_pcb", k_uuid, "")

    active_refs = {str(c[1]) for c in comps}
    root[:] = [
        item
        for item in root
        if not (
            isinstance(item, list)
            and item
            and _head_tag(item) == "footprint"
            and (
                _extract_fp_ref_and_val(item)[0] not in (None, "")
                and _extract_fp_ref_and_val(item)[0] not in active_refs
            )
        )
    ]

    # Index existing nets in .kicad_pcb by name
    net_name_to_idx: dict[str, int] = {}
    max_net_idx = 0
    for net_node in _find_children(root, "net"):
        if len(net_node) >= 3:
            idx = int(_atom_or_str_val(net_node[1]))
            max_net_idx = max(max_net_idx, idx)
            net_name_to_idx[_atom_or_str_val(net_node[2])] = idx

    def _ensure_pcb_net(net_name: str) -> int:
        nonlocal max_net_idx
        if net_name in net_name_to_idx:
            return net_name_to_idx[net_name]
        max_net_idx += 1
        net_name_to_idx[net_name] = max_net_idx
        root.append([SAtom("net"), SAtom(str(max_net_idx)), SStr(net_name)])
        return max_net_idx

    seg_by_uuid: dict[str, list] = {}
    for seg in _find_children(root, "segment"):
        u_node = _find_child(seg, "uuid")
        if u_node and len(u_node) >= 2:
            seg_by_uuid[_atom_or_str_val(u_node[1])] = seg

    for (
        tid,
        layer_name,
        x1_nm,
        y1_nm,
        x2_nm,
        y2_nm,
        width_nm,
        locked,
        net_name,
    ) in traces:
        k_uuid = hwir_to_kicad.get(tid, tid)
        seg_node = seg_by_uuid.get(k_uuid)
        if seg_node is not None:
            st = _find_child(seg_node, "start")
            en = _find_child(seg_node, "end")
            wi = _find_child(seg_node, "width")
            if st is not None:
                st[:] = [
                    SAtom("start"),
                    SAtom(nm_to_mm_str(x1_nm)),
                    SAtom(nm_to_mm_str(y1_nm)),
                ]
            if en is not None:
                en[:] = [
                    SAtom("end"),
                    SAtom(nm_to_mm_str(x2_nm)),
                    SAtom(nm_to_mm_str(y2_nm)),
                ]
            if wi is not None:
                wi[:] = [SAtom("width"), SAtom(nm_to_mm_str(width_nm))]
            for idx_l in reversed(
                [i for i, it in enumerate(seg_node[1:], 1) if _head_tag(it) == "locked"]
            ):
                seg_node.pop(idx_l)
            if locked:
                seg_node.append([SAtom("locked"), SAtom("yes")])
        else:
            n_idx = _ensure_pcb_net(str(net_name))
            new_seg = [
                SAtom("segment"),
                [
                    SAtom("start"),
                    SAtom(nm_to_mm_str(x1_nm)),
                    SAtom(nm_to_mm_str(y1_nm)),
                ],
                [SAtom("end"), SAtom(nm_to_mm_str(x2_nm)), SAtom(nm_to_mm_str(y2_nm))],
                [SAtom("width"), SAtom(nm_to_mm_str(width_nm))],
                [SAtom("layer"), SStr(str(layer_name))],
                [SAtom("net"), SAtom(str(n_idx))],
                [SAtom("uuid"), SStr(k_uuid)],
            ]
            if locked:
                new_seg.append([SAtom("locked"), SAtom("yes")])
            root.append(new_seg)
        _ensure_external_mapping(con, tid, "traces", "kicad_pcb", k_uuid, "")

    via_by_uuid: dict[str, list] = {}
    for via in _find_children(root, "via"):
        u_node = _find_child(via, "uuid")
        if u_node and len(u_node) >= 2:
            via_by_uuid[_atom_or_str_val(u_node[1])] = via

    for vid, x_nm, y_nm, dia_nm, drill_nm, s_layer, e_layer, locked, net_name in vias:
        k_uuid = hwir_to_kicad.get(vid, vid)
        via_node = via_by_uuid.get(k_uuid)
        if via_node is not None:
            at_n = _find_child(via_node, "at")
            if at_n is not None:
                at_n[:] = [
                    SAtom("at"),
                    SAtom(nm_to_mm_str(x_nm)),
                    SAtom(nm_to_mm_str(y_nm)),
                ]
            for idx_l in reversed(
                [i for i, it in enumerate(via_node[1:], 1) if _head_tag(it) == "locked"]
            ):
                via_node.pop(idx_l)
            if locked:
                via_node.append([SAtom("locked"), SAtom("yes")])
        else:
            n_idx = _ensure_pcb_net(str(net_name))
            new_via = [
                SAtom("via"),
                [SAtom("at"), SAtom(nm_to_mm_str(x_nm)), SAtom(nm_to_mm_str(y_nm))],
                [SAtom("size"), SAtom(nm_to_mm_str(dia_nm))],
                [SAtom("drill"), SAtom(nm_to_mm_str(drill_nm))],
                [SAtom("layers"), SStr(str(s_layer)), SStr(str(e_layer))],
                [SAtom("net"), SAtom(str(n_idx))],
                [SAtom("uuid"), SStr(k_uuid)],
            ]
            if locked:
                new_via.append([SAtom("locked"), SAtom("yes")])
            root.append(new_via)
        _ensure_external_mapping(con, vid, "vias", "kicad_pcb", k_uuid, "")

    serialized = format_sexpr(root) + "\n"
    digest = write_text_atomic(pcb_path, serialized, echo_ring=echo_ring)
    con.execute(
        "UPDATE external_id_map SET last_sync_sha256 = ? WHERE external_system = 'kicad_pcb'",
        (digest,),
    )
    con.commit()

    return {
        "direction": "hwir_to_kicad_pcb",
        "pcb_path": str(pcb_path),
        "sha256": digest,
        "updated_footprints": updated_fps,
        "added_footprints": added_fps,
        "traces_mapped": len(traces),
        "vias_mapped": len(vias),
    }


def sync_kicad_pcb_to_hwir(
    con: sqlite3.Connection,
    pcb_path: pathlib.Path,
    actor_kind: str = "import",
    echo_ring: EchoSuppressionRing | None = None,
) -> dict[str, Any]:
    """
    Channel A: Parse `.kicad_pcb` and import/update entities into SQLite HW-IR.
    Honors the 5s EchoSuppressionRing and SQLite `_tx_actor_ctx` human-lock triggers
    (raises KERNEL_LOCK_VIOLATION if non-human actor mutates a locked=1 entity).
    """
    _guard_no_pcbnew()
    ensure_external_id_map(con)
    pcb_path = pathlib.Path(pcb_path)
    raw_text = pcb_path.read_text(encoding="utf-8")
    digest = sha256_text(raw_text)

    if echo_ring is not None and echo_ring.should_suppress(digest):
        return {
            "direction": "kicad_pcb_to_hwir",
            "pcb_path": str(pcb_path),
            "sha256": digest,
            "suppressed_by_echo_ring": True,
            "imported_components": 0,
            "updated_components": 0,
        }

    trees = parse_sexpr(raw_text)
    if not trees or _head_tag(trees[0]) != "kicad_pcb":
        raise ValueError(f"Not a valid KiCad PCB S-expression: {pcb_path}")
    root = trees[0]

    cur = con.cursor()
    proj = cur.execute("SELECT id FROM projects LIMIT 1").fetchone()
    board = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
    if not proj or not board:
        raise ValueError("HW-IR database has no active project/board")
    board_id = board[0]

    net_class_row = cur.execute(
        "SELECT id FROM net_classes WHERE board_id = ? LIMIT 1", (board_id,)
    ).fetchone()
    if not net_class_row:
        nc_id = new_uuidv7()
        nc_cols = _table_columns(con, "net_classes")
        if "provenance" in nc_cols:
            nc_prov = "human" if actor_kind == "human" else "import"
            cur.execute(
                "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v, provenance) VALUES (?, ?, 'Default', 250000, 150000, 200000, 300000, 600000, 5.0, ?)",
                (nc_id, board_id, nc_prov),
            )
        else:
            cur.execute(
                "INSERT INTO net_classes (id, board_id, name, trace_width_nm, min_width_nm, clearance_nm, via_drill_nm, via_diameter_nm, working_voltage_v) VALUES (?, ?, 'Default', 250000, 150000, 200000, 300000, 600000, 5.0)",
                (nc_id, board_id),
            )
        default_nc_id = nc_id
    else:
        default_nc_id = net_class_row[0]

    # Set actor context INSIDE transaction before mutating locked entities
    cur.execute(
        "UPDATE _tx_actor_ctx SET actor_kind = ?, allow_lock_override = 0 WHERE singleton = 1",
        (actor_kind,),
    )

    # Sync Edge.Cuts outline polygon into HW-IR boards
    edge_poly = _extract_edge_cuts_polygon_nm(root)
    if edge_poly is not None:
        cur.execute(
            "UPDATE boards SET outline_polygon_nm = ?, rev_lamport = rev_lamport + 1 WHERE id = ? AND locked = 0",
            (json.dumps(edge_poly), board_id),
        )

    # Sync nets with inferred electrical roles & nominal voltages
    kicad_nets: dict[int, str] = {}
    for net_node in _find_children(root, "net"):
        if len(net_node) >= 3:
            net_idx = int(_atom_or_str_val(net_node[1]))
            net_name = _atom_or_str_val(net_node[2]) or f"NET_{net_idx}"
            role, nom_v, is_hs = infer_net_role_and_voltage(net_name)
            existing_net = cur.execute(
                "SELECT id, signal_role, nominal_voltage_v FROM nets WHERE board_id = ? AND name = ?",
                (board_id, net_name),
            ).fetchone()
            if existing_net:
                nid = str(existing_net[0])
                if str(existing_net[1] or "generic") == "generic" and role != "generic":
                    cur.execute(
                        "UPDATE nets SET signal_role = ?, nominal_voltage_v = ?, is_high_speed = ? WHERE id = ? AND locked = 0",
                        (role, nom_v, is_hs, nid),
                    )
            else:
                nid = new_uuidv7()
                cur.execute(
                    """
                    INSERT INTO nets (id, board_id, name, net_class_id, signal_role, nominal_voltage_v, is_high_speed, provenance, locked, rev_lamport)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 1)
                    """,
                    (
                        nid,
                        board_id,
                        net_name,
                        default_nc_id,
                        role,
                        nom_v,
                        is_hs,
                        "human" if actor_kind == "human" else "import",
                    ),
                )
            kicad_nets[net_idx] = nid

    imported_comps = 0
    updated_comps = 0
    for fp in _find_children(root, "footprint"):
        fp_ref = _atom_or_str_val(fp[1]) if len(fp) >= 2 else "Unknown:Unknown"
        refdes, value_str = _extract_fp_ref_and_val(fp)
        if not refdes:
            continue
        u_node = _find_child(fp, "uuid")
        k_uuid = (
            _atom_or_str_val(u_node[1])
            if (u_node and len(u_node) >= 2)
            else f"fp:{refdes}"
        )
        at_node = _find_child(fp, "at")
        x_nm = (
            mm_to_nm(_atom_or_str_val(at_node[1]))
            if (at_node and len(at_node) >= 3)
            else 0
        )
        y_nm = (
            mm_to_nm(_atom_or_str_val(at_node[2]))
            if (at_node and len(at_node) >= 3)
            else 0
        )
        rot_mdeg = (
            deg_to_mdeg(float(_atom_or_str_val(at_node[3])))
            if (at_node and len(at_node) >= 4)
            else 0
        )
        layer_node = _find_child(fp, "layer")
        layer_str = (
            _atom_or_str_val(layer_node[1])
            if (layer_node and len(layer_node) >= 2)
            else "F.Cu"
        )
        side = "bottom" if layer_str.startswith("B.") else "top"
        locked_in_file = 1 if _find_child(fp, "locked") is not None else 0
        extracted_cw_ch = _extract_courtyard_nm(fp)

        existing_map = cur.execute(
            "SELECT hwir_uuid FROM external_id_map WHERE external_system = 'kicad_pcb' AND external_key = ?",
            (k_uuid,),
        ).fetchone()
        existing_comp = None
        if existing_map:
            existing_comp = cur.execute(
                "SELECT id, x_nm, y_nm, rot_mdeg, side, value_str, footprint_ref, locked, courtyard_w_nm, courtyard_h_nm FROM components WHERE id = ?",
                (existing_map[0],),
            ).fetchone()
        if existing_comp is None:
            existing_comp = cur.execute(
                "SELECT id, x_nm, y_nm, rot_mdeg, side, value_str, footprint_ref, locked, courtyard_w_nm, courtyard_h_nm FROM components WHERE board_id = ? AND refdes = ?",
                (board_id, refdes),
            ).fetchone()

        if existing_comp is not None:
            cid = str(existing_comp[0])
            cw_nm = extracted_cw_ch[0] if extracted_cw_ch is not None else int(existing_comp[8] or 2_000_000)
            ch_nm = extracted_cw_ch[1] if extracted_cw_ch is not None else int(existing_comp[9] or 2_000_000)
            changed = (
                int(existing_comp[1]) != x_nm
                or int(existing_comp[2]) != y_nm
                or int(existing_comp[3]) != rot_mdeg
                or str(existing_comp[4]) != side
                or str(existing_comp[5]) != (value_str or refdes)
                or str(existing_comp[6]) != fp_ref
                or (
                    extracted_cw_ch is not None
                    and (int(existing_comp[8] or 0) != cw_nm or int(existing_comp[9] or 0) != ch_nm)
                )
            )
            if changed:
                # SQLite trigger trg_protect_locked_components_upd fires here if existing locked == 1 and actor != human
                cur.execute(
                    """
                    UPDATE components
                    SET x_nm = ?, y_nm = ?, rot_mdeg = ?, side = ?, value_str = ?, footprint_ref = ?, courtyard_w_nm = ?, courtyard_h_nm = ?, rev_lamport = rev_lamport + 1
                    WHERE id = ?
                    """,
                    (x_nm, y_nm, rot_mdeg, side, value_str or refdes, fp_ref, cw_nm, ch_nm, cid),
                )
                updated_comps += 1
            _ensure_external_mapping(
                con, cid, "components", "kicad_pcb", k_uuid, digest
            )
        else:
            cw_nm, ch_nm = extracted_cw_ch if extracted_cw_ch is not None else (2_000_000, 2_000_000)
            cid = k_uuid if _is_valid_uuidv7(k_uuid) else new_uuidv7()
            pkg = fp_ref.split(":")[-1] if ":" in fp_ref else fp_ref
            comp_cols = _table_columns(con, "components")
            if "symbol_ref" in comp_cols:
                cur.execute(
                    """
                    INSERT INTO components (
                        id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref,
                        functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm,
                        power_diss_mw, unit_cost_usd, params_json, provenance, locked, lock_owner, lock_reason, rev_lamport
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'general', ?, ?, ?, ?, ?, ?, 0.0, 0.0, '{}', ?, ?, ?, ?, 1)
                    """,
                    (
                        cid,
                        board_id,
                        refdes,
                        value_str or refdes,
                        value_str or refdes,
                        pkg,
                        fp_ref,
                        f"Device:{pkg or refdes}",
                        x_nm,
                        y_nm,
                        rot_mdeg,
                        side,
                        cw_nm,
                        ch_nm,
                        "human" if actor_kind == "human" else "import",
                        locked_in_file,
                        "human" if locked_in_file else None,
                        "kicad_import_lock" if locked_in_file else None,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO components (
                        id, board_id, refdes, value_str, mpn, package_name, footprint_ref,
                        functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm,
                        power_diss_mw, unit_cost_usd, params_json, provenance, locked, lock_owner, lock_reason, rev_lamport
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'general', ?, ?, ?, ?, ?, ?, 0.0, 0.0, '{}', ?, ?, ?, ?, 1)
                    """,
                    (
                        cid,
                        board_id,
                        refdes,
                        value_str or refdes,
                        value_str or refdes,
                        pkg,
                        fp_ref,
                        x_nm,
                        y_nm,
                        rot_mdeg,
                        side,
                        cw_nm,
                        ch_nm,
                        "human" if actor_kind == "human" else "import",
                        locked_in_file,
                        "human" if locked_in_file else None,
                        "kicad_import_lock" if locked_in_file else None,
                    ),
                )
            _ensure_external_mapping(
                con, cid, "components", "kicad_pcb", k_uuid, digest
            )
            imported_comps += 1
        _sync_footprint_pads_to_hwir(
            cur,
            fp_node=fp,
            component_id=cid,
            comp_x_nm=x_nm,
            comp_y_nm=y_nm,
            comp_rot_mdeg=rot_mdeg,
            comp_side=side,
            kicad_nets=kicad_nets,
        )

    # Sync segments (traces)
    imported_traces = 0
    for seg in _find_children(root, "segment"):
        u_node = _find_child(seg, "uuid")
        st = _find_child(seg, "start")
        en = _find_child(seg, "end")
        wi = _find_child(seg, "width")
        ly = _find_child(seg, "layer")
        nt = _find_child(seg, "net")
        if not (st and en and wi and ly):
            continue
        x1_nm = mm_to_nm(_atom_or_str_val(st[1]))
        y1_nm = mm_to_nm(_atom_or_str_val(st[2]))
        x2_nm = mm_to_nm(_atom_or_str_val(en[1]))
        y2_nm = mm_to_nm(_atom_or_str_val(en[2]))
        w_nm = max(1, mm_to_nm(_atom_or_str_val(wi[1])))
        seg_locked = 1 if _find_child(seg, "locked") is not None else 0
        layer_str = _atom_or_str_val(ly[1])
        net_idx = int(_atom_or_str_val(nt[1])) if (nt and len(nt) >= 2) else 0
        net_id = kicad_nets.get(net_idx) or kicad_nets.get(0)
        if not net_id:
            continue
        k_uuid = (
            _atom_or_str_val(u_node[1])
            if (u_node and len(u_node) >= 2)
            else f"seg:{x1_nm}:{y1_nm}:{x2_nm}:{y2_nm}:{layer_str}"
        )
        existing_map = cur.execute(
            "SELECT hwir_uuid FROM external_id_map WHERE external_system = 'kicad_pcb' AND external_key = ?",
            (k_uuid,),
        ).fetchone()
        if existing_map:
            tid = str(existing_map[0])
            existing_tr = cur.execute(
                "SELECT x1_nm, y1_nm, x2_nm, y2_nm, width_nm FROM traces WHERE id = ?",
                (tid,),
            ).fetchone()
            if existing_tr and (
                int(existing_tr[0]) != x1_nm
                or int(existing_tr[1]) != y1_nm
                or int(existing_tr[2]) != x2_nm
                or int(existing_tr[3]) != y2_nm
                or int(existing_tr[4]) != w_nm
            ):
                cur.execute(
                    "UPDATE traces SET x1_nm = ?, y1_nm = ?, x2_nm = ?, y2_nm = ?, width_nm = ?, rev_lamport = rev_lamport + 1 WHERE id = ?",
                    (x1_nm, y1_nm, x2_nm, y2_nm, w_nm, tid),
                )
            _ensure_external_mapping(con, tid, "traces", "kicad_pcb", k_uuid, digest)
        else:
            tid = new_uuidv7()
            cur.execute(
                """
                INSERT INTO traces (id, board_id, net_id, layer_name, x1_nm, y1_nm, x2_nm, y2_nm, width_nm, provenance, locked, rev_lamport)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    tid,
                    board_id,
                    net_id,
                    layer_str,
                    x1_nm,
                    y1_nm,
                    x2_nm,
                    y2_nm,
                    w_nm,
                    "human" if actor_kind == "human" else "import",
                    seg_locked,
                ),
            )
            _ensure_external_mapping(con, tid, "traces", "kicad_pcb", k_uuid, digest)
            imported_traces += 1

    # Sync vias
    imported_vias = 0
    for via in _find_children(root, "via"):
        u_node = _find_child(via, "uuid")
        at_n = _find_child(via, "at")
        sz_n = _find_child(via, "size")
        dr_n = _find_child(via, "drill")
        ly_n = _find_child(via, "layers")
        nt = _find_child(via, "net")
        if not (at_n and sz_n and dr_n):
            continue
        x_nm = mm_to_nm(_atom_or_str_val(at_n[1]))
        y_nm = mm_to_nm(_atom_or_str_val(at_n[2]))
        dia_nm = mm_to_nm(_atom_or_str_val(sz_n[1]))
        drill_nm = mm_to_nm(_atom_or_str_val(dr_n[1]))
        via_locked = 1 if _find_child(via, "locked") is not None else 0
        s_layer = _atom_or_str_val(ly_n[1]) if (ly_n and len(ly_n) >= 3) else "F.Cu"
        e_layer = _atom_or_str_val(ly_n[2]) if (ly_n and len(ly_n) >= 3) else "B.Cu"
        net_idx = int(_atom_or_str_val(nt[1])) if (nt and len(nt) >= 2) else 0
        net_id = kicad_nets.get(net_idx) or kicad_nets.get(0)
        if not net_id or dia_nm <= drill_nm:
            continue
        k_uuid = (
            _atom_or_str_val(u_node[1])
            if (u_node and len(u_node) >= 2)
            else f"via:{x_nm}:{y_nm}"
        )
        existing_map = cur.execute(
            "SELECT hwir_uuid FROM external_id_map WHERE external_system = 'kicad_pcb' AND external_key = ?",
            (k_uuid,),
        ).fetchone()
        if existing_map:
            vid = str(existing_map[0])
            existing_v = cur.execute(
                "SELECT x_nm, y_nm, diameter_nm, drill_nm FROM vias WHERE id = ?",
                (vid,),
            ).fetchone()
            if existing_v and (
                int(existing_v[0]) != x_nm or int(existing_v[1]) != y_nm
            ):
                cur.execute(
                    "UPDATE vias SET x_nm = ?, y_nm = ?, diameter_nm = ?, drill_nm = ?, rev_lamport = rev_lamport + 1 WHERE id = ?",
                    (x_nm, y_nm, dia_nm, drill_nm, vid),
                )
            _ensure_external_mapping(con, vid, "vias", "kicad_pcb", k_uuid, digest)
        else:
            vid = new_uuidv7()
            cur.execute(
                """
                INSERT INTO vias (id, board_id, net_id, x_nm, y_nm, drill_nm, diameter_nm, start_layer, end_layer, via_kind, provenance, locked, rev_lamport)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'through', ?, ?, 1)
                """,
                (
                    vid,
                    board_id,
                    net_id,
                    x_nm,
                    y_nm,
                    drill_nm,
                    dia_nm,
                    s_layer,
                    e_layer,
                    "human" if actor_kind == "human" else "import",
                    via_locked,
                ),
            )
            _ensure_external_mapping(con, vid, "vias", "kicad_pcb", k_uuid, digest)
            imported_vias += 1

    # Sync copper zones into copper_zones table (when present in schema) & retain verbatim CST passthrough
    imported_zones = 0
    has_zones_tbl = bool(cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='copper_zones'").fetchone())
    for zone in (_find_children(root, "zone") if has_zones_tbl else []):
        z_uuid_n = _find_child(zone, "uuid")
        z_layer_n = _find_child(zone, "layer")
        z_net_n = _find_child(zone, "net")
        z_poly_n = _find_child(zone, "polygon")
        z_pts_n = _find_child(z_poly_n, "pts") if z_poly_n else None
        if not z_pts_n:
            continue
        pts_nm: list[list[int]] = []
        for xy in _find_children(z_pts_n, "xy"):
            if len(xy) >= 3:
                pts_nm.append([mm_to_nm(_atom_or_str_val(xy[1])), mm_to_nm(_atom_or_str_val(xy[2]))])
        if len(pts_nm) < 3:
            continue
        z_layer = _atom_or_str_val(z_layer_n[1]) if (z_layer_n and len(z_layer_n) >= 2) else "F.Cu"
        z_net_idx = int(_atom_or_str_val(z_net_n[1])) if (z_net_n and len(z_net_n) >= 2 and _atom_or_str_val(z_net_n[1]).lstrip("-").isdigit()) else 0
        z_net_id = kicad_nets.get(z_net_idx) or kicad_nets.get(0)
        z_prio_n = _find_child(zone, "priority")
        z_prio = int(_atom_or_str_val(z_prio_n[1])) if (z_prio_n and len(z_prio_n) >= 2 and _atom_or_str_val(z_prio_n[1]).isdigit()) else 0
        z_clr_n = _find_child(zone, "clearance")
        z_clr = mm_to_nm(_atom_or_str_val(z_clr_n[1])) if (z_clr_n and len(z_clr_n) >= 2) else 200000
        z_keepout = _find_child(zone, "keepout") is not None
        z_kind = "keepout_copper" if z_keepout else "pour"
        z_locked = 1 if _find_child(zone, "locked") is not None else 0
        z_key = _atom_or_str_val(z_uuid_n[1]) if (z_uuid_n and len(z_uuid_n) >= 2) else f"zone:{z_layer}:{sha256_text(json.dumps(pts_nm))[:16]}"
        poly_json = json.dumps(pts_nm)
        existing_zm = cur.execute(
            "SELECT hwir_uuid FROM external_id_map WHERE external_system = 'kicad_pcb' AND external_key = ?",
            (z_key,),
        ).fetchone()
        if existing_zm:
            zid = str(existing_zm[0])
            cur.execute(
                "UPDATE copper_zones SET polygon_nm_json = ?, layer_name = ?, priority = ?, clearance_nm = ?, rev_lamport = rev_lamport + 1 WHERE id = ? AND locked = 0",
                (poly_json, z_layer, z_prio, z_clr, zid),
            )
        else:
            zid = new_uuidv7()
            cur.execute(
                """
                INSERT INTO copper_zones (id, board_id, net_id, layer_name, zone_kind, polygon_nm_json, priority, clearance_nm, thermal_relief, provenance, locked, rev_lamport)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, 1)
                """,
                (zid, board_id, z_net_id, z_layer, z_kind, poly_json, z_prio, z_clr, "human" if actor_kind == "human" else "import", z_locked),
            )
            imported_zones += 1
        _ensure_external_mapping(con, zid, "copper_zones", "kicad_pcb", z_key, digest)

    _store_cst_passthrough(con, str(board_id), "kicad_pcb", digest, raw_text)

    # Reset actor context back to fail-closed readonly_untrusted default
    cur.execute(
        "UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1"
    )
    con.commit()

    return {
        "direction": "kicad_pcb_to_hwir",
        "pcb_path": str(pcb_path),
        "sha256": digest,
        "suppressed_by_echo_ring": False,
        "imported_components": imported_comps,
        "updated_components": updated_comps,
        "imported_traces": imported_traces,
        "imported_vias": imported_vias,
        "imported_zones": imported_zones,
    }


