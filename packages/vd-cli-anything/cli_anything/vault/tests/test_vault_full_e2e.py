"""End-to-end subprocess tests for installed console script cli-anything-vault."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess


def _resolve_bin() -> str:
    found = shutil.which("cli-anything-vault")
    if not found and os.environ.get("CLI_ANYTHING_FORCE_INSTALLED") == "1":
        raise AssertionError("CLI_ANYTHING_FORCE_INSTALLED=1 set but cli-anything-vault is not on PATH")
    assert found, "cli-anything-vault console_script must be installed"
    return found


def test_vault_cli_e2e_seed_dry_run_and_search(tmp_path: pathlib.Path) -> None:
    exe = _resolve_bin()
    dry_db = tmp_path / "dry_vault.duckdb"
    subprocess.run([exe, "seed", "--db", str(dry_db), "--dry-run", "--json"], capture_output=True, text=True, check=True)
    assert not dry_db.exists(), "Dry-run seed must not write host target path"

    real_db = tmp_path / "real_vault.duckdb"
    seed_proc = subprocess.run(
        [exe, "seed", "--db", str(real_db), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(seed_proc.stdout)["inserted_count"] >= 1000
    assert real_db.is_file()

    search_proc = subprocess.run(
        [exe, "search", "--db", str(real_db), "--limit", "3", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert len(json.loads(search_proc.stdout)["parts"]) == 3
