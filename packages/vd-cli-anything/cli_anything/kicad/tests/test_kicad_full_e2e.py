"""End-to-end subprocess tests for installed console script cli-anything-kicad."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess


def _resolve_bin() -> str:
    found = shutil.which("cli-anything-kicad")
    if not found and os.environ.get("CLI_ANYTHING_FORCE_INSTALLED") == "1":
        raise AssertionError("CLI_ANYTHING_FORCE_INSTALLED=1 set but cli-anything-kicad is not on PATH")
    assert found, "cli-anything-kicad console_script must be installed"
    return found


def test_kicad_cli_e2e_status_and_non_tty_repl(tmp_path: pathlib.Path) -> None:
    exe = _resolve_bin()
    proc = subprocess.run(
        [exe, "status", "--cas-dir", str(tmp_path / "cas"), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["engine"] == "kicad10-3channel-bridge"

    repl_proc = subprocess.run(
        [exe, "repl"],
        input=f"status --cas-dir {(tmp_path / 'cas2').as_posix()} --json\nexit\n",
        capture_output=True,
        text=True,
        check=True,
    )
    assert '"kicad10-3channel-bridge"' in repl_proc.stdout
