#!/usr/bin/env python3
"""
scripts/test-cad-perfection.py
Verifies real shipped CAD geometry, SQLite DRC waiver hash invalidation, and WebGPU/GeometryWorker
engines (zero re-implemented toy math):
- packages/vd-daemon/src/db_queries.py (`apply_hwir_migrations`, `insert_drc_waiver`, `fetch_active_waivers`)
- packages/vd-daemon/src/kicad_bridge.py (`mm_to_nm`, `nm_to_mm_str`, Decimal overflow/bounds guards)
- packages/vd-daemon/src/routing/geometry_snapshot.py (canonical segment & copper zone SHA-256)
- packages/webgpu-cad-engine/dist/index.js (`createSampleBuckScene`, `createGpuFrameBuffers`, `runGeometryWorkerTask`)
- packages/cad-geom Rust suite (executed when MSVC/cargo linker is available on host)
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAEMON_SRC = ROOT / "packages" / "vd-daemon" / "src"
if str(DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(DAEMON_SRC))

import db_queries  # noqa: E402
import kicad_bridge  # noqa: E402
from routing.geometry_snapshot import _extract_segments_and_vias, _hash_segment  # noqa: E402


def test_kicad_bridge_deterministic_nm_precision() -> None:
    assert kicad_bridge.mm_to_nm(10.000001) == 10_000_001
    assert kicad_bridge.nm_to_mm_str(10_000_001) == "10.000001"
    for bad in (float("nan"), float("inf"), 1e9):
        try:
            kicad_bridge.mm_to_nm(bad)
            raise AssertionError(f"Expected ValueError or OverflowError for bad mm {bad}")
        except (ValueError, OverflowError):
            pass


def test_canonical_segment_hash_direction_invariance_and_1nm_drift(tmp_pcb_dir: pathlib.Path) -> None:
    pcb = tmp_pcb_dir / "waiver_test.kicad_pcb"
    pcb.write_text(
        """(kicad_pcb (version 20240108) (generator "test")
  (net 1 "ANT_50R")
  (segment (start 10.0 10.0) (end 20.0 10.0) (width 0.35) (layer "F.Cu") (net 1))
)
""",
        encoding="utf-8",
    )
    segs1, _v1, _nets1 = _extract_segments_and_vias(pcb)
    assert len(segs1) == 1
    h1 = _hash_segment(segs1[0])

    # Reversed endpoints represent the exact same physical segment -> identical canonical hash
    pcb.write_text(
        """(kicad_pcb (version 20240108) (generator "test")
  (net 1 "ANT_50R")
  (segment (start 20.0 10.0) (end 10.0 10.0) (width 0.35) (layer "F.Cu") (net 1))
)
""",
        encoding="utf-8",
    )
    segs2, _v2, _nets2 = _extract_segments_and_vias(pcb)
    assert _hash_segment(segs2[0]) == h1

    # 1 nm coordinate move MUST invalidate segment hash
    pcb.write_text(
        """(kicad_pcb (version 20240108) (generator "test")
  (net 1 "ANT_50R")
  (segment (start 10.000001 10.0) (end 20.0 10.0) (width 0.35) (layer "F.Cu") (net 1))
)
""",
        encoding="utf-8",
    )
    segs3, _v3, _nets3 = _extract_segments_and_vias(pcb)
    assert _hash_segment(segs3[0]) != h1


def test_real_sqlite_drc_waiver_invalidates_on_1nm_move() -> None:
    con = sqlite3.connect(":memory:")
    try:
        db_queries.apply_hwir_migrations(con)
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        con.execute(
            """
            INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate,
                target_fab_or_pdk, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc)
            VALUES ('p1', 'CadPerf', 'pcb', 'PRIVATE_CLOUD_OK', 'L3_GATE_COPILOT', 'G1_SPEC_LOCK',
                'jlcpcb_4l', '{}', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """
        )
        con.execute(
            """
            INSERT INTO boards (id, project_id, name, board_kind, outline_polygon_nm, thickness_nm,
                layer_count, provenance, locked, rev_lamport, deleted)
            VALUES ('b1', 'p1', 'main', 'rigid_pcb', '[]', 1600000, 4, 'human', 0, 1, 0)
            """
        )
        con.execute(
            """
            INSERT INTO components (id, board_id, refdes, value_str, package_name, footprint_ref, symbol_ref,
                x_nm, y_nm, rot_mdeg, side, params_json, power_diss_mw, provenance, locked, rev_lamport, deleted)
            VALUES ('c1', 'b1', 'R1', '10k', 'SMD_0603', 'R_0603', 'Device:R',
                10000000, 10000000, 0, 'top', '{}', 0.0, 'human', 0, 1, 0)
            """
        )
        con.commit()

        db_queries.insert_drc_waiver(con, "clearance", "c1", "Intentional net-tie spacing", actor="alice")
        assert ("clearance", "c1") in db_queries.fetch_active_waivers(con)

        # Move R1 by 1 nm -> waiver MUST automatically invalidate
        con.execute("UPDATE components SET x_nm = 10000001 WHERE id = 'c1'")
        con.commit()
        active_after = db_queries.fetch_active_waivers(con)
        assert ("clearance", "c1") not in active_after
        status = con.execute("SELECT status FROM drc_waivers LIMIT 1").fetchone()[0]
        assert status == "invalidated_geom_changed"
    finally:
        con.close()


def test_shipped_webgpu_geometry_worker_and_hit_test() -> None:
    script = """
import assert from 'node:assert/strict';
import { WebGpuCadEngine, createSampleBuckScene, createGpuFrameBuffers, runGeometryWorkerTask } from './packages/webgpu-cad-engine/dist/index.js';

const engine = new WebGpuCadEngine(false, true);
const scene = createSampleBuckScene();
const fbs = createGpuFrameBuffers(scene, engine.getViewport(), 1280, 720, { layersVisible: true, ratsnestVisible: true, lockRingsVisible: true });
assert.ok(fbs.padCount > 0 && fbs.traceCount > 0, 'Must emit real copper pad and trace instances');
const pad = scene.pads[0];
const hit = await runGeometryWorkerTask({ kind: 'HIT_TEST', scene, targetNm: [pad.xNm, pad.yNm], toleranceNm: 2000000n });
assert.equal(hit.refdes, pad.refdes, 'GeometryWorker HIT_TEST must identify exact pad refdes');
const miss = await runGeometryWorkerTask({ kind: 'HIT_TEST', scene, targetNm: [999999999n, 999999999n], toleranceNm: 100000n });
assert.equal(miss.refdes, null, 'GeometryWorker HIT_TEST must miss empty space');
console.log(JSON.stringify({ ok: true, pads: scene.pads.length, refdes: hit.refdes }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["ok"] is True


def run_all() -> None:
    if shutil.which("cargo"):
        if os.name == "nt" and shutil.which("link") is None:
            print("  [SKIP] MSVC link.exe not found on Windows; cargo test -p vd-cad-geom deferred to CI.")
        else:
            cmd = ["cargo", "test", "-p", "vd-cad-geom", "--locked"]
            res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            if res.returncode != 0:
                print(res.stdout, file=sys.stderr)
                print(res.stderr, file=sys.stderr)
                sys.exit(1)
            print("Cargo vd-cad-geom tests passed.")

    import tempfile
    test_kicad_bridge_deterministic_nm_precision()
    with tempfile.TemporaryDirectory(prefix="vd_cad_perf_") as td:
        test_canonical_segment_hash_direction_invariance_and_1nm_drift(pathlib.Path(td))
    test_real_sqlite_drc_waiver_invalidates_on_1nm_move()
    test_shipped_webgpu_geometry_worker_and_hit_test()
    print("PASS: Real CAD Geometry, Waiver Invalidation & WebGPU GeometryWorker verified.")


if __name__ == "__main__":
    run_all()
