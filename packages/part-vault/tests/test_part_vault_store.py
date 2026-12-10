import pathlib
import threading

import duckdb
import pytest


def test_part_vault_concurrent_readers_and_memory_limit(tmp_path: pathlib.Path):
    from vd_part_vault.store import PartVault, PartVaultBuilder

    db_path = tmp_path / "vault.duckdb"
    with PartVaultBuilder(db_path) as builder:
        builder.con.execute(
            "INSERT INTO vault_symbols VALUES (?, ?, ?, ?, ?, ?)",
            ["Device:R", "kicad-symbols", "abc123", 2, "Resistor_SMD:R_0603_1608Metric", "(symbol \"R\")"],
        )

    errors: list[Exception] = []

    def _reader() -> None:
        try:
            with PartVault(db_path, read_only=True) as vault:
                rows = vault.con.execute("SELECT symbol_lib_id, pin_count FROM vault_symbols").fetchall()
                assert rows == [("Device:R", 2)]
                mem_row = vault.con.execute("SELECT current_setting('memory_limit')").fetchone()
                assert mem_row is not None
                mem_str = str(mem_row[0]).upper()
                assert "256" in mem_str or "244" in mem_str or "268435456" in mem_str
        except Exception as exc:  # pragma: no cover - captured for assertion
            errors.append(exc)

    threads = [threading.Thread(target=_reader) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"Concurrent read_only readers failed: {errors}"


def test_part_vault_read_only_rejects_insert(tmp_path: pathlib.Path):
    from vd_part_vault.store import PartVault, PartVaultBuilder

    db_path = tmp_path / "vault_ro.duckdb"
    with PartVaultBuilder(db_path):
        pass

    with PartVault(db_path, read_only=True) as vault:
        with pytest.raises(duckdb.InvalidInputException):
            vault.con.execute(
                "INSERT INTO vault_symbols VALUES (?, ?, ?, ?, ?, ?)",
                ["Device:C", "kicad-symbols", "def456", 2, "", "(symbol \"C\")"],
            )


def test_part_vault_builder_atomic_swap_preserves_old_db_on_failure(tmp_path: pathlib.Path):
    from vd_part_vault.store import PartVault, PartVaultBuilder

    db_path = tmp_path / "vault_swap.duckdb"
    with PartVaultBuilder(db_path) as builder:
        builder.con.execute(
            "INSERT INTO vault_symbols VALUES (?, ?, ?, ?, ?, ?)",
            ["Device:R", "kicad-symbols", "v1", 2, "", "(symbol \"R\")"],
        )

    with pytest.raises(RuntimeError, match="boom"):
        with PartVaultBuilder(db_path) as builder:
            builder.con.execute(
                "INSERT INTO vault_symbols VALUES (?, ?, ?, ?, ?, ?)",
                ["Device:L", "kicad-symbols", "v2", 2, "", "(symbol \"L\")"],
            )
            raise RuntimeError("boom")

    with PartVault(db_path, read_only=True) as vault:
        rows = vault.con.execute("SELECT symbol_lib_id FROM vault_symbols").fetchall()
        assert rows == [("Device:R",)]
