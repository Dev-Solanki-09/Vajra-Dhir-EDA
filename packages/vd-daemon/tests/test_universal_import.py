"""Subphase 2.4 TDD suite: Universal Foreign EDA Importer + Security + Post-Import DRC & Vault Repair."""

from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import board_store  # noqa: E402
from kicad import universal_import  # noqa: E402


def test_import_kicad_legacy_and_post_import_drc_vault_repair(tmp_path: pathlib.Path) -> None:
    pcb = tmp_path / "legacy_v7.kicad_pcb"
    pcb.write_text(
        """(kicad_pcb (version 20221018) (generator pcbnew)
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (net 0 "")
  (net 1 "+3V3")
  (net 2 "GND")
  (gr_rect (start 0 0) (end 50 40) (stroke (width 0.15) (type solid)) (fill none) (layer "Edge.Cuts"))
  (footprint "LegacyLib:MY_CUSTOM_BUCK" (layer "F.Cu") (at 20 20 0)
    (fp_text reference "U1" (at 0 -2) (layer "F.SilkS"))
    (fp_text value "TPS54302" (at 0 2) (layer "F.Fab"))
    (pad "1" smd roundrect (at -1 0) (size 0.8 0.8) (layers "F.Cu" "F.Mask") (net 1 "+3V3"))
    (pad "2" smd roundrect (at 1 0) (size 0.8 0.8) (layers "F.Cu" "F.Mask") (net 2 "GND"))
  )
)
""",
        encoding="utf-8",
    )
    con = board_store.init_db(tmp_path / "k7.vd.db")
    try:
        board_store.seed_reference_board(con)
        res = universal_import.import_foreign_eda(pcb, out_dir=tmp_path / "out", con=con)
        assert res["ok"] is True
        assert res["format"] == "kicad"
        assert res["imported_components"] >= 1
        assert "drc" in res and "repair_report" in res
        assert any(u["refdes"] == "U1" for u in res["repair_report"]["unmapped_footprints"])
    finally:
        con.close()


def test_import_eagle_xml_and_reject_xxe(tmp_path: pathlib.Path) -> None:
    brd = tmp_path / "board.brd"
    brd.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<eagle version="9.6.2">
  <drawing><board>
    <plain><wire x1="0" y1="0" x2="40" y2="0" layer="20"/><wire x1="40" y1="0" x2="40" y2="30" layer="20"/></plain>
    <elements>
      <element name="R1" library="rcl" package="R0603" value="10k" x="15.0" y="12.5" rot="R90"/>
      <element name="C1" library="rcl" package="C0603" value="100nF" x="22.0" y="12.5"/>
    </elements>
    <signals>
      <signal name="+3V3"><contactref element="R1" pad="1"/><contactref element="C1" pad="1"/></signal>
      <signal name="GND"><contactref element="R1" pad="2"/><contactref element="C1" pad="2"/></signal>
    </signals>
  </board></drawing>
</eagle>
""",
        encoding="utf-8",
    )
    res = universal_import.import_foreign_eda(brd, out_dir=tmp_path / "out_eagle")
    assert res["ok"] is True and res["format"] == "eagle"
    assert res["imported_components"] == 2
    assert res["imported_nets"] == 2
    assert pathlib.Path(res["kicad_pcb_path"]).is_file()

    evil_brd = tmp_path / "xxe.brd"
    evil_brd.write_text(
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><eagle>&xxe;</eagle>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="XXE|DOCTYPE|forbidden"):
        universal_import.import_foreign_eda(evil_brd, out_dir=tmp_path / "out_xxe")


def test_import_easyeda_epro_json_and_reject_zip_slip(tmp_path: pathlib.Path) -> None:
    epro = tmp_path / "proj.epro"
    with zipfile.ZipFile(epro, "w") as zf:
        zf.writestr(
            "board.json",
            json.dumps({
                "components": [
                    {"refdes": "U1", "value": "CH224K", "package": "ESSOP-10", "x_mm": 18.0, "y_mm": 20.0, "rotation_deg": 0},
                ],
                "nets": ["VBUS", "GND"],
            }),
        )
    res = universal_import.import_foreign_eda(epro, out_dir=tmp_path / "out_easy")
    assert res["ok"] is True and res["format"] == "easyeda"
    assert res["imported_components"] == 1

    evil_zip = tmp_path / "zipslip.epro"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../outside_pwned.txt", "boom")
    with pytest.raises(PermissionError, match="traversal|escapes"):
        universal_import.import_foreign_eda(evil_zip, out_dir=tmp_path / "out_zipslip")


def test_import_altium_horizon_ipc2581_and_odbpp(tmp_path: pathlib.Path) -> None:
    alt_pcb = tmp_path / "power.PcbDoc"
    alt_pcb.write_text(
        "|RECORD=Component|DESIGNATOR=U2|PATTERN=SOT-23-6|X=25.4mm|Y=12.7mm|ROTATION=90|\n"
        "|RECORD=Net|NAME=+5V|\n|RECORD=Net|NAME=GND|\n",
        encoding="utf-8",
    )
    res_alt = universal_import.import_foreign_eda(alt_pcb, out_dir=tmp_path / "out_alt")
    assert res_alt["ok"] is True and res_alt["format"] == "altium"
    assert res_alt["imported_components"] == 1

    hz_dir = tmp_path / "horizon_proj"
    hz_dir.mkdir()
    (hz_dir / "board.json").write_text(
        json.dumps({
            "type": "board",
            "components": {"c1": {"refdes": "J1", "value": "USB-C", "package": "USB-C-16P", "x": 10_000_000, "y": 20_000_000}},
            "nets": {"n1": {"name": "VBUS"}, "n2": {"name": "GND"}},
        }),
        encoding="utf-8",
    )
    res_hz = universal_import.import_foreign_eda(hz_dir / "board.json", out_dir=tmp_path / "out_hz")
    assert res_hz["ok"] is True and res_hz["format"] == "horizon"
    assert res_hz["imported_components"] == 1

    ipc = tmp_path / "design.cvg.xml"
    ipc.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<IPC-2581 revision="C">
  <Ecad name="demo"><CadData><Step name="main">
    <Component refDes="R10" packageRef="R_0603" layerRef="TOP"><Location x="12.0" y="14.0" rot="0"/></Component>
    <PhyNetGroup name="main"><PhyNet name="GND"/></PhyNetGroup>
  </Step></CadData></Ecad>
</IPC-2581>
""",
        encoding="utf-8",
    )
    res_ipc = universal_import.import_foreign_eda(ipc, out_dir=tmp_path / "out_ipc")
    assert res_ipc["ok"] is True and res_ipc["format"] == "ipc2581"
    assert res_ipc["imported_components"] == 1

    odb_dir = tmp_path / "odb_job"
    (odb_dir / "matrix").mkdir(parents=True)
    (odb_dir / "matrix" / "matrix").write_text("STEP {\n  NAME=PCB\n}\n", encoding="utf-8")
    (odb_dir / "steps" / "pcb" / "layers" / "comp_+_top").mkdir(parents=True)
    (odb_dir / "steps" / "pcb" / "layers" / "comp_+_top" / "components").write_text(
        "CMP 0 10.0 15.0 0 N R9 4.7k ;0603\n", encoding="utf-8"
    )
    res_odb = universal_import.import_foreign_eda(odb_dir, out_dir=tmp_path / "out_odb")
    assert res_odb["ok"] is True and res_odb["format"] == "odbpp"
    assert res_odb["imported_components"] >= 1


def test_daemon_import_foreign_endpoint(tmp_path: pathlib.Path) -> None:
    brd = tmp_path / "api_eagle.brd"
    brd.write_text(
        '<eagle><drawing><board><elements><element name="C9" package="C0805" value="10uF" x="10" y="10"/></elements>'
        '<signals><signal name="GND"/></signals></board></drawing></eagle>',
        encoding="utf-8",
    )
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    tok = "vd_test_token_local_ci_only"
    proc = subprocess.Popen(
        [sys.executable, str(_DAEMON_SRC / "daemon.py"), str(port)],
        cwd=str(_ROOT),
        env={**os.environ, "VD_DB_DIR": str(tmp_path / "db"), "VD_SESSION_TOKEN": tok},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{base}/api/v1/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)
        else:
            raise TimeoutError("daemon failed to start")

        req = urllib.request.Request(
            f"{base}/api/v1/import/foreign",
            data=json.dumps({"source_path": str(brd), "out_dir": str(tmp_path / "imported")}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json", "X-VD-Token": tok},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
        assert body["ok"] is True and body["format"] == "eagle" and body["imported_components"] == 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
