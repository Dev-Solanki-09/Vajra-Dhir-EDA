#!/usr/bin/env python3
"""
S3.01 strict integration tests for services/vd-host/workspace_fs.py.
Uses real temporary filesystems, real Git repos + pre-commit hook execution,
real SQLite v1_baseline.sql lock triggers, and adversarial .vdz archives (zero mocks).
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "services" / "vd-host" / "workspace_fs.py"
_SPEC = importlib.util.spec_from_file_location("vd_workspace_fs", MOD_PATH)
assert _SPEC is not None and _SPEC.loader is not None
wfs = importlib.util.module_from_spec(_SPEC)
sys.modules["vd_workspace_fs"] = wfs
_SPEC.loader.exec_module(wfs)


def _sample_entities(x_nm: int = 12_345_600) -> dict:
    return {
        "schema_version": 1,
        "nets": [
            {"uuid": "01900000-0000-7000-8000-000000000010", "board_id": "b1", "name": "GND"},
        ],
        "components": [
            {
                "uuid": "01900000-0000-7000-8000-000000000020",
                "refdes": "U1",
                "mpn": "STM32F405",
                "footprint": "LQFP-64",
                "x_nm": x_nm,
                "y_nm": 20_000_000,
                "rotation_md": 90_000,
                "layer": "F.Cu",
                "locked": True,
            },
        ],
        "traces": [
            {
                "uuid": "01900000-0000-7000-8000-000000000030",
                "net_id": "01900000-0000-7000-8000-000000000010",
                "layer": "F.Cu",
                "x1_nm": 0,
                "y1_nm": 0,
                "x2_nm": 5_000_000,
                "y2_nm": 0,
                "width_nm": 250_000,
                "locked": False,
            },
        ],
        "vias": [
            {
                "uuid": "01900000-0000-7000-8000-000000000040",
                "net_id": "01900000-0000-7000-8000-000000000010",
                "x_nm": 5_000_000,
                "y_nm": 0,
                "drill_nm": 300_000,
                "diameter_nm": 600_000,
                "backdrill_stub_nm": 200_000,
                "locked": False,
            },
        ],
    }


def test_global_runtime_layout_idempotent() -> None:
    with tempfile.TemporaryDirectory(prefix="vd_home_") as td:
        home = wfs.ensure_global_runtime_layout(pathlib.Path(td) / ".vajra")
        for rel in (
            "vault/blocks",
            "vault/templates",
            "vault/step_cache",
            "engines/py314",
            "engines/py312-cad",
            "engines/narad-venv",
            "engines/sources",
            "engines/bin",
            "narad/skills",
            "narad/skins",
            "narad/trajectories",
            "narad/logs",
            "cache",
            "logs",
        ):
            assert (home / rel).is_dir(), f"missing {rel}"
        settings = home / "settings.json"
        settings.write_text('{"schema_version":1,"custom":42}\n', encoding="utf-8")
        # Re-running must preserve existing settings.json
        wfs.ensure_global_runtime_layout(home)
        assert json.loads(settings.read_text(encoding="utf-8"))["custom"] == 42


def test_project_workspace_refuses_repo_and_pre_commit_hook_blocks_junk() -> None:
    with pytest.raises(ValueError, match="PROJECT_INSIDE_CODE_REPO"):
        wfs.init_project_workspace(
            ROOT / "illegal-project",
            "Illegal",
            project_uuid="01900000-0000-7000-8000-000000000001",
            board_uuid="01900000-0000-7000-8000-000000000002",
        )

    with tempfile.TemporaryDirectory(prefix="vd_proj_") as td:
        proj = wfs.init_project_workspace(
            pathlib.Path(td) / "buck-4l",
            "Buck4L",
            project_uuid="01900000-0000-7000-8000-000000000001",
            board_uuid="01900000-0000-7000-8000-000000000002",
            init_git=True,
        )
        hooks_cfg = subprocess.check_output(
            ["git", "-C", str(proj), "config", "--get", "core.hooksPath"],
            text=True,
        ).strip()
        assert hooks_cfg == ".githooks"

        hook = proj / ".githooks" / "pre-commit"
        # 1. Clean board.toml passes pre-commit
        subprocess.run(["git", "-C", str(proj), "add", "board.toml", "hw/entities.json"], check=True)
        res_ok = subprocess.run([sys.executable, str(hook)], cwd=str(proj), capture_output=True, text=True)
        assert res_ok.returncode == 0, res_ok.stderr

        # 2. Forbidden .history/ directory rejected by pre-commit
        hist = proj / ".history" / "old.kicad_pcb"
        hist.parent.mkdir(parents=True, exist_ok=True)
        hist.write_text("stale", encoding="utf-8")
        subprocess.run(["git", "-C", str(proj), "add", "-f", ".history/old.kicad_pcb"], check=True)
        res_hist = subprocess.run([sys.executable, str(hook)], cwd=str(proj), capture_output=True, text=True)
        assert res_hist.returncode == 1
        assert "FORBIDDEN_HISTORY_DIR" in res_hist.stderr
        subprocess.run(["git", "-C", str(proj), "rm", "--cached", "-f", ".history/old.kicad_pcb"], check=True)

        # 3. Malformed JSON rejected by pre-commit
        bad_json = proj / "locks" / "bad.json"
        bad_json.write_text("{not valid json", encoding="utf-8")
        subprocess.run(["git", "-C", str(proj), "add", "locks/bad.json"], check=True)
        res_bad = subprocess.run([sys.executable, str(hook)], cwd=str(proj), capture_output=True, text=True)
        assert res_bad.returncode == 1
        assert "INVALID_JSON" in res_bad.stderr


def test_delete_dot_vajra_rebuilds_identical_db_and_enforces_lock_trigger() -> None:
    with tempfile.TemporaryDirectory(prefix="vd_rebuild_") as td:
        proj = wfs.init_project_workspace(
            pathlib.Path(td) / "sensor",
            "Sensor",
            project_uuid="01900000-0000-7000-8000-000000000001",
            board_uuid="01900000-0000-7000-8000-000000000002",
            init_git=False,
        )
        (proj / "hw" / "entities.json").write_text(json.dumps(_sample_entities(12_345_600)), encoding="utf-8")
        db1 = wfs.rebuild_board_db_from_git(proj)
        h1 = wfs.canonical_board_hash_from_db(db1)

        # Verify PRAGMA user_version=1 and real KERNEL_LOCK_VIOLATION trigger
        conn = sqlite3.connect(str(db1))
        try:
            ver = conn.execute("PRAGMA user_version").fetchone()[0]
            assert ver == 1
            conn.execute(
                "INSERT OR REPLACE INTO _tx_actor_ctx (singleton_id, actor, tx_id, updated_at) "
                "VALUES (1, 'agent', 't1', '2026-01-01T00:00:00Z')"
            )
            with pytest.raises(sqlite3.IntegrityError, match="KERNEL_LOCK_VIOLATION"):
                conn.execute("UPDATE components SET x_nm = 999 WHERE refdes = 'U1'")
        finally:
            conn.close()

        # Delete .vajra/ completely and rebuild -> exact same canonical hash
        shutil.rmtree(proj / ".vajra")
        assert not db1.exists()
        db2 = wfs.rebuild_board_db_from_git(proj)
        h2 = wfs.canonical_board_hash_from_db(db2)
        assert h1 == h2

        # 100 nm quantization check: 12.345600 mm == 12.345640 mm, != 12.345700 mm
        (proj / "hw" / "entities.json").write_text(json.dumps(_sample_entities(12_345_640)), encoding="utf-8")
        h_same = wfs.canonical_board_hash_from_db(wfs.rebuild_board_db_from_git(proj))
        assert h_same == h1

        (proj / "hw" / "entities.json").write_text(json.dumps(_sample_entities(12_345_700)), encoding="utf-8")
        h_diff = wfs.canonical_board_hash_from_db(wfs.rebuild_board_db_from_git(proj))
        assert h_diff != h1


def test_hgit_three_way_merge_and_hw_semver() -> None:
    base = {
        "u1": {"refdes": "U1", "x_nm": 1000, "locked": True},
        "r1": {"refdes": "R1", "x_nm": 2000, "locked": False},
        "r2": {"refdes": "R2", "x_nm": 3000, "locked": False},
    }
    ours = {
        "u1": {"refdes": "U1", "x_nm": 1000, "locked": True},
        "r1": {"refdes": "R1", "x_nm": 2500, "locked": False},  # moved by ours
        "c1": {"refdes": "C1", "x_nm": 4000, "locked": False},  # added by ours
    }
    theirs = {
        "u1": {"refdes": "U1", "x_nm": 1000, "locked": True},
        "r1": {"refdes": "R1", "x_nm": 2000, "locked": False},
        "r2": {"refdes": "R2", "x_nm": 3500, "locked": False},  # Wait: r2 deleted by ours -> conflict!
    }
    # Disjoint merge case (ours keeps r2 untouched)
    disjoint_ours = {**ours, "r2": base["r2"]}
    res_ok = wfs.hgit_three_way_merge(base, disjoint_ours, theirs)
    assert res_ok.ok is True
    assert res_ok.conflicts == []
    assert res_ok.merged["r1"]["x_nm"] == 2500
    assert res_ok.merged["r2"]["x_nm"] == 3500
    assert "c1" in res_ok.merged

    # Delete-vs-modify divergence halts
    res_div = wfs.hgit_three_way_merge(base, ours, theirs)
    assert res_div.ok is False
    assert res_div.conflicts[0].entity_uuid == "r2"
    assert res_div.conflicts[0].violet_ghost is False

    # Theirs mutating human-locked u1 halts with Violet Ghost and preserves u1
    theirs_lock_attack = {**base, "u1": {"refdes": "U1", "x_nm": 9999, "locked": False}}
    res_lock = wfs.hgit_three_way_merge(base, base, theirs_lock_attack)
    assert res_lock.ok is False
    assert res_lock.conflicts[0].entity_uuid == "u1"
    assert res_lock.conflicts[0].violet_ghost is True
    assert res_lock.merged["u1"]["x_nm"] == 1000
    assert res_lock.merged["u1"]["locked"] is True

    # Hardware SemVer
    assert wfs.bump_hw_semver("1.2.3", "patch") == "1.2.4"
    assert wfs.bump_hw_semver("1.2.3", "minor") == "1.3.0"
    assert wfs.bump_hw_semver("1.2.3", "major") == "2.0.0"
    for bad in ("1.2", "v1.2.3", "01.2.3", "1.2.3-rc1"):
        with pytest.raises(ValueError, match="INVALID_SCHEMA"):
            wfs.bump_hw_semver(bad, "patch")
    with pytest.raises(ValueError, match="INVALID_SCHEMA"):
        wfs.bump_hw_semver("1.0.0", "invalid")


def test_vdz_deterministic_roundtrip_and_adversarial_rejections() -> None:
    with tempfile.TemporaryDirectory(prefix="vd_vdz_") as td:
        tmp = pathlib.Path(td)
        proj = wfs.init_project_workspace(
            tmp / "bundle-src",
            "BundleSrc",
            project_uuid="01900000-0000-7000-8000-000000000001",
            board_uuid="01900000-0000-7000-8000-000000000002",
            init_git=False,
        )
        # Seed excluded runtime artifacts that MUST NOT end up in .vdz
        (proj / ".vajra" / "cache" / "junk.bin").write_bytes(b"cache")
        (proj / ".vajra" / "board.db").write_bytes(b"sqlite")
        (proj / "fab" / "out" / "gerber.gbr").write_text("G04 temp*", encoding="utf-8")

        vdz1 = tmp / "out1.vdz"
        vdz2 = tmp / "out2.vdz"
        r1 = wfs.pack_vdz(proj, vdz1, vd_version="0.0.9")
        r2 = wfs.pack_vdz(proj, vdz2, vd_version="0.0.9")
        assert r1["vdz_sha256"] == r2["vdz_sha256"], "packed .vdz must be byte-deterministic"

        with zipfile.ZipFile(vdz1, "r") as zf:
            names = zf.namelist()
            assert not any(n.startswith(".vajra/cache/") or n.startswith("fab/out/") or n.endswith("board.db") for n in names)

        dest = tmp / "unpacked"
        up = wfs.unpack_vdz(vdz1, dest)
        assert up["ok"] is True
        assert (dest / "board.toml").read_bytes() == (proj / "board.toml").read_bytes()

        # 1. Tampered content rejected
        tampered = tmp / "tampered.vdz"
        with zipfile.ZipFile(vdz1, "r") as zin, zipfile.ZipFile(tampered, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "board.toml":
                    data = data + b"\n# tampered\n"
                zout.writestr(item.filename, data)
        with pytest.raises(ValueError, match="SHA256_MISMATCH"):
            wfs.unpack_vdz(tampered, tmp / "bad1")

        # 2. Unmanifested extra entry rejected
        extra = tmp / "extra.vdz"
        shutil.copy2(vdz1, extra)
        with zipfile.ZipFile(extra, "a") as zf:
            zf.writestr("evil_extra.txt", b"payload")
        with pytest.raises(ValueError, match="unmanifested archive entries"):
            wfs.unpack_vdz(extra, tmp / "bad2")

        # 3. Missing manifest rejected
        noman = tmp / "noman.vdz"
        with zipfile.ZipFile(noman, "w") as zf:
            zf.writestr("a.txt", b"hello")
        with pytest.raises(ValueError, match="missing vdz_manifest.json"):
            wfs.unpack_vdz(noman, tmp / "bad3")

        # 4. Path traversal & Windows drive prefixes rejected
        for bad_rel in ("../escape.txt", "C:/evil.txt", "sub\\..\\escape.txt", "/abs.txt"):
            trav = tmp / "trav.vdz"
            with zipfile.ZipFile(trav, "w") as zf:
                zf.writestr("vdz_manifest.json", json.dumps({"files": [{"path": bad_rel, "sha256": "0" * 64}]}))
                zf.writestr(bad_rel, b"x")
            with pytest.raises(ValueError, match="SYMLINK_ESCAPE"):
                wfs.unpack_vdz(trav, tmp / "bad4")

        # 5. Size-cap bomb guard rejected
        with pytest.raises(ValueError, match="exceeds max_file_bytes"):
            wfs.unpack_vdz(vdz1, tmp / "bad5", max_file_bytes=16)
