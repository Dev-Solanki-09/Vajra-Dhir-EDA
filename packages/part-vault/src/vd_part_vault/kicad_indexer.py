"""Official KiCad 10 `.kicad_sym` & `.kicad_mod` indexer with exact i64 nm geometry."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Tuple

import duckdb


class VaultValidationError(ValueError):
    """Raised when a symbol or footprint violates geometric/IPC-7351B rules."""


_IPC7351_2PIN_GAP_BOUNDS_NM: Dict[str, Tuple[int, int]] = {
    "0402": (250_000, 750_000),
    "0603": (400_000, 1_100_000),
    "0805": (600_000, 1_500_000),
    "1206": (1_200_000, 2_400_000),
    "1210": (1_200_000, 2_400_000),
}


def _mm_to_nm(val: Any) -> int:
    return int(round(float(val) * 1_000_000.0))


def _deg_to_mdeg(val: Any) -> int:
    return int(round(float(val) * 1_000.0))


def _tokenize_sexpr(text: str) -> List[str]:
    tokens: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
        elif ch in ("(", ")"):
            tokens.append(ch)
            i += 1
        elif ch == '"':
            j = i + 1
            buf: List[str] = []
            while j < n:
                c = text[j]
                if c == "\\" and j + 1 < n:
                    buf.append(text[j + 1])
                    j += 2
                elif c == '"':
                    j += 1
                    break
                else:
                    buf.append(c)
                    j += 1
            tokens.append('"' + "".join(buf) + '"')
            i = j
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in ("(", ")"):
                j += 1
            tokens.append(text[i:j])
            i = j
    return tokens


def _parse_sexpr(text: str) -> List[Any]:
    tokens = _tokenize_sexpr(text)
    stack: List[List[Any]] = [[]]
    for tok in tokens:
        if tok == "(":
            node: List[Any] = []
            stack[-1].append(node)
            stack.append(node)
        elif tok == ")":
            if len(stack) > 1:
                stack.pop()
        elif tok.startswith('"') and tok.endswith('"'):
            stack[-1].append(tok[1:-1])
        else:
            stack[-1].append(tok)
    return stack[0][0] if stack[0] else []


def _find_child(node: List[Any], tag: str) -> Optional[List[Any]]:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def _find_children(node: List[Any], tag: str) -> List[List[Any]]:
    return [item for item in node[1:] if isinstance(item, list) and item and item[0] == tag]


def _extract_pins_from_symbol(sym_node: List[Any]) -> Dict[str, Tuple[str, str, int, int, int]]:
    pins: Dict[str, Tuple[str, str, int, int, int]] = {}
    for pin_node in _find_children(sym_node, "pin"):
        elec_type = str(pin_node[1]) if len(pin_node) > 1 else "unspecified"
        at_node = _find_child(pin_node, "at")
        x_nm = _mm_to_nm(at_node[1]) if at_node and len(at_node) > 1 else 0
        y_nm = _mm_to_nm(at_node[2]) if at_node and len(at_node) > 2 else 0
        rot_mdeg = _deg_to_mdeg(at_node[3]) if at_node and len(at_node) > 3 else 0
        name_node = _find_child(pin_node, "name")
        num_node = _find_child(pin_node, "number")
        pin_name = str(name_node[1]) if name_node and len(name_node) > 1 else ""
        pin_num = str(num_node[1]) if num_node and len(num_node) > 1 else ""
        if pin_num:
            pins[pin_num] = (pin_name, elec_type, x_nm, y_nm, rot_mdeg)
    for sub in _find_children(sym_node, "symbol"):
        pins.update(_extract_pins_from_symbol(sub))
    return pins


def index_kicad_sym_text(
    con: duckdb.DuckDBPyConnection,
    lib_name: str,
    text: str,
    *,
    source_repo: str = "kicad-symbols",
) -> int:
    """Parse a `.kicad_sym` library and transactionally upsert symbols and resolved pins."""
    root = _parse_sexpr(text)
    raw_symbols = {str(s[1]): s for s in _find_children(root, "symbol") if len(s) > 1}
    src_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _resolve_pins(sym_name: str, seen: set[str]) -> Dict[str, Tuple[str, str, int, int, int]]:
        if sym_name in seen or sym_name not in raw_symbols:
            return {}
        seen.add(sym_name)
        node = raw_symbols[sym_name]
        merged: Dict[str, Tuple[str, str, int, int, int]] = {}
        ext = _find_child(node, "extends")
        if ext and len(ext) > 1:
            merged.update(_resolve_pins(str(ext[1]), seen))
        merged.update(_extract_pins_from_symbol(node))
        return merged

    count = 0
    con.execute("BEGIN TRANSACTION")
    try:
        for sym_name, sym_node in raw_symbols.items():
            sym_id = f"{lib_name}:{sym_name}"
            pins = _resolve_pins(sym_name, set())
            default_fp = ""
            for prop in _find_children(sym_node, "property"):
                if len(prop) > 2 and prop[1] == "Footprint":
                    default_fp = str(prop[2])
                    break
            con.execute("DELETE FROM vault_symbol_pins WHERE symbol_lib_id = ?", [sym_id])
            con.execute("DELETE FROM vault_symbols WHERE symbol_lib_id = ?", [sym_id])
            con.execute(
                "INSERT INTO vault_symbols VALUES (?, ?, ?, ?, ?, ?)",
                [sym_id, source_repo, src_sha, len(pins), default_fp, text],
            )
            for pin_num, (pin_name, elec_type, x_nm, y_nm, rot_mdeg) in sorted(pins.items()):
                con.execute(
                    "INSERT INTO vault_symbol_pins VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [sym_id, pin_num, pin_name, elec_type, x_nm, y_nm, rot_mdeg, -500, 5500, 20.0, 0.0, 0.0, "none"],
                )
            count += 1
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return count


def _parse_drill_nm(pad_node: List[Any]) -> int:
    drill = _find_child(pad_node, "drill")
    if not drill or len(drill) < 2:
        return 0
    if drill[1] == "oval" and len(drill) >= 3:
        return _mm_to_nm(drill[2])
    try:
        return _mm_to_nm(drill[1])
    except (TypeError, ValueError):
        return 0


def index_kicad_mod_text(
    con: duckdb.DuckDBPyConnection,
    lib_name: str,
    text: str,
    *,
    source_repo: str = "kicad-footprints",
) -> str:
    """Parse, validate, and transactionally upsert a `.kicad_mod` footprint."""
    fp_node = _parse_sexpr(text)
    if not fp_node or fp_node[0] != "footprint" or len(fp_node) < 2:
        raise VaultValidationError("INVALID_FOOTPRINT_SEXPR")
    fp_name = str(fp_node[1])
    fp_id = f"{lib_name}:{fp_name}"
    src_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

    crtyd_xs: List[int] = []
    crtyd_ys: List[int] = []
    has_pin1_mark = False

    for tag in ("fp_rect", "fp_line", "fp_circle", "fp_poly"):
        for item in _find_children(fp_node, tag):
            layer_node = _find_child(item, "layer")
            layer = str(layer_node[1]) if layer_node and len(layer_node) > 1 else ""
            if layer in ("F.SilkS", "F.Silkscreen", "F.Fab"):
                has_pin1_mark = True
            if layer not in ("F.CrtYd", "B.CrtYd"):
                continue
            if tag == "fp_circle":
                c_node = _find_child(item, "center")
                e_node = _find_child(item, "end")
                if c_node and e_node and len(c_node) >= 3 and len(e_node) >= 3:
                    cx, cy = _mm_to_nm(c_node[1]), _mm_to_nm(c_node[2])
                    ex, ey = _mm_to_nm(e_node[1]), _mm_to_nm(e_node[2])
                    r = int(round(math.hypot(ex - cx, ey - cy)))
                    crtyd_xs.extend([cx - r, cx + r])
                    crtyd_ys.extend([cy - r, cy + r])
            else:
                for pt_tag in ("start", "end"):
                    pt = _find_child(item, pt_tag)
                    if pt and len(pt) >= 3:
                        crtyd_xs.append(_mm_to_nm(pt[1]))
                        crtyd_ys.append(_mm_to_nm(pt[2]))
                pts = _find_child(item, "pts")
                if pts:
                    for xy in _find_children(pts, "xy"):
                        if len(xy) >= 3:
                            crtyd_xs.append(_mm_to_nm(xy[1]))
                            crtyd_ys.append(_mm_to_nm(xy[2]))

    if not crtyd_xs or not crtyd_ys:
        raise VaultValidationError(f"MISSING_COURTYARD: {fp_id} lacks F.CrtYd/B.CrtYd geometry")

    pads_raw = _find_children(fp_node, "pad")
    parsed_pads: List[Tuple[int, str, str, str, int, int, int, int, int, str]] = []
    is_tht_family = any(tok in fp_name for tok in ("PinHeader", "THT", "Radial", "JST_XH"))

    for idx, pad in enumerate(pads_raw):
        pad_num = str(pad[1]) if len(pad) > 1 else ""
        pad_type = str(pad[2]) if len(pad) > 2 else "smd"
        pad_shape = str(pad[3]) if len(pad) > 3 else "rect"
        at_node = _find_child(pad, "at")
        px = _mm_to_nm(at_node[1]) if at_node and len(at_node) > 1 else 0
        py = _mm_to_nm(at_node[2]) if at_node and len(at_node) > 2 else 0
        sz_node = _find_child(pad, "size")
        sx = _mm_to_nm(sz_node[1]) if sz_node and len(sz_node) > 1 else 0
        sy = _mm_to_nm(sz_node[2]) if sz_node and len(sz_node) > 2 else 0
        drill_nm = _parse_drill_nm(pad)
        layers_node = _find_child(pad, "layers")
        layers = [str(x) for x in layers_node[1:]] if layers_node else []

        if (pad_type in ("thru_hole", "np_thru_hole") or is_tht_family) and drill_nm < 500_000:
            raise VaultValidationError(f"THT_DRILL_MISSING: {fp_id} pad '{pad_num}' drill_nm={drill_nm}")

        parsed_pads.append((idx, pad_num, pad_type, pad_shape, px, py, sx, sy, drill_nm, json.dumps(layers)))

    # Check IPC-7351B inner copper pad gap for standard 2-pin SMD chip packages
    if len(parsed_pads) == 2 and all(p[2] == "smd" for p in parsed_pads):
        for pkg_code, (min_gap_nm, max_gap_nm) in _IPC7351_2PIN_GAP_BOUNDS_NM.items():
            if pkg_code in fp_name:
                p0, p1 = parsed_pads[0], parsed_pads[1]
                dx = abs(p1[4] - p0[4])
                inner_gap = dx - (p0[6] // 2 + p1[6] // 2)
                if inner_gap < min_gap_nm or inner_gap > max_gap_nm:
                    raise VaultValidationError(
                        f"IPC7351_PAD_GAP_VIOLATION: {fp_id} ({pkg_code}) inner_gap_nm={inner_gap} "
                        f"outside [{min_gap_nm}, {max_gap_nm}]"
                    )
                break

    unique_pins = len({p[1] for p in parsed_pads if p[1]})
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM vault_footprint_pads WHERE footprint_id = ?", [fp_id])
        con.execute("DELETE FROM vault_footprints WHERE footprint_id = ?", [fp_id])
        con.execute(
            "INSERT INTO vault_footprints VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                fp_id, source_repo, src_sha, len(parsed_pads), unique_pins,
                True, has_pin1_mark,
                min(crtyd_xs), min(crtyd_ys), max(crtyd_xs), max(crtyd_ys),
                "", "{}", text,
            ],
        )
        for p in parsed_pads:
            con.execute("INSERT INTO vault_footprint_pads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [fp_id, *p])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return fp_id
