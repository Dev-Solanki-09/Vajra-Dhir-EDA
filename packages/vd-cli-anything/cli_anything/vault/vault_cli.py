"""Click CLI for cli-anything-vault."""

from __future__ import annotations

import json
import pathlib
from typing import Optional

import click

from cli_anything.vd_common.repl_skin import build_repl_prompt, common_cli_options, run_repl
from cli_anything.vault.core import vault_session


def _emit(payload: dict, json_out: bool) -> None:
    click.echo(json.dumps(payload, sort_keys=True) if json_out else json.dumps(payload, indent=2, sort_keys=True))


@click.group()
def cli() -> None:
    """Vajra-Dhīr DuckDB Part Vault CLI."""


@cli.command("seed")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@common_cli_options
def seed_cmd(
    db_path: str,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = (base_rev, preview_png)
    res = vault_session.seed_vault_db(pathlib.Path(db_path), dry_run=dry_run)
    _emit(res, json_out)


@cli.command("search")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--query", default="")
@click.option("--limit", type=int, default=20)
@common_cli_options
def search_cmd(
    db_path: str,
    query: str,
    limit: int,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = (dry_run, base_rev, preview_png)
    res = vault_session.search_vault_parts(pathlib.Path(db_path), query=query, limit=limit)
    _emit(res, json_out)


@cli.command("verify-pins")
@click.option("--pins", required=True, help="Comma-separated symbol pin names.")
@click.option("--pads", required=True, help="Comma-separated footprint pad names.")
@click.option("--json", "json_out", is_flag=True, default=False)
def verify_pins_cmd(pins: str, pads: str, json_out: bool) -> None:
    pin_list = [p.strip() for p in pins.split(",") if p.strip()]
    pad_list = [p.strip() for p in pads.split(",") if p.strip()]
    try:
        res = vault_session.check_pin_parity(symbol_pins=pin_list, footprint_pads=pad_list)
        _emit(res, json_out)
    except ValueError as exc:
        _emit({"ok": False, "error": str(exc)}, json_out)
        raise click.exceptions.Exit(1) from exc


@cli.command("check-voltage")
@click.option("--applied-mv", type=int, required=True)
@click.option("--abs-max-mv", type=int, required=True)
@click.option("--pin", "pin_name", default="")
@click.option("--json", "json_out", is_flag=True, default=False)
def check_voltage_cmd(applied_mv: int, abs_max_mv: int, pin_name: str, json_out: bool) -> None:
    try:
        res = vault_session.check_pin_voltage_rating(
            applied_mv=applied_mv,
            abs_max_mv=abs_max_mv,
            pin_name=pin_name,
        )
        _emit(res, json_out)
    except ValueError as exc:
        _emit({"ok": False, "error": str(exc)}, json_out)
        raise click.exceptions.Exit(1) from exc


@cli.command("repl")
def repl_cmd() -> None:
    rc = run_repl(cli, prompt_text=build_repl_prompt(project="vault"))
    if rc != 0:
        raise click.exceptions.Exit(rc)


if __name__ == "__main__":
    cli()
