"""End-to-end subprocess tests for installed console script cli-anything-vajra."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess


def _resolve_bin() -> str:
    found = shutil.which("cli-anything-vajra")
    if not found and os.environ.get("CLI_ANYTHING_FORCE_INSTALLED") == "1":
        raise AssertionError("CLI_ANYTHING_FORCE_INSTALLED=1 set but cli-anything-vajra is not on PATH")
    assert found, "cli-anything-vajra console_script must be installed"
    return found


def test_vajra_cli_e2e_init_summary_magic_and_repl(tmp_path: pathlib.Path) -> None:
    exe = _resolve_bin()
    db_path = tmp_path / "e2e_board.vd.db"

    init_proc = subprocess.run(
        [exe, "init-board", "--db", str(db_path), "--seed", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    init_json = json.loads(init_proc.stdout)
    assert init_json["seeded"] is True

    sum_proc = subprocess.run(
        [exe, "summary", "--db", str(db_path), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(sum_proc.stdout)["rev_id"] >= 1

    pcb_file = tmp_path / "sample.kicad_pcb"
    pcb_file.write_text('(kicad_pcb (version 20260206) (generator "vd"))\n', encoding="utf-8")
    magic_proc = subprocess.run(
        [exe, "verify-artifact", "--path", str(pcb_file), "--kind", "kicad_pcb", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(magic_proc.stdout)["ok"] is True

    repl_proc = subprocess.run(
        [exe, "repl", "--db", str(db_path)],
        input=f"summary --db {db_path.as_posix()} --json\nexit\n",
        capture_output=True,
        text=True,
        check=True,
    )
    assert '"board_summary"' in repl_proc.stdout
