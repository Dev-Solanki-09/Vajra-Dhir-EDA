"""Strictly read-only DuckDB PartVault reader with pin-parity enforcement (S3.03)."""

from __future__ import annotations

import json
import os
import pathlib
from typing import Any

import duckdb


class VaultError(ValueError):
    """Raised on missing vault entities, parity mismatches, or invalid queries."""


def default_vault_path() -> pathlib.Path:
    home = pathlib.Path(os.environ.get("VAJRA_HOME", str(pathlib.Path.home() / ".vajra")))
    return (home / "vault" / "parts.duckdb").resolve()


class VaultReader:
    """Concurrent-safe `read_only=True` DuckDB PartVault client (zero RW lock contention)."""

    def __init__(self, db_path: pathlib.Path | None = None) -> None:
        self.db_path = (db_path or default_vault_path()).expanduser().resolve()
        if not self.db_path.is_file():
            raise FileNotFoundError(f"ENGINE_UNAVAILABLE: PartVault DuckDB not found at {self.db_path}")
        self._con = duckdb.connect(str(self.db_path), read_only=True)

    def close(self) -> None:
        self._con.close()

    def __enter__(self) -> VaultReader:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def stats(self) -> dict[str, int]:
        def _cnt(tbl: str) -> int:
            row = self._con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
            return int(row[0]) if row else 0

        return {
            "parts": _cnt("vault_parts"),
            "symbols": _cnt("vault_symbols"),
            "pins": _cnt("vault_symbol_pins"),
            "footprints": _cnt("vault_footprints"),
            "pads": _cnt("vault_footprint_pads"),
            "derating_curves": _cnt("vault_derating_curves"),
        }

    def search_parts(self, query: str, *, limit: int = 25) -> list[dict[str, Any]]:
        q = f"%{query.strip()}%"
        rows = self._con.execute(
            "SELECT part_uid, mpn, manufacturer, category, symbol_lib_id, footprint_id, verified_level "
            "FROM vault_parts WHERE mpn ILIKE ? OR symbol_lib_id ILIKE ? OR category ILIKE ? "
            "ORDER BY mpn ASC LIMIT ?",
            [q, q, q, max(1, min(int(limit), 500))],
        ).fetchall()
        cols = ("part_uid", "mpn", "manufacturer", "category", "symbol_lib_id", "footprint_id", "verified_level")
        return [dict(zip(cols, r, strict=True)) for r in rows]

    def get_symbol_pins(self, symbol_lib_id: str) -> list[dict[str, Any]]:
        rows = self._con.execute(
            "SELECT pin_number, pin_name, elec_type, x_nm, y_nm, rot_mdeg "
            "FROM vault_symbol_pins WHERE symbol_lib_id = ? ORDER BY pin_number ASC",
            [symbol_lib_id],
        ).fetchall()
        cols = ("pin_number", "pin_name", "elec_type", "x_nm", "y_nm", "rot_mdeg")
        return [dict(zip(cols, r, strict=True)) for r in rows]

    def get_footprint_pads(self, footprint_id: str) -> list[dict[str, Any]]:
        rows = self._con.execute(
            "SELECT pad_index, pad_number, pad_type, pad_shape, x_nm, y_nm, size_x_nm, size_y_nm, drill_nm, layers_json "
            "FROM vault_footprint_pads WHERE footprint_id = ? ORDER BY pad_index ASC",
            [footprint_id],
        ).fetchall()
        cols = (
            "pad_index",
            "pad_number",
            "pad_type",
            "pad_shape",
            "x_nm",
            "y_nm",
            "size_x_nm",
            "size_y_nm",
            "drill_nm",
            "layers_json",
        )
        return [dict(zip(cols, r, strict=True)) for r in rows]

    def find_symbol_with_matching_footprint(self, *, min_pins: int = 4) -> tuple[str, str] | None:
        """Return a real symbol_lib_id / footprint_id pair whose unique pin sets match 1:1."""
        rows = self._con.execute(
            "SELECT s.symbol_lib_id, s.default_fp "
            "FROM vault_symbols s "
            "JOIN vault_footprints f ON f.footprint_id = s.default_fp "
            "WHERE s.pin_count >= ? AND s.pin_count = f.unique_pin_cnt "
            "ORDER BY s.pin_count ASC, s.symbol_lib_id ASC LIMIT 20",
            [int(min_pins)],
        ).fetchall()
        for sym_id, fp_id in rows:
            sym_nums = {p["pin_number"] for p in self.get_symbol_pins(str(sym_id))}
            pad_nums = {p["pad_number"] for p in self.get_footprint_pads(str(fp_id)) if p["pad_number"]}
            if sym_nums == pad_nums and len(sym_nums) >= min_pins:
                return str(sym_id), str(fp_id)
        return None

    def verify_pin_parity(
        self,
        symbol_lib_id: str,
        footprint_id: str,
        *,
        expected_pin_names: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Fail closed with PIN_PARITY_MISMATCH if symbol pins, footprint pads, or pin names diverge."""
        sym_pins = self.get_symbol_pins(symbol_lib_id)
        if not sym_pins:
            raise VaultError(f"PIN_PARITY_MISMATCH: symbol '{symbol_lib_id}' not found or has 0 pins")
        fp_pads = self.get_footprint_pads(footprint_id)
        if not fp_pads:
            raise VaultError(f"PIN_PARITY_MISMATCH: footprint '{footprint_id}' not found or has 0 pads")

        sym_nums = {str(p["pin_number"]) for p in sym_pins}
        pad_nums = {str(p["pad_number"]) for p in fp_pads if str(p["pad_number"])}
        missing_in_fp = sorted(sym_nums - pad_nums)
        extra_in_fp = sorted(pad_nums - sym_nums)
        if missing_in_fp or extra_in_fp:
            raise VaultError(
                f"PIN_PARITY_MISMATCH: {symbol_lib_id} vs {footprint_id} "
                f"missing_in_fp={missing_in_fp} extra_in_fp={extra_in_fp}"
            )

        if expected_pin_names is not None:
            actual_names = {str(p["pin_number"]): str(p["pin_name"]) for p in sym_pins}
            mismatches = [
                f"pin {pin}: expected '{exp}' got '{actual_names.get(pin)}'"
                for pin, exp in sorted(expected_pin_names.items())
                if actual_names.get(pin) != exp
            ]
            if mismatches:
                raise VaultError(
                    f"PIN_PARITY_MISMATCH: {symbol_lib_id} pin-name divergence: {'; '.join(mismatches)}"
                )

        return {
            "ok": True,
            "symbol_lib_id": symbol_lib_id,
            "footprint_id": footprint_id,
            "pin_count": len(sym_nums),
        }

    def get_derating_curve(self, part_uid: str, curve_kind: str = "mlcc_dc_bias") -> dict[str, Any] | None:
        row = self._con.execute(
            "SELECT provenance, points_json FROM vault_derating_curves WHERE part_uid = ? AND curve_kind = ?",
            [part_uid, curve_kind],
        ).fetchone()
        if not row:
            return None
        return {
            "part_uid": part_uid,
            "curve_kind": curve_kind,
            "provenance": str(row[0]),
            "points": json.loads(str(row[1])),
        }
