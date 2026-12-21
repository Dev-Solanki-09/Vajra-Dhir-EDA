"""Starter Part Vault builder & immutable per-project `project.parts.lock.json` snapshotter."""

from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any, Dict, Iterable, List, Optional

import duckdb

from .store import PartVault, PartVaultBuilder

LOCKFILE_NAME = "project.parts.lock.json"
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_STARTER_KG = _REPO_ROOT / "fixtures" / "starter-kg" / "starter_kg.duckdb"
DEFAULT_VAULT_DB = _REPO_ROOT / ".vd-cache" / "part_vault.duckdb"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_starter_part_vault(
    db_path: str | pathlib.Path = DEFAULT_VAULT_DB,
    *,
    starter_kg_path: Optional[str | pathlib.Path] = None,
) -> Dict[str, int]:
    """
    Build and atomically persist `part_vault.duckdb` from `fixtures/starter-kg/starter_kg.duckdb`.
    """
    kg_path = pathlib.Path(starter_kg_path) if starter_kg_path is not None else DEFAULT_STARTER_KG
    if not kg_path.is_file():
        raise FileNotFoundError(f"Starter KG DuckDB not found: {kg_path}")

    src = duckdb.connect(str(kg_path), read_only=True)
    try:
        parts = src.execute(
            "SELECT lcsc_id, mpn, manufacturer, category, package, description, feeder_type, stock_qty, price_usd "
            "FROM kg_parts ORDER BY lcsc_id"
        ).fetchall()
        pins = src.execute(
            "SELECT mpn, pin_num, pin_name, electrical_type, v_max FROM kg_pins ORDER BY mpn, pin_num"
        ).fetchall()
        errata = src.execute("SELECT * FROM kg_silicon_errata").fetchall()
    finally:
        src.close()

    pins_by_mpn: Dict[str, List[tuple[Any, ...]]] = {}
    for row in pins:
        pins_by_mpn.setdefault(str(row[0]), []).append(row)

    with PartVaultBuilder(db_path) as builder:
        builder.con.execute("DELETE FROM vault_parts")
        builder.con.execute("DELETE FROM vault_symbols")
        builder.con.execute("DELETE FROM vault_symbol_pins")
        builder.con.execute("DELETE FROM vault_footprints")

        sym_seen: set[str] = set()
        fp_seen: set[str] = set()
        sym_count = 0
        pin_count = 0

        for lcsc_id, mpn, mfr, category, package, desc, feeder_type, stock_qty, price_usd in parts:
            lcsc = str(lcsc_id or "")
            mpn_s = str(mpn or lcsc)
            pkg_s = str(package or "UNKNOWN")
            sym_id = f"VD:{mpn_s}"
            fp_id = f"VD:{pkg_s}"
            part_uid = f"lcsc:{lcsc}" if lcsc else f"mpn:{mpn_s}"
            mpn_pins = pins_by_mpn.get(mpn_s, [])

            if sym_id not in sym_seen:
                sym_seen.add(sym_id)
                raw_sym = f"(symbol \"{sym_id}\" (pin_count {len(mpn_pins)}))"
                builder.con.execute(
                    "INSERT INTO vault_symbols (symbol_lib_id, source_repo, source_sha256, pin_count, default_fp, raw_sexpr) "
                    "VALUES (?, 'starter-kg', ?, ?, ?, ?)",
                    (sym_id, _sha256_text(raw_sym), len(mpn_pins), fp_id, raw_sym),
                )
                sym_count += 1
                for _, pin_num, pin_name, elec_type, v_max in mpn_pins:
                    abs_max_mv = int(round(float(v_max or 3.6) * 1000.0))
                    builder.con.execute(
                        "INSERT INTO vault_symbol_pins "
                        "(symbol_lib_id, pin_number, pin_name, elec_type, x_nm, y_nm, rot_mdeg, abs_min_mv, abs_max_mv, max_current_ma, requires_cap_nf, internal_rd_ohm, pull_bias) "
                        "VALUES (?, ?, ?, ?, 0, 0, 0, -300, ?, 0.0, 0.0, 0.0, 'none')",
                        (sym_id, str(pin_num), str(pin_name or pin_num), str(elec_type or "passive"), abs_max_mv),
                    )
                    pin_count += 1

            if fp_id not in fp_seen:
                fp_seen.add(fp_id)
                raw_fp = f"(footprint \"{fp_id}\")"
                builder.con.execute(
                    "INSERT INTO vault_footprints "
                    "(footprint_id, source_repo, source_sha256, pad_count, unique_pin_cnt, has_courtyard, has_pin1_mark, crtyd_min_x_nm, crtyd_min_y_nm, crtyd_max_x_nm, crtyd_max_y_nm, step_rel_path, step_offset_json, raw_sexpr) "
                    "VALUES (?, 'starter-kg', ?, ?, ?, true, true, -1000000, -1000000, 1000000, 1000000, '', '{}', ?)",
                    (fp_id, _sha256_text(raw_fp), len(mpn_pins), len(mpn_pins), raw_fp),
                )

            ds_sha = _sha256_text(f"{mpn_s}:{mfr}:{desc}")
            builder.con.execute(
                "INSERT INTO vault_parts "
                "(part_uid, mpn, manufacturer, lcsc_id, jlc_part_class, lifecycle_status, in_stock_qty, unit_price_usd, distributor_json, category, symbol_lib_id, footprint_id, datasheet_sha256, datasheet_json, spice_model_ref, verified_level) "
                "VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, ?, '{}', ?, ?, ?, ?, '{}', '', 'starter')",
                (
                    part_uid,
                    mpn_s,
                    str(mfr or ""),
                    lcsc,
                    str(feeder_type or "Extended"),
                    int(stock_qty or 0),
                    float(price_usd or 0.0),
                    str(category or "misc"),
                    sym_id,
                    fp_id,
                    ds_sha,
                ),
            )

    return {
        "parts_count": len(parts),
        "symbols_count": sym_count,
        "pins_count": pin_count,
        "footprints_count": len(fp_seen),
        "errata_seen": len(errata),
    }


def write_project_parts_lockfile(
    project_dir: str | pathlib.Path,
    part_uids: Iterable[str],
    vault: PartVault,
) -> pathlib.Path:
    """Freeze exact symbol/footprint/datasheet SHA-256 & pin contracts into `project.parts.lock.json`."""
    pdir = pathlib.Path(project_dir)
    pdir.mkdir(parents=True, exist_ok=True)
    frozen: Dict[str, Dict[str, Any]] = {}

    for uid in sorted({str(u).strip() for u in part_uids if str(u).strip()}):
        prow = vault.con.execute(
            "SELECT part_uid, mpn, manufacturer, symbol_lib_id, footprint_id, datasheet_sha256, lifecycle_status, unit_price_usd "
            "FROM vault_parts WHERE part_uid = ?",
            (uid,),
        ).fetchone()
        if prow is None:
            raise ValueError(f"Part '{uid}' not found in PartVault")
        _, mpn, mfr, sym_id, fp_id, ds_sha, lifecycle, price_usd = prow
        sym_row = vault.con.execute(
            "SELECT source_sha256 FROM vault_symbols WHERE symbol_lib_id = ?",
            (sym_id,),
        ).fetchone()
        fp_row = vault.con.execute(
            "SELECT source_sha256, step_rel_path FROM vault_footprints WHERE footprint_id = ?",
            (fp_id,),
        ).fetchone()
        pin_rows = vault.con.execute(
            "SELECT pin_number, abs_max_mv FROM vault_symbol_pins WHERE symbol_lib_id = ? ORDER BY pin_number",
            (sym_id,),
        ).fetchall()
        frozen[uid] = {
            "part_uid": uid,
            "mpn": str(mpn or ""),
            "manufacturer": str(mfr or ""),
            "symbol_lib_id": str(sym_id or ""),
            "symbol_sha256": str(sym_row[0]) if sym_row else "",
            "footprint_id": str(fp_id or ""),
            "footprint_sha256": str(fp_row[0]) if fp_row else "",
            "step_rel_path": str(fp_row[1]) if fp_row else "",
            "datasheet_sha256": str(ds_sha or ""),
            "lifecycle_status": str(lifecycle or ""),
            "unit_price_usd": float(price_usd or 0.0),
            "abs_max_mv_by_pin": {str(p[0]): int(p[1]) for p in pin_rows},
        }

    payload = {"schema_version": "1.0.0", "parts": frozen}
    out_path = pdir / LOCKFILE_NAME
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out_path


def verify_project_parts_lockfile(
    project_dir: str | pathlib.Path,
    vault: PartVault,
) -> Dict[str, Any]:
    """Compare frozen `project.parts.lock.json` digests against the active `PartVault`."""
    lock_path = pathlib.Path(project_dir) / LOCKFILE_NAME
    if not lock_path.is_file():
        return {"ok": False, "error": "LOCKFILE_MISSING", "drifted_part_uids": [], "missing_part_uids": []}

    data = json.loads(lock_path.read_text(encoding="utf-8"))
    parts = data.get("parts") or {}
    drifted: List[str] = []
    missing: List[str] = []

    for uid, entry in sorted(parts.items()):
        prow = vault.con.execute(
            "SELECT symbol_lib_id, footprint_id, datasheet_sha256 FROM vault_parts WHERE part_uid = ?",
            (uid,),
        ).fetchone()
        if prow is None:
            missing.append(uid)
            continue
        sym_id, fp_id, ds_sha = prow
        sym_row = vault.con.execute(
            "SELECT source_sha256 FROM vault_symbols WHERE symbol_lib_id = ?",
            (sym_id,),
        ).fetchone()
        fp_row = vault.con.execute(
            "SELECT source_sha256 FROM vault_footprints WHERE footprint_id = ?",
            (fp_id,),
        ).fetchone()
        actual_sym = str(sym_row[0]) if sym_row else ""
        actual_fp = str(fp_row[0]) if fp_row else ""
        if (
            actual_sym != str(entry.get("symbol_sha256") or "")
            or actual_fp != str(entry.get("footprint_sha256") or "")
            or str(ds_sha or "") != str(entry.get("datasheet_sha256") or "")
        ):
            drifted.append(uid)

    return {
        "ok": not drifted and not missing,
        "checked_count": len(parts),
        "drifted_part_uids": drifted,
        "missing_part_uids": missing,
    }
