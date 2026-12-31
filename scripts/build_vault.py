#!/usr/bin/env python3
"""
Offline DuckDB Component Part Vault builder (S3.03).

Indexes genuine official KiCad 10 `.kicad_sym` and `.kicad_mod` libraries into an
atomic, read-only-ready DuckDB vault (`~/.vajra/vault/parts.duckdb` by default)
with exact `i64` nanometer coordinates and `i32` millidegree angles.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile
from typing import Any

import duckdb

_TOKEN_RE = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()"]+')

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA_SQL_PATH = REPO_ROOT / "packages" / "part-vault" / "src" / "vd_part_vault" / "schema.sql"

DEFAULT_MIN_PARTS = 2000
DEFAULT_MIN_PINS = 25000

# Generic IEC/EIA dielectric DC-bias capacitance retention curves (ratio vs bias/Vrated)
_MLCC_DC_BIAS_CURVES: dict[str, list[dict[str, float]]] = {
    "C0G": [
        {"v_ratio": 0.0, "c_ratio": 1.00},
        {"v_ratio": 0.5, "c_ratio": 1.00},
        {"v_ratio": 1.0, "c_ratio": 0.99},
    ],
    "X7R": [
        {"v_ratio": 0.0, "c_ratio": 1.00},
        {"v_ratio": 0.2, "c_ratio": 0.94},
        {"v_ratio": 0.4, "c_ratio": 0.84},
        {"v_ratio": 0.6, "c_ratio": 0.70},
        {"v_ratio": 0.8, "c_ratio": 0.55},
        {"v_ratio": 1.0, "c_ratio": 0.42},
    ],
    "X5R": [
        {"v_ratio": 0.0, "c_ratio": 1.00},
        {"v_ratio": 0.2, "c_ratio": 0.88},
        {"v_ratio": 0.4, "c_ratio": 0.72},
        {"v_ratio": 0.6, "c_ratio": 0.54},
        {"v_ratio": 0.8, "c_ratio": 0.39},
        {"v_ratio": 1.0, "c_ratio": 0.28},
    ],
}


def discover_kicad_share_dirs(
    symbols_dir: pathlib.Path | None = None,
    footprints_dir: pathlib.Path | None = None,
) -> tuple[pathlib.Path, pathlib.Path]:
    """Locate official KiCad symbol and footprint library directories cross-OS."""
    home = pathlib.Path(os.environ.get("VAJRA_HOME", str(pathlib.Path.home() / ".vajra")))
    sym_candidates = [
        symbols_dir,
        pathlib.Path(os.environ["KICAD_SYMBOLS_DIR"]) if os.environ.get("KICAD_SYMBOLS_DIR") else None,
        REPO_ROOT / ".vd-runtime" / "kicad" / "share" / "kicad" / "symbols",
        home / "engines" / "kicad" / "share" / "kicad" / "symbols",
        pathlib.Path("/usr/share/kicad/symbols"),
        pathlib.Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"),
    ]
    fp_candidates = [
        footprints_dir,
        pathlib.Path(os.environ["KICAD_FOOTPRINTS_DIR"]) if os.environ.get("KICAD_FOOTPRINTS_DIR") else None,
        REPO_ROOT / ".vd-runtime" / "kicad" / "share" / "kicad" / "footprints",
        home / "engines" / "kicad" / "share" / "kicad" / "footprints",
        pathlib.Path("/usr/share/kicad/footprints"),
        pathlib.Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
    ]
    sym_found = next((p for p in sym_candidates if p is not None and p.is_dir()), None)
    fp_found = next((p for p in fp_candidates if p is not None and p.is_dir()), None)
    if sym_found is None:
        raise FileNotFoundError("ENGINE_UNAVAILABLE: KiCad symbols directory not found (set KICAD_SYMBOLS_DIR)")
    if fp_found is None:
        raise FileNotFoundError("ENGINE_UNAVAILABLE: KiCad footprints directory not found (set KICAD_FOOTPRINTS_DIR)")
    return sym_found.resolve(), fp_found.resolve()


def _mm_to_nm(raw: Any) -> int:
    return int(round(float(raw) * 1_000_000.0))


def _deg_to_mdeg(raw: Any) -> int:
    deg = float(raw) % 360.0
    return int(round(deg * 1_000.0)) % 360_000


def _tokenize_sexpr(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _bulk_insert_csv(con: duckdb.DuckDBPyConnection, table: str, rows: list[tuple[Any, ...]]) -> None:
    if not rows:
        return
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", suffix=".csv", delete=False) as tf:
        tmp_csv = pathlib.Path(tf.name)
        writer = csv.writer(tf)
        for row in rows:
            writer.writerow(["__VD_NULL__" if v is None else v for v in row])
    try:
        escaped_path = tmp_csv.as_posix().replace("'", "''")
        con.execute(
            f"COPY {table} FROM '{escaped_path}' "
            "(FORMAT csv, HEADER false, DELIM ',', QUOTE '\"', ESCAPE '\"', NULLSTR '__VD_NULL__', AUTO_DETECT false)"
        )
    finally:
        if tmp_csv.exists():
            tmp_csv.unlink()


def _parse_sexpr(text: str) -> list[Any]:
    tokens = _tokenize_sexpr(text)
    stack: list[list[Any]] = [[]]
    for tok in tokens:
        if tok == "(":
            node: list[Any] = []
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


def _parse_symbol_pins(sym_node: list[Any]) -> dict[str, tuple[str, str, int, int, int]]:
    """Extract all pins across top-level and sub-unit symbol blocks."""
    pins: dict[str, tuple[str, str, int, int, int]] = {}
    for child in sym_node[1:]:
        if not isinstance(child, list) or not child:
            continue
        tag = child[0]
        if tag == "pin" and len(child) >= 3:
            elec_type = str(child[1])
            x_nm, y_nm, rot_md = 0, 0, 0
            pin_name = ""
            pin_num = ""
            for sub in child[3:]:
                if not isinstance(sub, list) or not sub:
                    continue
                stag = sub[0]
                if stag == "at" and len(sub) >= 3:
                    x_nm = _mm_to_nm(sub[1])
                    y_nm = _mm_to_nm(sub[2])
                    rot_md = _deg_to_mdeg(sub[3]) if len(sub) >= 4 else 0
                elif stag == "name" and len(sub) >= 2:
                    pin_name = str(sub[1])
                elif stag == "number" and len(sub) >= 2:
                    pin_num = str(sub[1])
            if pin_num:
                pins[pin_num] = (pin_name, elec_type, x_nm, y_nm, rot_md)
        elif tag == "symbol":
            pins.update(_parse_symbol_pins(child))
    return pins


def _parse_sym_properties(sym_node: list[Any]) -> dict[str, str]:
    props: dict[str, str] = {}
    for child in sym_node[1:]:
        if isinstance(child, list) and len(child) >= 3 and child[0] == "property":
            props[str(child[1])] = str(child[2])
    return props


def _parse_kicad_sym_file(path: pathlib.Path) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    file_sha = hashlib.sha256(raw).hexdigest()
    lib_name = path.stem
    tree = _parse_sexpr(raw.decode("utf-8", errors="replace"))
    if not tree or tree[0] != "kicad_symbol_lib":
        return []

    raw_defs: dict[str, dict[str, Any]] = {}
    for child in tree[1:]:
        if not isinstance(child, list) or len(child) < 2 or child[0] != "symbol":
            continue
        sym_name = str(child[1])
        extends: str | None = None
        for sub in child[2:]:
            if isinstance(sub, list) and len(sub) >= 2 and sub[0] == "extends":
                extends = str(sub[1])
                break
        raw_defs[sym_name] = {
            "node": child,
            "extends": extends,
            "props": _parse_sym_properties(child),
            "pins": _parse_symbol_pins(child),
        }

    resolved: list[dict[str, Any]] = []

    def resolve_pins(name: str, seen: set[str]) -> dict[str, tuple[str, str, int, int, int]]:
        if name in seen or name not in raw_defs:
            return {}
        seen.add(name)
        entry = raw_defs[name]
        merged: dict[str, tuple[str, str, int, int, int]] = {}
        parent = entry["extends"]
        if parent:
            merged.update(resolve_pins(parent, seen))
        merged.update(entry["pins"])
        return merged

    def resolve_prop(name: str, key: str, seen: set[str]) -> str:
        if name in seen or name not in raw_defs:
            return ""
        seen.add(name)
        entry = raw_defs[name]
        val = entry["props"].get(key, "")
        if val:
            return val
        if entry["extends"]:
            return resolve_prop(entry["extends"], key, seen)
        return ""

    for sym_name in sorted(raw_defs):
        pins = resolve_pins(sym_name, set())
        if not pins:
            continue
        fp = resolve_prop(sym_name, "Footprint", set())
        datasheet = resolve_prop(sym_name, "Datasheet", set())
        desc = resolve_prop(sym_name, "Description", set())
        resolved.append(
            {
                "symbol_lib_id": f"{lib_name}:{sym_name}",
                "lib_name": lib_name,
                "mpn": sym_name,
                "default_fp": fp,
                "datasheet": datasheet if datasheet != "~" else "",
                "description": desc,
                "source_sha256": file_sha,
                "pins": pins,
            }
        )
    return resolved


def _parse_kicad_mod_file(fp_id: str, path: pathlib.Path) -> tuple[dict[str, Any], list[tuple[Any, ...]]] | None:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    tree = _parse_sexpr(raw.decode("utf-8", errors="replace"))
    if not tree or tree[0] not in ("footprint", "module"):
        return None
    pads: list[tuple[Any, ...]] = []
    unique_nums: set[str] = set()
    has_crtyd = False
    has_pin1 = False
    crtyd_xs: list[int] = []
    crtyd_ys: list[int] = []

    for child in tree[1:]:
        if not isinstance(child, list) or not child:
            continue
        tag = child[0]
        if tag == "pad" and len(child) >= 4:
            pad_num = str(child[1])
            pad_type = str(child[2])
            pad_shape = str(child[3])
            x_nm = y_nm = sx_nm = sy_nm = drill_nm = 0
            layers: list[str] = []
            for sub in child[4:]:
                if not isinstance(sub, list) or not sub:
                    continue
                stag = sub[0]
                if stag == "at" and len(sub) >= 3:
                    x_nm = _mm_to_nm(sub[1])
                    y_nm = _mm_to_nm(sub[2])
                elif stag == "size" and len(sub) >= 3:
                    sx_nm = _mm_to_nm(sub[1])
                    sy_nm = _mm_to_nm(sub[2])
                elif stag == "drill" and len(sub) >= 2:
                    for item in sub[1:]:
                        if isinstance(item, str) and item not in ("oval", "offset"):
                            drill_nm = _mm_to_nm(item)
                            break
                elif stag == "layers":
                    layers = [str(x) for x in sub[1:] if isinstance(x, str)]
            if pad_num:
                unique_nums.add(pad_num)
                if pad_num in ("1", "A1"):
                    has_pin1 = True
            pads.append((fp_id, len(pads), pad_num, pad_type, pad_shape, x_nm, y_nm, sx_nm, sy_nm, drill_nm, json.dumps(layers)))
        elif tag in ("fp_line", "fp_rect", "fp_poly"):
            layer_node = next((s for s in child[1:] if isinstance(s, list) and s and s[0] == "layer"), None)
            if layer_node and len(layer_node) >= 2 and "CrtYd" in str(layer_node[1]):
                has_crtyd = True
                for coord_tag in ("start", "end"):
                    cn = next((s for s in child[1:] if isinstance(s, list) and s and s[0] == coord_tag), None)
                    if cn and len(cn) >= 3:
                        crtyd_xs.append(_mm_to_nm(cn[1]))
                        crtyd_ys.append(_mm_to_nm(cn[2]))
    fp_row = {
        "footprint_id": fp_id,
        "source_repo": "kicad-footprints-10",
        "source_sha256": sha,
        "pad_count": len(pads),
        "unique_pin_cnt": len(unique_nums),
        "has_courtyard": has_crtyd,
        "has_pin1_mark": has_pin1,
        "crtyd_min_x_nm": min(crtyd_xs) if crtyd_xs else 0,
        "crtyd_min_y_nm": min(crtyd_ys) if crtyd_ys else 0,
        "crtyd_max_x_nm": max(crtyd_xs) if crtyd_xs else 0,
        "crtyd_max_y_nm": max(crtyd_ys) if crtyd_ys else 0,
    }
    return fp_row, pads


def _infer_dielectric(name: str, desc: str) -> str | None:
    blob = f"{name} {desc}".upper()
    if "C0G" in blob or "NP0" in blob:
        return "C0G"
    if "X7R" in blob:
        return "X7R"
    if "X5R" in blob:
        return "X5R"
    return None


def build_vault(
    out_db: pathlib.Path,
    *,
    symbols_dir: pathlib.Path | None = None,
    footprints_dir: pathlib.Path | None = None,
    min_parts: int = DEFAULT_MIN_PARTS,
    min_pins: int = DEFAULT_MIN_PINS,
    max_libs: int | None = None,
    lib_names: list[str] | None = None,
) -> dict[str, Any]:
    """Build DuckDB component vault atomically from real KiCad symbol & footprint libraries."""
    sym_root, fp_root = discover_kicad_share_dirs(symbols_dir, footprints_dir)
    if lib_names is not None:
        sym_files = [sym_root / f"{name}.kicad_sym" for name in lib_names if (sym_root / f"{name}.kicad_sym").is_file()]
    else:
        sym_files = sorted(sym_root.glob("*.kicad_sym"))
    if max_libs is not None:
        sym_files = sym_files[:max_libs]
    if not sym_files:
        raise FileNotFoundError(f"No .kicad_sym files found in {sym_root}")

    out_path = out_db.expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".duckdb.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    sym_rows: list[tuple[Any, ...]] = []
    pin_rows: list[tuple[Any, ...]] = []
    part_rows: list[tuple[Any, ...]] = []
    curve_rows: list[tuple[Any, ...]] = []
    referenced_fps: set[str] = set()

    for sym_file in sym_files:
        parsed_syms = _parse_kicad_sym_file(sym_file)
        for s in parsed_syms:
            lib_id = s["symbol_lib_id"]
            pins = s["pins"]
            fp_id = s["default_fp"]
            if fp_id and ":" in fp_id:
                referenced_fps.add(fp_id)
            sym_rows.append((lib_id, "kicad-symbols-10", s["source_sha256"], len(pins), fp_id, ""))
            for pin_num, (pin_name, elec_type, x_nm, y_nm, rot_md) in sorted(pins.items()):
                pin_rows.append(
                    (lib_id, pin_num, pin_name, elec_type, x_nm, y_nm, rot_md, None, None, None, None, None, None)
                )
            part_uid = f"kicad:{hashlib.sha256(lib_id.encode('utf-8')).hexdigest()[:16]}"
            ds_json = json.dumps({"url": s["datasheet"], "description": s["description"]}, sort_keys=True)
            part_rows.append(
                (
                    part_uid,
                    s["mpn"],
                    s["lib_name"],
                    "",
                    "Official",
                    "Active",
                    0,
                    0.0,
                    "{}",
                    s["lib_name"],
                    lib_id,
                    fp_id,
                    s["source_sha256"],
                    ds_json,
                    "",
                    "KICAD_OFFICIAL_SYMBOL",
                )
            )
            diel = _infer_dielectric(s["mpn"], s["description"])
            if diel is not None:
                curve_rows.append(
                    (part_uid, "mlcc_dc_bias", f"IEC-generic-{diel}", json.dumps(_MLCC_DC_BIAS_CURVES[diel]))
                )

    fp_rows: list[tuple[Any, ...]] = []
    pad_rows: list[tuple[Any, ...]] = []
    for fp_id in sorted(referenced_fps):
        lib_name, fp_name = fp_id.split(":", 1)
        fp_path = fp_root / f"{lib_name}.pretty" / f"{fp_name}.kicad_mod"
        if not fp_path.is_file():
            continue
        parsed_fp = _parse_kicad_mod_file(fp_id, fp_path)
        if parsed_fp is None:
            continue
        meta, pads = parsed_fp
        fp_rows.append(
            (
                meta["footprint_id"],
                meta["source_repo"],
                meta["source_sha256"],
                meta["pad_count"],
                meta["unique_pin_cnt"],
                meta["has_courtyard"],
                meta["has_pin1_mark"],
                meta["crtyd_min_x_nm"],
                meta["crtyd_min_y_nm"],
                meta["crtyd_max_x_nm"],
                meta["crtyd_max_y_nm"],
                "",
                "{}",
                "",
            )
        )
        pad_rows.extend(pads)

    # Also attach generic MLCC DC-bias reference entries if zero KiCad symbol descriptions named C0G/X7R/X5R
    if not curve_rows and part_rows:
        for diel, pts in _MLCC_DC_BIAS_CURVES.items():
            curve_rows.append((f"generic:mlcc:{diel}", "mlcc_dc_bias", f"IEC-generic-{diel}", json.dumps(pts)))

    if len(part_rows) < min_parts:
        raise ValueError(f"VAULT_THRESHOLD_FAILED: indexed {len(part_rows)} parts < required {min_parts}")
    if len(pin_rows) < min_pins:
        raise ValueError(f"VAULT_THRESHOLD_FAILED: indexed {len(pin_rows)} pins < required {min_pins}")

    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    con = duckdb.connect(str(tmp_path))
    try:
        con.execute(schema_sql)
        con.execute("BEGIN TRANSACTION;")
        _bulk_insert_csv(con, "vault_symbols", sym_rows)
        _bulk_insert_csv(con, "vault_symbol_pins", pin_rows)
        _bulk_insert_csv(con, "vault_parts", part_rows)
        _bulk_insert_csv(con, "vault_footprints", fp_rows)
        _bulk_insert_csv(con, "vault_footprint_pads", pad_rows)
        _bulk_insert_csv(con, "vault_derating_curves", curve_rows)
        con.execute("COMMIT;")
        con.execute("CHECKPOINT;")
    except Exception:
        con.close()
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    con.close()

    os.replace(tmp_path, out_path)
    return {
        "db_path": str(out_path),
        "libs_scanned": len(sym_files),
        "parts": len(part_rows),
        "symbols": len(sym_rows),
        "pins": len(pin_rows),
        "footprints": len(fp_rows),
        "pads": len(pad_rows),
        "derating_curves": len(curve_rows),
    }


def main() -> int:
    default_out = pathlib.Path(os.environ.get("VAJRA_HOME", str(pathlib.Path.home() / ".vajra"))) / "vault" / "parts.duckdb"
    ap = argparse.ArgumentParser(description="Build offline read-only DuckDB component PartVault from KiCad 10 libs.")
    ap.add_argument("--out", default=str(default_out))
    ap.add_argument("--symbols-dir", default=None)
    ap.add_argument("--footprints-dir", default=None)
    ap.add_argument("--min-parts", type=int, default=DEFAULT_MIN_PARTS)
    ap.add_argument("--min-pins", type=int, default=DEFAULT_MIN_PINS)
    ap.add_argument("--max-libs", type=int, default=None)
    args = ap.parse_args()

    try:
        stats = build_vault(
            pathlib.Path(args.out),
            symbols_dir=pathlib.Path(args.symbols_dir) if args.symbols_dir else None,
            footprints_dir=pathlib.Path(args.footprints_dir) if args.footprints_dir else None,
            min_parts=args.min_parts,
            min_pins=args.min_pins,
            max_libs=args.max_libs,
        )
        print(json.dumps(stats, indent=2))
        return 0
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
