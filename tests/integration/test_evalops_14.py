"""Strict, zero-mock S9.03.a test: 14/14 EvalOps + 5k-pad SQLite WAL + backup drill + .vd-replay.zip."""

from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from bench_5k_pad_stress import (  # noqa: E402
    bench_5k_pads_sqlite_wal,
    pack_and_verify_replay_zip,
    run_backup_wipe_restore_drill,
)
from narad.evalops.suite_14 import run_evalops_14  # noqa: E402


def test_evalops_14_of_14_and_5k_stress_backup_replay(tmp_path: pathlib.Path) -> None:
    report = run_evalops_14()
    assert report["total"] == 14
    assert report["passed"] == 14, f"EvalOps failures: {report['cases']}"
    assert report["all_passed"] is True

    db = tmp_path / "stress_5k.db"
    bkp = tmp_path / "stress_5k.bak.db"
    rzip = tmp_path / "run.vd-replay.zip"
    assert bench_5k_pads_sqlite_wal(db)["pads"] == 5000
    assert run_backup_wipe_restore_drill(db, bkp)["ok"] is True
    assert pack_and_verify_replay_zip({"a.json": b'{"ok":true}'}, rzip)["ok"] is True
