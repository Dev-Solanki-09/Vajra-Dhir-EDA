"""Core tests for cli_anything.kicad backend integration (KiCad10Bridge & cli_runner)."""

from __future__ import annotations

import json
import pathlib
from click.testing import CliRunner


def test_kicad_status_and_probe_ipc(tmp_path: pathlib.Path) -> None:
    from cli_anything.kicad.kicad_cli import cli

    runner = CliRunner()
    res_status = runner.invoke(cli, ["status", "--cas-dir", str(tmp_path / "cas"), "--json"])
    assert res_status.exit_code == 0, res_status.output
    data = json.loads(res_status.output)
    assert data["engine"] == "kicad10-3channel-bridge"
    assert "channel_b" in data and "channel_c" in data

    res_ipc = runner.invoke(cli, ["probe-ipc", "--json"])
    assert res_ipc.exit_code == 0
    ipc_data = json.loads(res_ipc.output)
    assert "scope" in ipc_data


def test_kicad_live_drc_and_erc_on_golden_board(tmp_path: pathlib.Path) -> None:
    from cli_anything.kicad.kicad_cli import cli

    repo_root = pathlib.Path(__file__).resolve().parents[5]
    pcb = repo_root / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_pcb"
    sch = repo_root / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_sch"
    assert pcb.is_file() and sch.is_file()

    runner = CliRunner()
    res_drc = runner.invoke(cli, ["drc", "--pcb", str(pcb), "--cas-dir", str(tmp_path / "cas"), "--json"])
    assert res_drc.exit_code == 0, res_drc.output
    drc_json = json.loads(res_drc.output)
    assert drc_json["success"] is True
    assert "findings" in drc_json

    res_erc = runner.invoke(cli, ["erc", "--sch", str(sch), "--cas-dir", str(tmp_path / "cas"), "--json"])
    assert res_erc.exit_code == 0, res_erc.output
    erc_json = json.loads(res_erc.output)
    assert erc_json["success"] is True
    assert "findings" in erc_json
