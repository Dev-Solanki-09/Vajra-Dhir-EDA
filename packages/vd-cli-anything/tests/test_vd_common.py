"""TDD tests for Task 3.2A: PEP-420 vd_common foundation & non-TTY guard."""

from __future__ import annotations

import ast
import importlib
import io
import json
import os
import pathlib
import sqlite3
import sys

import click

_PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
_REPO_ROOT = _PKG_ROOT.parents[1]


def test_pep420_namespace_has_no_init_and_no_meta_path_hooks() -> None:
    ns_init = _PKG_ROOT / "cli_anything" / "__init__.py"
    assert not ns_init.exists(), "cli_anything/__init__.py MUST NOT exist (PEP-420 namespace required)"

    if str(_PKG_ROOT) not in sys.path:
        sys.path.insert(0, str(_PKG_ROOT))
    before_hooks = list(sys.meta_path)
    ns = importlib.import_module("cli_anything")
    assert getattr(ns, "__file__", None) is None
    assert hasattr(ns, "__path__")
    assert list(sys.meta_path) == before_hooks


def test_zero_argparse_in_vd_cli_anything() -> None:
    py_files = list((_PKG_ROOT / "cli_anything").rglob("*.py"))
    assert py_files, "Expected Python modules under cli_anything/"
    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "argparse", f"Forbidden argparse import in {py_file}"
            elif isinstance(node, ast.ImportFrom):
                assert node.module != "argparse", f"Forbidden argparse import in {py_file}"


def test_guard_base_rev_mismatch_exits_2_with_structured_recovery_hint(tmp_path: pathlib.Path) -> None:
    from cli_anything.vd_common.vd_harness_guard import (
        StructuredRecoveryHint,
        VdGuardContext,
    )

    db_path = tmp_path / "board.vd.db"
    con = sqlite3.connect(str(db_path))
    con.execute("CREATE TABLE hw_meta (key TEXT PRIMARY KEY, val TEXT NOT NULL)")
    con.execute("INSERT INTO hw_meta (key, val) VALUES ('rev_id', '7')")
    con.commit()
    con.close()

    @click.command()
    @click.option("--base-rev", type=int, required=True)
    @click.option("--dry-run", is_flag=True, default=False)
    def dummy_cmd(base_rev: int, dry_run: bool) -> None:
        with VdGuardContext(db_path=db_path, base_rev=base_rev, dry_run=dry_run):
            click.echo("ok")

    from click.testing import CliRunner

    runner = CliRunner()
    bad_res = runner.invoke(dummy_cmd, ["--base-rev", "3"])
    assert bad_res.exit_code == 2
    payload = json.loads(bad_res.output)
    hint = StructuredRecoveryHint(**payload)
    assert hint.error_code == "REVISION_CONFLICT"
    assert hint.expected_rev == 7
    assert hint.actual_rev == 3
    assert "7" in hint.recovery_cmd

    ok_res = runner.invoke(dummy_cmd, ["--base-rev", "7"])
    assert ok_res.exit_code == 0
    assert "ok" in ok_res.output


def test_guard_dry_run_savepoint_and_magic_and_airgap(tmp_path: pathlib.Path) -> None:
    from cli_anything.vd_common.vd_harness_guard import VdGuardContext

    db_path = tmp_path / "dry.vd.db"
    con = sqlite3.connect(str(db_path))
    con.execute("CREATE TABLE hw_meta (key TEXT PRIMARY KEY, val TEXT NOT NULL)")
    con.execute("INSERT INTO hw_meta (key, val) VALUES ('rev_id', '1')")
    con.execute("CREATE TABLE nets (id TEXT PRIMARY KEY, name TEXT)")
    con.commit()
    con.close()

    with VdGuardContext(db_path=db_path, base_rev=1, dry_run=True, dlp_tier="NDA_AIRGAPPED") as ctx:
        assert ctx.work_dir.exists()
        assert ctx.connection is not None
        ctx.connection.execute("INSERT INTO nets (id, name) VALUES ('n1', 'VIN')")
        assert os.environ.get("OTEL_SDK_DISABLED") == "true"

        good_pcb = ctx.work_dir / "board.kicad_pcb"
        good_pcb.write_text('(kicad_pcb (version 20260206) (generator "vd"))\n', encoding="utf-8")
        ok, _ = ctx.verify_output(good_pcb, "kicad_pcb")
        assert ok is True

        tiny_pcb = ctx.work_dir / "tiny.kicad_pcb"
        tiny_pcb.write_text("(kicad_pcb)", encoding="utf-8")
        bad_ok, reason = ctx.verify_output(tiny_pcb, "kicad_pcb")
        assert bad_ok is False
        assert "16" in reason

    # Dry-run SAVEPOINT rolled back any DB writes; temp work_dir cleaned up
    verify_con = sqlite3.connect(str(db_path))
    rows = verify_con.execute("SELECT * FROM nets").fetchall()
    verify_con.close()
    assert rows == []


def test_repl_skin_non_tty_returns_cleanly_without_hanging() -> None:
    from cli_anything.vd_common.repl_skin import build_repl_prompt, run_repl

    outputs: list[str] = []

    @click.group()
    def sample_cli() -> None:
        pass

    @sample_cli.command()
    @click.option("--name", default="buck")
    def ping(name: str) -> None:
        click.echo(f"pong:{name}")

    prompt = build_repl_prompt(project="vajra", rev_id=4, dry_run=True)
    assert "vajra" in prompt
    assert "r4" in prompt

    fake_in = io.StringIO("ping --name LDO\n\nexit\n")
    fake_out = io.StringIO()
    exit_code = run_repl(sample_cli, stdin=fake_in, stdout=fake_out, prompt_text=prompt, outputs=outputs)
    assert exit_code == 0
    rendered = fake_out.getvalue()
    assert "pong:LDO" in rendered


def test_trajectory_and_bounded_context_packer(tmp_path: pathlib.Path) -> None:
    from cli_anything.vd_common.trajectory import append_trajectory, read_trajectory
    from cli_anything.vd_common.vd_context_packer import (
        estimate_tokens,
        pack_board_summary,
        pack_neighborhood_5mm,
        pack_rev_diff,
        pack_subsystem,
    )

    log_path = append_trajectory(
        "sess-32a",
        {"tool": "vajra", "cmd": "route_net", "args": ["+3V3"], "rev_id": 2},
        history_dir=tmp_path,
    )
    assert log_path.name == "sess-32a.jsonl"
    entries = read_trajectory("sess-32a", history_dir=tmp_path)
    assert len(entries) == 1
    assert entries[0]["cmd"] == "route_net"

    huge_board = {
        "board": "golden-buck-mcu",
        "rev_id": 9,
        "nets": [{"name": f"NET_{i}", "voltage_mv": 3300} for i in range(400)],
        "components": [
            {"ref": f"U{i}", "x_nm": i * 1_000_000, "y_nm": 0, "subsystem": "power" if i < 5 else "gpio"}
            for i in range(400)
        ],
        "diff": [{"op": "move", "ref": f"R{i}", "dx_nm": 500_000} for i in range(300)],
    }

    p1 = pack_board_summary(huge_board, max_tokens=450)
    p2 = pack_subsystem(huge_board, "power", max_tokens=450)
    p3 = pack_neighborhood_5mm(huge_board, (2_000_000, 0), radius_nm=5_000_000, max_tokens=450)
    p4 = pack_rev_diff(huge_board["diff"], max_tokens=450)

    for packed in (p1, p2, p3, p4):
        assert isinstance(packed, dict)
        tok = estimate_tokens(json.dumps(packed, sort_keys=True))
        assert tok <= 450, f"Context pack exceeded 450 token budget: {tok}"
