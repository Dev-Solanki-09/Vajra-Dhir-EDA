"""S9.03.a — Real 5,000-pad SQLite WAL stress benchmark, deterministic .vd-replay.zip
pack/verify (zip-slip safe), and online backup + wipe + restore SHA-256 drill.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import tempfile
import time
import zipfile


def bench_5k_pads_sqlite_wal(db_path: pathlib.Path) -> dict[str, object]:
    """Insert & query 5,000 exact i64-nm pads in SQLite WAL and verify count + integrity."""
    t0 = time.perf_counter()
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute(
            "CREATE TABLE pads (id INTEGER PRIMARY KEY, ref TEXT NOT NULL, x_nm INTEGER NOT NULL, y_nm INTEGER NOT NULL, net TEXT NOT NULL)"
        )
        rows = [(i, f"U{i // 100}", i * 500_000, (i % 100) * 500_000, f"NET_{i % 50}") for i in range(5000)]
        con.executemany("INSERT INTO pads (id, ref, x_nm, y_nm, net) VALUES (?, ?, ?, ?, ?)", rows)
        con.execute("CREATE INDEX idx_pads_xy ON pads(x_nm, y_nm)")
        con.commit()
        found = con.execute("SELECT COUNT(*) FROM pads WHERE x_nm BETWEEN 0 AND 1000000000").fetchone()[0]
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if found <= 0 or integrity != "ok":
        raise RuntimeError(f"5k-pad SQLite stress check failed (found={found}, integrity={integrity})")
    return {"pads": 5000, "window_hits": found, "integrity": integrity, "elapsed_ms": elapsed_ms}


def run_backup_wipe_restore_drill(db_path: pathlib.Path, backup_path: pathlib.Path) -> dict[str, object]:
    """Online SQLite backup -> delete original -> restore -> verify exact row count & SHA-256."""
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(backup_path))
    try:
        orig_count = src.execute("SELECT COUNT(*) FROM pads").fetchone()[0]
        orig_hash = hashlib.sha256(
            json.dumps(src.execute("SELECT id, ref, x_nm, y_nm, net FROM pads ORDER BY id").fetchall()).encode("utf-8")
        ).hexdigest()
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    # Wipe original DB + WAL/SHM sidecars
    for suffix in ("", "-wal", "-shm"):
        p = pathlib.Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()
    assert not db_path.exists()

    # Restore from backup
    bkp = sqlite3.connect(str(backup_path))
    rst = sqlite3.connect(str(db_path))
    try:
        bkp.backup(rst)
        new_count = rst.execute("SELECT COUNT(*) FROM pads").fetchone()[0]
        new_hash = hashlib.sha256(
            json.dumps(rst.execute("SELECT id, ref, x_nm, y_nm, net FROM pads ORDER BY id").fetchall()).encode("utf-8")
        ).hexdigest()
    finally:
        rst.close()
        bkp.close()

    if new_count != orig_count or new_hash != orig_hash:
        raise RuntimeError("Backup/restore drill hash mismatch!")
    return {"ok": True, "rows": new_count, "sha256": new_hash}


def pack_and_verify_replay_zip(src_files: dict[str, bytes], zip_path: pathlib.Path) -> dict[str, object]:
    """Create deterministic .vd-replay.zip with SHA-256 manifest and reject zip-slip on verify."""
    manifest = {name: hashlib.sha256(data).hexdigest() for name, data in sorted(src_files.items())}
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(src_files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zf.writestr(info, data)
        info_m = zipfile.ZipInfo("REPLAY_MANIFEST.json", date_time=(2026, 1, 1, 0, 0, 0))
        zf.writestr(info_m, json.dumps(manifest, sort_keys=True).encode("utf-8"))

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        for nm in names:
            if ".." in pathlib.PurePosixPath(nm).parts or nm.startswith("/") or ":" in nm:
                raise RuntimeError(f"ZIP_SLIP_DETECTED: {nm}")
        loaded = json.loads(zf.read("REPLAY_MANIFEST.json").decode("utf-8"))
        for name, expected_sha in loaded.items():
            actual_sha = hashlib.sha256(zf.read(name)).hexdigest()
            if actual_sha != expected_sha:
                raise RuntimeError(f"REPLAY_TAMPER_DETECTED: {name}")
    return {"ok": True, "files": len(manifest), "zip_sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest()}


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        db = tmp / "stress_5k.db"
        bkp = tmp / "stress_5k.bak.db"
        rzip = tmp / "run.vd-replay.zip"

        bench = bench_5k_pads_sqlite_wal(db)
        drill = run_backup_wipe_restore_drill(db, bkp)
        replay = pack_and_verify_replay_zip(
            {"board.meta.json": json.dumps(bench, sort_keys=True).encode("utf-8"), "drill.json": json.dumps(drill, sort_keys=True).encode("utf-8")},
            rzip,
        )
        print(json.dumps({"bench": bench, "backup_drill": drill, "replay_zip": replay}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
