"""Bidirectional HW-IR <-> .kicad_sch S-expression sync."""
from __future__ import annotations
import pathlib
import re
import sqlite3
from typing import Any
from .cst_store import (
    EchoSuppressionRing, _ensure_external_mapping, _load_cst_passthrough, _guard_no_pcbnew, _store_cst_passthrough, ensure_external_id_map, new_uuidv7, sha256_text, write_text_atomic,
)
from .sexpr import (
    SAtom, SStr, _atom_or_str_val, _find_child, _find_children, _find_property,
    _head_tag, format_sexpr, parse_sexpr,
)

def sync_kicad_sch_to_hwir(
    con: sqlite3.Connection,
    sch_path: pathlib.Path,
    actor_kind: str = "import",
    echo_ring: EchoSuppressionRing | None = None,
) -> dict[str, Any]:
    """Channel A: Losslessly parse `.kicad_sch` symbols, pins, wires, junctions, labels, and hierarchical sheets."""
    _guard_no_pcbnew()
    ensure_external_id_map(con)
    sch_path = pathlib.Path(sch_path)
    raw_text = sch_path.read_text(encoding="utf-8")
    digest = sha256_text(raw_text)

    if echo_ring is not None and echo_ring.should_suppress(digest):
        return {
            "direction": "kicad_sch_to_hwir",
            "sch_path": str(sch_path),
            "suppressed_by_echo_ring": True,
            "symbols": [],
        }

    trees = parse_sexpr(raw_text)
    if not trees or _head_tag(trees[0]) != "kicad_sch":
        raise ValueError(f"Not a valid KiCad schematic S-expression: {sch_path}")

    try:
        from .kicad_sch_compiler import (
            apply_sch_graph_to_hwir,
            parse_kicad_schematic_graph,
        )
    except ImportError:
        from kicad_sch_compiler import (  # type: ignore
            apply_sch_graph_to_hwir,
            parse_kicad_schematic_graph,
        )

    graph = parse_kicad_schematic_graph(
        raw_text,
        parse_sexpr=parse_sexpr,
        find_child=_find_child,
        find_children=_find_children,
        atom_val=_atom_or_str_val,
    )
    res = apply_sch_graph_to_hwir(
        con,
        sch_path,
        graph,
        actor_kind=actor_kind,
        new_uuidv7=new_uuidv7,
        ensure_ext_map=_ensure_external_mapping,
    )
    b_row = con.execute("SELECT id FROM boards LIMIT 1").fetchone()
    if b_row:
        _store_cst_passthrough(con, str(b_row[0]), "kicad_sch", digest, raw_text)
        con.commit()
    res["suppressed_by_echo_ring"] = False
    res["symbols"] = graph["symbols"]
    res["symbols_mapped"] = len(graph["symbols"])
    return res


def sync_hwir_to_kicad_sch(
    con: sqlite3.Connection,
    sch_path: pathlib.Path,
    echo_ring: EchoSuppressionRing | None = None,
) -> dict[str, Any]:
    """Channel A: Materialize HW-IR components & pin-anchored net wires cleanly into `.kicad_sch`."""
    _guard_no_pcbnew()
    ensure_external_id_map(con)
    sch_path = pathlib.Path(sch_path)
    cur = con.cursor()
    board = cur.execute("SELECT id FROM boards LIMIT 1").fetchone()
    if not board:
        return {
            "direction": "hwir_to_kicad_sch",
            "sch_path": str(sch_path),
            "sha256": "",
        }
    board_id = board[0]
    comps = cur.execute(
        "SELECT id, refdes, value_str, footprint_ref, x_nm, y_nm FROM components WHERE board_id = ? AND COALESCE(deleted, 0) = 0 ORDER BY refdes",
        (board_id,),
    ).fetchall()

    if sch_path.is_file():
        trees = parse_sexpr(sch_path.read_text(encoding="utf-8"))
        root = (
            trees[0]
            if trees
            else [
                SAtom("kicad_sch"),
                [SAtom("version"), SAtom("20250114")],
                [SAtom("generator"), SStr("vajra-dhir-eda")],
            ]
        )
    elif (cached_sch := _load_cst_passthrough(con, str(board_id), "kicad_sch")) is not None:
        trees = parse_sexpr(cached_sch)
        root = trees[0] if trees else [SAtom("kicad_sch"), [SAtom("version"), SAtom("20250114")], [SAtom("generator"), SStr("vajra-dhir-eda")]]
    else:
        root = [
            SAtom("kicad_sch"),
            [SAtom("version"), SAtom("20250114")],
            [SAtom("generator"), SStr("vajra-dhir-eda")],
            [SAtom("uuid"), SStr(new_uuidv7())],
            [SAtom("paper"), SStr("A4")],
        ]

    existing_refs: dict[str, list] = {}
    sym_pos_by_ref: dict[str, tuple[float, float]] = {}
    for sym in _find_children(root, "symbol"):
        ref_p = _find_property(sym, "Reference")
        if ref_p and len(ref_p) >= 3:
            rname = _atom_or_str_val(ref_p[2])
            existing_refs[rname] = sym
            at_n = _find_child(sym, "at")
            if at_n and len(at_n) >= 3:
                sym_pos_by_ref[rname] = (
                    float(_atom_or_str_val(at_n[1])),
                    float(_atom_or_str_val(at_n[2])),
                )

    active_refs = {str(c[1]) for c in comps}
    def _should_prune_symbol(node: Any) -> bool:
        if not (isinstance(node, list) and node and _head_tag(node) == "symbol"):
            return False
        ref_prop = _find_property(node, "Reference")
        if ref_prop is None or len(ref_prop) < 3:
            return False
        ref_txt = _atom_or_str_val(ref_prop[2])
        return ref_txt not in active_refs and not ref_txt.startswith("#")

    root[:] = [item for item in root if not _should_prune_symbol(item)]

    ext_sch_rows = cur.execute(
        "SELECT hwir_uuid, external_key FROM external_id_map WHERE external_system = 'kicad_sch'"
    ).fetchall()
    hwir_to_sch_uuid = {str(r[0]): str(r[1]) for r in ext_sch_rows}

    added_syms = 0
    for idx, (cid, refdes, val, fp_ref, _x_nm, _y_nm) in enumerate(comps):
        sx = round(50.0 + (idx % 5) * 35.0, 2)
        sy = round(50.0 + (idx // 5) * 30.0, 2)
        if refdes in existing_refs:
            val_p = _find_property(existing_refs[refdes], "Value")
            if val_p and len(val_p) >= 3:
                val_p[2] = SStr(str(val or ""))
            fp_p = _find_property(existing_refs[refdes], "Footprint")
            if fp_p and len(fp_p) >= 3 and fp_ref:
                fp_p[2] = SStr(str(fp_ref))
            continue
        lib_id = (
            "Device:C"
            if refdes.startswith("C")
            else (
                "Device:L"
                if refdes.startswith("L")
                else (
                    "Device:D"
                    if refdes.startswith("D")
                    else ("Device:R" if refdes.startswith("R") else "Device:U")
                )
            )
        )
        sym_uuid = hwir_to_sch_uuid.get(str(cid)) or new_uuidv7()
        sym_pos_by_ref[refdes] = (sx, sy)
        new_sym = [
            SAtom("symbol"),
            [SAtom("lib_id"), SStr(lib_id)],
            [SAtom("at"), SAtom(str(sx)), SAtom(str(sy)), SAtom("0")],
            [SAtom("unit"), SAtom("1")],
            [SAtom("uuid"), SStr(sym_uuid)],
            [
                SAtom("property"),
                SStr("Reference"),
                SStr(refdes),
                [SAtom("at"), SAtom(str(sx)), SAtom(str(sy - 3.81)), SAtom("0")],
            ],
            [
                SAtom("property"),
                SStr("Value"),
                SStr(str(val or "")),
                [SAtom("at"), SAtom(str(sx)), SAtom(str(sy + 3.81)), SAtom("0")],
            ],
            [
                SAtom("property"),
                SStr("Footprint"),
                SStr(str(fp_ref or "")),
                [SAtom("at"), SAtom(str(sx)), SAtom(str(sy + 6.35)), SAtom("0")],
            ],
            [SAtom("pin"), SStr("1"), [SAtom("uuid"), SStr(new_uuidv7())]],
            [SAtom("pin"), SStr("2"), [SAtom("uuid"), SStr(new_uuidv7())]],
        ]
        root.append(new_sym)
        _ensure_external_mapping(con, cid, "components", "kicad_sch", sym_uuid, "")
        added_syms += 1

    bindings = cur.execute(
        """
        SELECT c.refdes, cp.pin_number, n.name
        FROM pin_net_bindings pnb
        JOIN component_pins cp ON cp.id = pnb.pin_id
        JOIN components c ON c.id = cp.component_id
        JOIN nets n ON n.id = pnb.net_id
        WHERE c.board_id = ?
        """,
        (board_id,),
    ).fetchall()
    existing_labels = {
        _atom_or_str_val(lbl[1])
        for lbl in _find_children(root, "label")
        if len(lbl) >= 2
    }
    anchored_wires = 0
    for b_ref, b_pin, net_name in bindings:
        if not net_name or net_name in existing_labels or b_ref not in sym_pos_by_ref:
            continue
        sx, sy = sym_pos_by_ref[b_ref]
        pin_idx = int(re.sub(r"[^0-9]", "", str(b_pin)) or "1")
        pin_dx = -3.81 if (pin_idx % 2 == 1) else 3.81
        pin_dy = round(((pin_idx - 1) // 2) * 2.54, 2)
        px = round(sx + pin_dx, 2)
        py = round(sy + pin_dy, 2)
        stub_end_x = round(px + (-5.08 if pin_dx < 0 else 5.08), 2)
        root.append(
            [
                SAtom("wire"),
                [
                    SAtom("pts"),
                    [SAtom("xy"), SAtom(str(px)), SAtom(str(py))],
                    [SAtom("xy"), SAtom(str(stub_end_x)), SAtom(str(py))],
                ],
                [
                    SAtom("stroke"),
                    [SAtom("width"), SAtom("0.15")],
                    [SAtom("type"), SAtom("default")],
                ],
                [SAtom("uuid"), SStr(new_uuidv7())],
            ]
        )
        root.append(
            [
                SAtom("label"),
                SStr(str(net_name)),
                [SAtom("at"), SAtom(str(stub_end_x)), SAtom(str(py)), SAtom("0")],
                [SAtom("uuid"), SStr(new_uuidv7())],
            ]
        )
        existing_labels.add(net_name)
        anchored_wires += 1

    serialized = format_sexpr(root) + "\n"
    digest = write_text_atomic(sch_path, serialized, echo_ring=echo_ring)
    con.commit()
    return {
        "direction": "hwir_to_kicad_sch",
        "sch_path": str(sch_path),
        "sha256": digest,
        "added_symbols": added_syms,
        "anchored_wires": anchored_wires,
    }


# ============================================================================
