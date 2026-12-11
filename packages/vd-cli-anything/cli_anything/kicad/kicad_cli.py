"""Click CLI for cli-anything-kicad."""

from __future__ import annotations

import json
import pathlib
from typing import Optional

import click

from cli_anything.vd_common.repl_skin import build_repl_prompt, common_cli_options, run_repl
from cli_anything.kicad.core import kicad_session


def _emit(payload: dict, json_out: bool) -> None:
    click.echo(json.dumps(payload, sort_keys=True) if json_out else json.dumps(payload, indent=2, sort_keys=True))


@click.group()
def cli() -> None:
    """Vajra-Dhīr KiCad 10 3-channel bridge CLI."""


@cli.command("status")
@click.option("--cas-dir", default=".vd-dev/cas", type=click.Path(file_okay=False))
@common_cli_options
def status_cmd(
    cas_dir: str,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = (dry_run, base_rev, preview_png)
    res = kicad_session.bridge_status(pathlib.Path(cas_dir))
    _emit(res, json_out)


@cli.command("probe-ipc")
@click.option("--timeout-ms", type=int, default=250)
@click.option("--json", "json_out", is_flag=True, default=False)
def probe_ipc_cmd(timeout_ms: int, json_out: bool) -> None:
    res = kicad_session.ipc_probe(timeout_ms=timeout_ms)
    _emit(res, json_out)


def _run_or_emit_error(fn, json_out: bool) -> None:
    try:
        res = fn()
        _emit(res, json_out)
    except (FileNotFoundError, RuntimeError) as exc:
        _emit({"success": False, "error": str(exc)}, json_out)
        raise click.exceptions.Exit(1) from exc


@cli.command("erc")
@click.option("--sch", "sch_path", required=True, type=click.Path(dir_okay=False))
@click.option("--cas-dir", default=".vd-dev/cas", type=click.Path(file_okay=False))
@common_cli_options
def erc_cmd(
    sch_path: str,
    cas_dir: str,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = (dry_run, base_rev, preview_png)
    _run_or_emit_error(lambda: kicad_session.run_sch_erc(pathlib.Path(sch_path), pathlib.Path(cas_dir)), json_out)


@cli.command("drc")
@click.option("--pcb", "pcb_path", required=True, type=click.Path(dir_okay=False))
@click.option("--cas-dir", default=".vd-dev/cas", type=click.Path(file_okay=False))
@common_cli_options
def drc_cmd(
    pcb_path: str,
    cas_dir: str,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = (dry_run, base_rev, preview_png)
    _run_or_emit_error(lambda: kicad_session.run_pcb_drc(pathlib.Path(pcb_path), pathlib.Path(cas_dir)), json_out)


@cli.command("export-step")
@click.option("--pcb", "pcb_path", required=True, type=click.Path(dir_okay=False))
@click.option("--out", "out_path", default=None, type=click.Path(dir_okay=False))
@click.option("--cas-dir", default=".vd-dev/cas", type=click.Path(file_okay=False))
@common_cli_options
def export_step_cmd(
    pcb_path: str,
    out_path: Optional[str],
    cas_dir: str,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = (dry_run, base_rev, preview_png)
    target_out = pathlib.Path(out_path) if out_path else None
    _run_or_emit_error(
        lambda: kicad_session.export_pcb_step(pathlib.Path(pcb_path), pathlib.Path(cas_dir), out_path=target_out),
        json_out,
    )


@cli.command("repl")
def repl_cmd() -> None:
    rc = run_repl(cli, prompt_text=build_repl_prompt(project="kicad"))
    if rc != 0:
        raise click.exceptions.Exit(rc)


if __name__ == "__main__":
    cli()
