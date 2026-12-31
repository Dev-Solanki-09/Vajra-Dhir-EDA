"""Core tests for cli_anything.vault backend integration (PartVault DuckDB)."""

from __future__ import annotations

import json
import pathlib
from click.testing import CliRunner


def test_vault_seed_search_pin_parity_and_overvoltage(tmp_path: pathlib.Path) -> None:
    from cli_anything.vault.vault_cli import cli

    vault_db = tmp_path / "vault.duckdb"
    runner = CliRunner()

    res_seed = runner.invoke(cli, ["seed", "--db", str(vault_db), "--json"])
    assert res_seed.exit_code == 0, res_seed.output
    assert json.loads(res_seed.output)["inserted_count"] >= 1000

    res_search = runner.invoke(cli, ["search", "--db", str(vault_db), "--query", "STM32", "--json"])
    assert res_search.exit_code == 0, res_search.output
    hits = json.loads(res_search.output)["parts"]
    assert isinstance(hits, list)

    res_pins = runner.invoke(cli, ["verify-pins", "--pins", "1,2", "--pads", "1,2,EP1", "--json"])
    assert res_pins.exit_code == 0, res_pins.output
    assert json.loads(res_pins.output)["ok"] is True

    res_ov = runner.invoke(
        cli,
        ["check-voltage", "--applied-mv", "5500", "--abs-max-mv", "4000", "--pin", "VDD", "--json"],
    )
    assert res_ov.exit_code != 0
    assert "ERR_OVERVOLTAGE_PIN" in res_ov.output
