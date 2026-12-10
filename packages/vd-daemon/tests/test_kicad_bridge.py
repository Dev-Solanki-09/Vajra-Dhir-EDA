"""
Prompt 1 Verification Suite: KiCad 10 3-Channel Bridge, Round-Trip HW-IR Sync,
Fail-Closed Human Locks (KERNEL_LOCK_VIOLATION), and Live `kicad-cli` Exports.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]
DAEMON_SRC = ROOT / "packages" / "vd-daemon" / "src"
if str(DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(DAEMON_SRC))

import kicad_bridge as kb  # noqa: E402
import daemon as vd_daemon  # noqa: E402


GOLDEN_DIR = ROOT / "fixtures" / "golden-buck-mcu"
GOLDEN_SCH = GOLDEN_DIR / "golden-buck-mcu.kicad_sch"
GOLDEN_PCB = GOLDEN_DIR / "golden-buck-mcu.kicad_pcb"


def _open_temp_hwir(tmp_path: pathlib.Path) -> sqlite3.Connection:
    db_path = tmp_path / "test_kicad.vd.db"
    orig_dir = vd_daemon.DB_DIR
    vd_daemon.DB_DIR = tmp_path
    try:
        con = vd_daemon.init_db(db_path)
        vd_daemon.seed_reference_board(con)
        kb.ensure_external_id_map(con)
        return con
    finally:
        vd_daemon.DB_DIR = orig_dir


def test_gpl_firewall_pcbnew_never_imported() -> None:
    assert "pcbnew" not in sys.modules


def test_coordinate_and_angle_zero_drift_roundtrip() -> None:
    for nm in (0, 1, -1, 150_000, 12_345_678, -98_765_432, 60_000_000):
        cur = nm
        for _ in range(10):
            s = kb.nm_to_mm_str(cur)
            cur = kb.mm_to_nm(float(s))
            assert cur == nm
    for mdeg in (0, 500, 45_000, 90_000, 180_000, 270_000, 359_999):
        s = kb.mdeg_to_deg_str(mdeg)
        assert kb.deg_to_mdeg(float(s)) == mdeg


def test_echo_suppression_ring_window() -> None:
    ring = kb.EchoSuppressionRing(window_sec=0.15)
    digest = kb.sha256_text("(kicad_pcb (version 20260101))")
    assert not ring.should_suppress(digest)
    ring.record_write(digest)
    assert ring.should_suppress(digest)
    time.sleep(0.20)
    assert not ring.should_suppress(digest)


def test_roundtrip_hwir_kicad_pcb_preserves_uuids_and_nm(tmp_path: pathlib.Path) -> None:
    con = _open_temp_hwir(tmp_path)
    try:
        pcb_copy = tmp_path / "roundtrip.kicad_pcb"

        # 1. Start from seeded HW-IR -> export .kicad_pcb -> re-import HW-IR
        ring = kb.EchoSuppressionRing(window_sec=5.0)
        res_out1 = kb.sync_hwir_to_kicad_pcb(con, pcb_copy, echo_ring=ring)
        assert res_out1["added_footprints"] >= 12

        # Immediate watcher event with same hash MUST be suppressed by 5s Echo Ring
        suppressed = kb.sync_kicad_pcb_to_hwir(con, pcb_copy, actor_kind="import", echo_ring=ring)
        assert suppressed["suppressed_by_echo_ring"] is True

        before = {
            r[0]: (r[1], r[2], r[3], r[4])
            for r in con.execute("SELECT refdes, id, x_nm, y_nm, rot_mdeg FROM components WHERE deleted = 0").fetchall()
        }
        ext_before = {
            r[0]: r[1]
            for r in con.execute("SELECT hwir_uuid, external_key FROM external_id_map WHERE external_system = 'kicad_pcb'").fetchall()
        }
        assert len(ext_before) >= 20

        # 2. Re-import .kicad_pcb -> HW-IR without echo suppression (must preserve 100% UUIDs & i64 nm)
        res_re = kb.sync_kicad_pcb_to_hwir(con, pcb_copy, actor_kind="import", echo_ring=None)
        assert res_re["suppressed_by_echo_ring"] is False
        assert res_re["updated_components"] == 0
        assert res_re["imported_components"] == 0

        after = {
            r[0]: (r[1], r[2], r[3], r[4])
            for r in con.execute("SELECT refdes, id, x_nm, y_nm, rot_mdeg FROM components WHERE deleted = 0").fetchall()
        }
        ext_after = {
            r[0]: r[1]
            for r in con.execute("SELECT hwir_uuid, external_key FROM external_id_map WHERE external_system = 'kicad_pcb'").fetchall()
        }
        assert before == after
        assert ext_before == ext_after
    finally:
        con.close()


def test_locked_component_rejects_non_human_sync(tmp_path: pathlib.Path) -> None:
    con = _open_temp_hwir(tmp_path)
    try:
        pcb_copy = tmp_path / "locked_test.kicad_pcb"
        shutil.copy2(GOLDEN_PCB, pcb_copy)
        kb.sync_kicad_pcb_to_hwir(con, pcb_copy, actor_kind="human")

        # J1 starts locked in golden-buck-mcu.kicad_pcb
        row = con.execute("SELECT id, x_nm, locked FROM components WHERE refdes = 'J1'").fetchone()
        assert row is not None and row[2] == 1
        orig_x = row[1]

        # Modify J1 position in external .kicad_pcb and try importing as non-human 'import' actor
        trees = kb.parse_sexpr(pcb_copy.read_text(encoding="utf-8"))
        for fp in kb._find_children(trees[0], "footprint"):
            ref, _ = kb._extract_fp_ref_and_val(fp)
            if ref == "J1":
                at_n = kb._find_child(fp, "at")
                at_n[1] = kb.SStr("14.5") if False else kb.SAtom("14.5")
        pcb_copy.write_text(kb.format_sexpr(trees[0]) + "\n", encoding="utf-8")

        with pytest.raises(sqlite3.IntegrityError, match="KERNEL_LOCK_VIOLATION"):
            kb.sync_kicad_pcb_to_hwir(con, pcb_copy, actor_kind="import")
        con.rollback()
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 0 WHERE singleton = 1")
        con.commit()

        after_x = con.execute("SELECT x_nm FROM components WHERE refdes = 'J1'").fetchone()[0]
        assert after_x == orig_x
    finally:
        con.close()


def test_live_kicad_cli_exports_via_daemon_rest_api(tmp_path: pathlib.Path) -> None:
    cli = kb.find_kicad_cli()
    if not cli.get("installed"):
        if os.environ.get("VD_REQUIRE_LIVE_KICAD") == "1":
            pytest.fail("TOOL_MISSING_UNVERIFIED: VD_REQUIRE_LIVE_KICAD=1 requires live kicad-cli")
        pytest.skip("kicad-cli not installed on host")
    assert cli["meets_v10_floor"] is True

    # Launch vd-daemon on an ephemeral loopback port
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    tok = "vd_test_token_local_ci_only"
    proc = subprocess.Popen(
        [sys.executable, str(DAEMON_SRC / "daemon.py"), str(port)],
        cwd=str(ROOT),
        env={**os.environ, "VD_DB_DIR": str(tmp_path), "VD_SESSION_TOKEN": tok},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"

    def _req(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"X-VD-Token": tok}
        if data is not None:
            headers["Content-Type"] = "application/json"
        r = urllib.request.Request(
            f"{base}{path}",
            data=data,
            method=method,
            headers=headers,
        )
        with urllib.request.urlopen(r, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    try:
        # Wait for health
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                st, _ = _req("GET", "/api/v1/health")
                if st == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise TimeoutError("vd-daemon failed to bind")

        st, status_res = _req("GET", "/api/v1/kicad/status")
        assert st == 200
        assert status_res["pcbnew_in_process"] is False
        assert status_res["channel_c"]["installed"] is True
        assert status_res["channel_c"]["meets_v10_floor"] is True

        import shutil
        ws_dir = tmp_path / "golden-copy"
        shutil.copytree(GOLDEN_PCB.parent, ws_dir)
        tmp_sch = ws_dir / GOLDEN_SCH.name
        tmp_pcb = ws_dir / GOLDEN_PCB.name

        # Sync golden schematic & PCB copy into HW-IR without mutating tracked fixtures
        st, sch_sync = _req("POST", "/api/v1/kicad/sync", {"direction": "kicad_sch_to_hwir", "sch_path": str(tmp_sch)})
        assert st == 200 and sch_sync["symbols_mapped"] >= 10

        st, pcb_sync = _req("POST", "/api/v1/kicad/sync", {"direction": "kicad_pcb_to_hwir", "pcb_path": str(tmp_pcb), "actor_kind": "human"})
        assert st == 200

        # Real KiCad 10 ERC, DRC, Netlist, Gerbers, Drill, IPC-2581, STEP, PDF
        st, erc = _req("POST", "/api/v1/kicad/erc", {"sch_path": str(tmp_sch)})
        assert st == 200 and erc["success"] is True and erc["error_count"] == 0
        assert pathlib.Path(erc["cas_artifact"]["artifact_path"]).stat().st_size > 0

        st, drc = _req("POST", "/api/v1/kicad/drc", {"pcb_path": str(tmp_pcb)})
        assert st == 200 and drc["success"] is True and drc["error_count"] == 0
        assert pathlib.Path(drc["cas_artifact"]["artifact_path"]).stat().st_size > 0

        st, netl = _req("POST", "/api/v1/kicad/netlist", {"sch_path": str(tmp_sch)})
        assert st == 200 and netl["component_count"] >= 10 and netl["net_count"] >= 5

        st, gerb = _req("POST", "/api/v1/kicad/export/gerbers", {"pcb_path": str(tmp_pcb)})
        assert st == 200 and gerb["file_count"] >= 5
        for fmeta in gerb["files"]:
            assert pathlib.Path(fmeta["artifact_path"]).stat().st_size > 0

        st, ipc = _req("POST", "/api/v1/kicad/export/ipc2581", {"pcb_path": str(tmp_pcb)})
        assert st == 200 and ipc["cas_artifact"]["size_bytes"] > 100
        assert pathlib.Path(ipc["cas_artifact"]["artifact_path"]).stat().st_size > 100

        st, step = _req("POST", "/api/v1/kicad/export/step", {"pcb_path": str(tmp_pcb), "subst_models": True})
        assert st == 200 and step["cas_artifact"]["size_bytes"] > 100
        assert pathlib.Path(step["cas_artifact"]["artifact_path"]).stat().st_size > 100

        st, pdf = _req("POST", "/api/v1/kicad/export/pdf", {"sch_path": str(tmp_sch)})
        assert st == 200 and pdf["cas_artifact"]["size_bytes"] > 100
        assert pathlib.Path(pdf["cas_artifact"]["artifact_path"]).stat().st_size > 100
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_3tier_kicad_cli_resolver_and_fail_closed(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kicad import cli_runner

    monkeypatch.setattr(cli_runner, "_KICAD_CLI_CACHE", {})
    monkeypatch.delenv("KICAD10_CLI", raising=False)
    monkeypatch.delenv("KICAD_CLI", raising=False)

    # Force missing across all 3 tiers -> fails closed with TOOL_MISSING_UNVERIFIED
    fake_root = tmp_path / "repo"
    fake_root.mkdir()
    monkeypatch.setattr(cli_runner.shutil, "which", lambda _name: None)
    cli_missing = cli_runner.find_kicad_cli(repo_root=fake_root, include_system_paths=False)
    assert cli_missing["installed"] is False
    assert cli_missing["tier"] == "missing"
    assert cli_missing["error_code"] == "TOOL_MISSING_UNVERIFIED"

    monkeypatch.setattr(cli_runner, "find_kicad_cli", lambda **_kw: dict(cli_missing))
    bridge = kb.KiCad10Bridge(cas_dir=tmp_path / "cas")
    erc_res = bridge.run_erc(GOLDEN_SCH)
    drc_res = bridge.run_drc(GOLDEN_PCB)
    assert erc_res["passed"] is False and erc_res["error_code"] == "TOOL_MISSING_UNVERIFIED"
    assert drc_res["passed"] is False and drc_res["error_code"] == "TOOL_MISSING_UNVERIFIED"

    # Tier 1 (.vd-runtime/py312-cad) takes precedence over Tier 2 (third_party/sidecars/kicad-cli)
    exe_name = "kicad-cli.exe" if sys.platform == "win32" else "kicad-cli"
    t1_dir = fake_root / ".vd-runtime" / "py312-cad" / ("Scripts" if sys.platform == "win32" else "bin")
    t2_dir = fake_root / "third_party" / "sidecars" / "kicad-cli"
    t1_dir.mkdir(parents=True)
    t2_dir.mkdir(parents=True)
    t1_bin = t1_dir / exe_name
    t2_bin = t2_dir / exe_name
    t1_bin.write_text("stub", encoding="utf-8")
    t2_bin.write_text("stub", encoding="utf-8")

    class _FakeProc:
        returncode = 0
        stdout = "10.0.8"
        stderr = ""

    monkeypatch.setattr(cli_runner.subprocess, "run", lambda *_a, **_kw: _FakeProc())
    monkeypatch.setattr(cli_runner, "find_kicad_cli", cli_runner._ORIG_FIND_KICAD_CLI if hasattr(cli_runner, "_ORIG_FIND_KICAD_CLI") else cli_runner.find_kicad_cli)
    # Call the real resolver with fake_root
    from importlib import reload
    reload(cli_runner)
    monkeypatch.setattr(cli_runner.subprocess, "run", lambda *_a, **_kw: _FakeProc())
    monkeypatch.setattr(cli_runner.shutil, "which", lambda _name: None)
    found_t1 = cli_runner.find_kicad_cli(repo_root=fake_root, include_system_paths=False)
    assert found_t1["installed"] is True
    assert found_t1["tier"] == "tier1_kicode"
    assert pathlib.Path(found_t1["path"]) == t1_bin

    t1_bin.unlink()
    cli_runner._KICAD_CLI_CACHE.clear()
    found_t2 = cli_runner.find_kicad_cli(repo_root=fake_root, include_system_paths=False)
    assert found_t2["installed"] is True
    assert found_t2["tier"] == "tier2_sidecar"
    assert pathlib.Path(found_t2["path"]) == t2_bin


def test_drc_flags_and_kipy_ipc_handshake(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kicad import cli_runner

    seen_args: list[list[str]] = []

    def _fake_run(args: list[str], cwd: pathlib.Path | None = None, timeout_sec: float = 240.0) -> dict:
        seen_args.append(list(args))
        out_p = pathlib.Path(args[args.index("-o") + 1])
        out_p.write_text(json.dumps({"violations": []}), encoding="utf-8")
        return {"returncode": 0, "cmd": args, "stdout": "", "stderr": "", "kicad_version": "10.0.8"}

    monkeypatch.setattr(cli_runner, "_run_kicad_cli", _fake_run)
    bridge = kb.KiCad10Bridge(cas_dir=tmp_path / "cas")
    res = bridge.run_drc(GOLDEN_PCB)
    assert res["passed"] is True
    assert "--refill-zones" in seen_args[0]
    assert "--schematic-parity" in seen_args[0]
    assert "--all-track-errors" in seen_args[0]

    # Mock kipy NNG IPC commit handshake
    calls: list[str] = []

    class _FakeBoard:
        def begin_commit(self) -> str:
            calls.append("begin_commit")
            return "commit-1"

        def push_commit(self, _tok: str, _msg: str = "") -> None:
            calls.append("push_commit")

    class _FakeKiCad:
        def get_version(self) -> str:
            return "10.0.8-ipc"

        def get_board(self) -> _FakeBoard:
            return _FakeBoard()

    fake_mod = type(sys)("kipy")
    fake_mod.KiCad = _FakeKiCad  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "kipy", fake_mod)
    ipc = cli_runner.probe_kicad_ipc()
    assert ipc["gui_connected"] is True
    tx_ipc = cli_runner.kipy_push_commit("sync test")
    assert tx_ipc["committed"] is True
    assert calls == ["begin_commit", "push_commit"]


def test_pcb_sync_infers_rails_courtyard_edge_cuts_pads_and_elec_type(tmp_path: pathlib.Path) -> None:
    con = _open_temp_hwir(tmp_path)
    try:
        pcb_file = tmp_path / "rich.kicad_pcb"
        u_fp = kb.new_uuidv7()
        pcb_file.write_text(
            f"""(kicad_pcb (version 20260101) (generator "test")
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (net 0 "")
  (net 1 "+3V3")
  (net 2 "GND")
  (net 3 "USB_D+")
  (net 4 "BUCK_SW")
  (gr_rect (start 0 0) (end 55 35) (stroke (width 0.15) (type solid)) (fill none) (layer "Edge.Cuts"))
  (footprint "Sensor:RoundSensor" (layer "F.Cu") (uuid "{u_fp}")
    (at 20 30 90)
    (property "Reference" "U9" (at 0 -2) (layer "F.SilkS"))
    (property "Value" "SENSOR" (at 0 2) (layer "F.Fab"))
    (fp_circle (center 0 0) (end 2.5 0) (layer "F.CrtYd"))
    (pad "1" smd roundrect (at 1 0) (size 0.8 0.5) (layers "F.Cu" "F.Mask") (net 1 "+3V3"))
    (pad "2" thru_hole circle (at 0 2) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask") (net 2 "GND"))
  )
)
""",
            encoding="utf-8",
        )
        res = kb.sync_kicad_pcb_to_hwir(con, pcb_file, actor_kind="human")
        assert res["imported_components"] >= 1

        # Net roles and voltages inferred
        nets = {
            r[0]: (r[1], r[2], r[3])
            for r in con.execute("SELECT name, signal_role, nominal_voltage_v, is_high_speed FROM nets").fetchall()
        }
        assert nets["+3V3"][0] == "power_rail" and abs(nets["+3V3"][1] - 3.3) < 1e-6
        assert nets["GND"][0] == "gnd_ref" and abs(nets["GND"][1]) < 1e-6
        assert nets["USB_D+"][0] == "diff_pos" and nets["USB_D+"][2] == 1
        assert nets["BUCK_SW"][0] == "switch_node"

        # Edge.Cuts polygon extracted to boards.outline_polygon_nm
        poly = json.loads(con.execute("SELECT outline_polygon_nm FROM boards LIMIT 1").fetchone()[0])
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        assert max(xs) - min(xs) == 55_000_000
        assert max(ys) - min(ys) == 35_000_000

        # fp_circle courtyard extracted (diameter 5.0 mm = 5_000_000 nm)
        cw, ch = con.execute("SELECT courtyard_w_nm, courtyard_h_nm FROM components WHERE refdes = 'U9'").fetchone()
        assert cw == 5_000_000 and ch == 5_000_000

        # Rotated world component_pads written (at 20,30 rot 90 deg, local (1,0) -> world (20, 29) or (20, 31) depending on sign)
        pads = {
            r[0]: (r[1], r[2], r[3], r[4])
            for r in con.execute(
                "SELECT cp.pad_number, cp.x_nm, cp.y_nm, cp.drill_nm, cp.pad_type "
                "FROM component_pads cp JOIN components c ON c.id = cp.component_id WHERE c.refdes = 'U9'"
            ).fetchall()
        }
        assert "1" in pads and "2" in pads
        assert pads["2"][2] == 800_000 and pads["2"][3] == "thru_hole"
        assert pads["1"][0] == 20_000_000 and abs(pads["1"][1] - 30_000_000) == 1_000_000

        # Valid UUIDv7 reused on export
        out_pcb = tmp_path / "out.kicad_pcb"
        kb.sync_hwir_to_kicad_pcb(con, out_pcb)
        assert u_fp in out_pcb.read_text(encoding="utf-8")

        # Schematic elec_type preserved even if pin was initially 'passive'
        sch_file = tmp_path / "pins.kicad_sch"
        sch_file.write_text(
            """(kicad_sch (version 20250114) (generator "test")
  (lib_symbols
    (symbol "Custom:IC"
      (symbol "Custom:IC_1_1"
        (pin power_in line (at -5.08 0 0) (length 2.54) (name "VCC") (number "1"))
        (pin output line (at 5.08 0 180) (length 2.54) (name "OUT") (number "2"))
      )
    )
  )
  (symbol (lib_id "Custom:IC") (at 50 50 0) (unit 1) (uuid "01900000-0000-7000-8000-000000000099")
    (property "Reference" "U9" (at 50 45 0))
    (property "Value" "IC" (at 50 55 0))
  )
  (label "+3V3" (at 44.92 50 0))
  (label "OUT_SIG" (at 55.08 50 0))
)
""",
            encoding="utf-8",
        )
        # Pre-seed pin 1 as 'passive' to prove update fixes the 'passive' bug
        u9_id = con.execute("SELECT id FROM components WHERE refdes = 'U9'").fetchone()[0]
        con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
        con.execute(
            "INSERT INTO component_pins (id, component_id, pin_number, pin_name, elec_type) VALUES (?, ?, '1', 'VCC', 'passive')",
            (kb.new_uuidv7(), u9_id),
        )
        con.commit()
        kb.sync_kicad_sch_to_hwir(con, sch_file, actor_kind="human")
        etypes = {
            r[0]: r[1]
            for r in con.execute("SELECT pin_number, elec_type FROM component_pins WHERE component_id = ?", (u9_id,)).fetchall()
        }
        assert etypes["1"] == "power_in"
        assert etypes["2"] == "output"
    finally:
        con.close()


def test_settings_store_post_copy_sha256_edge_cuts_and_template_missing(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import settings_store

    monkeypatch.setenv("VD_CACHE_DIR", str(tmp_path / "cache"))
    con = _open_temp_hwir(tmp_path)
    try:
        res = settings_store.create_project_on_disk(
            {"name": "hat-proj", "location": str(tmp_path / "ws"), "starter": "rpi5_hat_65x56"},
            con=con,
        )
        assert res["created"] is True
        assert "sha256" in res and len(res["sha256"]["pcb"]) == 64
        hw_lock = json.loads((pathlib.Path(res["path"]) / "hw.lock").read_text(encoding="utf-8"))
        assert hw_lock["pcb_sha256"] == res["sha256"]["pcb"]

        poly = json.loads(con.execute("SELECT outline_polygon_nm FROM boards LIMIT 1").fetchone()[0])
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        assert max(xs) - min(xs) == 65_000_000
        assert max(ys) - min(ys) == 56_000_000

        with pytest.raises(FileNotFoundError, match="TEMPLATE_DIR_MISSING"):
            settings_store.create_project_on_disk(
                {"name": "bad-proj", "location": str(tmp_path / "ws"), "starter": "nonexistent_tpl_xyz"},
                con=con,
            )
    finally:
        con.close()


def test_cross_platform_kicad_discovery_and_pcb_only_ipc(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kicad import cli_runner

    monkeypatch.setattr(cli_runner, "_KICAD_CLI_CACHE", {})
    monkeypatch.setattr(cli_runner.shutil, "which", lambda _name: None)
    monkeypatch.delenv("KICAD10_CLI", raising=False)
    monkeypatch.delenv("KICAD_CLI", raising=False)

    fake_root = tmp_path / "repo"
    exe_name = "kicad-cli.exe" if sys.platform == "win32" else "kicad-cli"
    dev_kicad_bin = fake_root / ".vd-runtime" / "kicad" / "bin" / exe_name
    dev_kicad_bin.parent.mkdir(parents=True)
    dev_kicad_bin.write_text("stub", encoding="utf-8")

    override_bin = tmp_path / "override" / exe_name
    override_bin.parent.mkdir(parents=True)
    override_bin.write_text("stub", encoding="utf-8")

    class _FakeProc:
        returncode = 0
        stdout = "10.0.8"
        stderr = ""

    monkeypatch.setattr(cli_runner.subprocess, "run", lambda *_a, **_kw: _FakeProc())
    found_dev = cli_runner.find_kicad_cli(repo_root=fake_root, include_system_paths=False)
    assert found_dev["installed"] is True
    assert pathlib.Path(found_dev["path"]) == dev_kicad_bin

    monkeypatch.setenv("KICAD_CLI", str(override_bin))
    cli_runner._KICAD_CLI_CACHE.clear()
    found_override = cli_runner.find_kicad_cli(repo_root=fake_root, include_system_paths=False)
    assert found_override["installed"] is True
    assert pathlib.Path(found_override["path"]) == override_bin

    monkeypatch.setenv("KICAD_API_SOCKET", r"\\.\pipe\kicad-api-test-1234" if sys.platform == "win32" else "/tmp/kicad/api-1234.sock")
    monkeypatch.setenv("KICAD_API_TOKEN", "dev-ipc-tok")
    ipc = cli_runner.probe_kicad_ipc()
    assert ipc["scope"] == "pcb_editor_only"
    assert ipc["ipc_endpoint"] == os.environ["KICAD_API_SOCKET"]
    assert ipc["token_configured"] is True

