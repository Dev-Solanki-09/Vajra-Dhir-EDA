"""Backend adapter for cli_anything.vault calling real vd_part_vault DuckDB APIs."""

from __future__ import annotations

import pathlib
from typing import Any, Dict, List

from cli_anything.vd_common.vd_harness_guard import VdGuardContext, ensure_backend_paths

ensure_backend_paths("packages/vd-daemon/src", "packages/part-vault/src")

from vd_part_vault.jlc_ingestor import seed_starter_vault  # noqa: E402
from vd_part_vault.store import PartVault, PartVaultBuilder  # noqa: E402
from vd_part_vault.vault_api import validate_pin_voltage, verify_part_pin_contract  # noqa: E402


def seed_vault_db(db_path: pathlib.Path, *, dry_run: bool = False) -> Dict[str, Any]:
    with VdGuardContext(dry_run=dry_run, command_hint="cli-anything-vault seed") as guard:
        effective_path = (guard.work_dir / pathlib.Path(db_path).name) if dry_run else pathlib.Path(db_path)
        with PartVaultBuilder(effective_path) as builder:
            inserted = seed_starter_vault(builder.con)
        return {
            "db_path": str(effective_path),
            "dry_run": dry_run,
            "inserted_count": int(inserted),
        }


def search_vault_parts(db_path: pathlib.Path, *, query: str = "", limit: int = 20) -> Dict[str, Any]:
    with VdGuardContext(command_hint="cli-anything-vault search"):
        target = pathlib.Path(db_path)
        if not target.is_file():
            raise FileNotFoundError(f"Vault DuckDB file not found: {target}")
        with PartVault(target, read_only=True) as vault:
            like = f"%{query.strip()}%"
            rows = vault.con.execute(
                """
                SELECT part_uid, mpn, manufacturer, lcsc_id, category, in_stock_qty, unit_price_usd, verified_level
                FROM vault_parts
                WHERE COALESCE(mpn, '') ILIKE ?
                   OR COALESCE(manufacturer, '') ILIKE ?
                   OR COALESCE(category, '') ILIKE ?
                   OR COALESCE(lcsc_id, '') ILIKE ?
                ORDER BY in_stock_qty DESC, part_uid ASC
                LIMIT ?
                """,
                [like, like, like, like, max(1, min(int(limit), 100))],
            ).fetchall()
            parts: List[Dict[str, Any]] = [
                {
                    "part_uid": r[0],
                    "mpn": r[1],
                    "manufacturer": r[2],
                    "lcsc_id": r[3],
                    "category": r[4],
                    "in_stock_qty": r[5],
                    "unit_price_usd": r[6],
                    "verified_level": r[7],
                }
                for r in rows
            ]
            return {"query": query, "count": len(parts), "parts": parts}


def check_pin_parity(*, symbol_pins: List[str], footprint_pads: List[str]) -> Dict[str, Any]:
    verify_part_pin_contract(symbol_pins=symbol_pins, footprint_pads=footprint_pads)
    return {"ok": True, "symbol_pins": symbol_pins, "footprint_pads": footprint_pads}


def check_pin_voltage_rating(*, applied_mv: int, abs_max_mv: int, pin_name: str = "") -> Dict[str, Any]:
    validate_pin_voltage(applied_mv=applied_mv, abs_max_mv=abs_max_mv, pin_name=pin_name)
    return {"ok": True, "applied_mv": applied_mv, "abs_max_mv": abs_max_mv, "pin": pin_name}
