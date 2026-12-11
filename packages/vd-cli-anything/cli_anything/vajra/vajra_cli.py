"""Click CLI for cli-anything-vajra."""

from __future__ import annotations

import json
import pathlib
from typing import Optional

import click

from cli_anything.vd_common.human_bridge import emit_preview_sidecar
from cli_anything.vd_common.repl_skin import build_repl_prompt, common_cli_options, run_repl
from cli_anything.vd_common.vd_harness_guard import VdGuardContext
from cli_anything.vajra.core import board_session


def _emit(payload: dict, json_out: bool) -> None:
    if json_out:
        click.echo(json.dumps(payload, sort_keys=True))
    else:
        click.echo(json.dumps(payload, indent=2, sort_keys=True))


@click.group()
def cli() -> None:
    """Vajra-Dhīr HW-IR & single-writer broker CLI."""


@cli.command("init-board")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--seed/--no-seed", default=True)
@click.option("--json", "json_out", is_flag=True, default=False)
def init_board_cmd(db_path: str, seed: bool, json_out: bool) -> None:
    res = board_session.init_board_db(pathlib.Path(db_path), seed=seed)
    _emit(res, json_out)


@cli.command("summary")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@common_cli_options
def summary_cmd(
    db_path: str,
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    _ = preview_png
    res = board_session.get_board_summary(pathlib.Path(db_path), base_rev=base_rev, dry_run=dry_run)
    _emit(res, json_out)


@cli.command("commit")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--ops-json", default="[]")
@click.option("--summary", default="cli-anything-vajra patch")
@click.option("--actor", type=click.Choice(["agent", "human"]), default=None, help="Requested actor (clamped to agent unless --human-token verifies).")
@click.option("--human-token", default=None, help="Daemon-issued human session token (required for human authority).")
@common_cli_options
def commit_cmd(
    db_path: str,
    ops_json: str,
    summary: str,
    actor: Optional[str],
    human_token: Optional[str],
    json_out: bool,
    dry_run: bool,
    base_rev: Optional[int],
    preview_png: Optional[str],
) -> None:
    ops = json.loads(ops_json)
    res = board_session.commit_board_ops(
        pathlib.Path(db_path),
        ops=ops,
        summary=summary,
        base_rev=base_rev,
        dry_run=dry_run,
        actor=actor,
        human_token=human_token,
    )
    emit_preview_sidecar(preview_png, project="vajra", summary=res)
    _emit(res, json_out)
    if int(res.get("http_status", 200)) >= 400:
        raise click.exceptions.Exit(1)


@cli.command("undo")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--json", "json_out", is_flag=True, default=False)
def undo_cmd(db_path: str, json_out: bool) -> None:
    res = board_session.undo_redo_board(pathlib.Path(db_path), redo=False)
    _emit(res, json_out)


@cli.command("redo")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--json", "json_out", is_flag=True, default=False)
def redo_cmd(db_path: str, json_out: bool) -> None:
    res = board_session.undo_redo_board(pathlib.Path(db_path), redo=True)
    _emit(res, json_out)


@cli.group("decision")
def decision_group() -> None:
    """Design decision records stored in SQLite design_decisions."""


@decision_group.command("add")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--title", required=True)
@click.option("--rationale", required=True)
@click.option("--constraints-json", default="{}")
@click.option("--json", "json_out", is_flag=True, default=False)
def decision_add_cmd(db_path: str, title: str, rationale: str, constraints_json: str, json_out: bool) -> None:
    res = board_session.add_decision(
        pathlib.Path(db_path),
        title=title,
        rationale=rationale,
        constraints_json=constraints_json,
    )
    _emit(res, json_out)


@decision_group.command("list")
@click.option("--db", "db_path", required=True, type=click.Path(dir_okay=False))
@click.option("--json", "json_out", is_flag=True, default=False)
def decision_list_cmd(db_path: str, json_out: bool) -> None:
    res = board_session.list_decisions(pathlib.Path(db_path))
    _emit(res, json_out)


@cli.command("verify-artifact")
@click.option("--path", "artifact_path", required=True, type=click.Path(dir_okay=False))
@click.option("--kind", required=True)
@click.option("--json", "json_out", is_flag=True, default=False)
def verify_artifact_cmd(artifact_path: str, kind: str, json_out: bool) -> None:
    with VdGuardContext(command_hint="cli-anything-vajra verify-artifact") as guard:
        ok, reason = guard.verify_output(pathlib.Path(artifact_path), kind)
    res = {"ok": ok, "kind": kind, "path": str(artifact_path), "reason": reason}
    _emit(res, json_out)
    if not ok:
        raise click.exceptions.Exit(1)


@cli.command("repl")
@click.option("--db", "db_path", required=False, type=click.Path(dir_okay=False), default=None)
@click.option("--dry-run", is_flag=True, default=False)
def repl_cmd(db_path: Optional[str], dry_run: bool) -> None:
    rev_id = None
    if db_path:
        with VdGuardContext(db_path=pathlib.Path(db_path), dry_run=dry_run) as g:
            rev_id = g.current_rev
    prompt = build_repl_prompt(project="vajra", rev_id=rev_id, dry_run=dry_run)
    rc = run_repl(cli, prompt_text=prompt)
    if rc != 0:
        raise click.exceptions.Exit(rc)


if __name__ == "__main__":
    cli()
