"""M-ACT-01 (M-CRIT-01) regression tests: fail-closed RCE containment in MCAD and Renode CoSim."""

from __future__ import annotations

import importlib.util
import pathlib
import sys
from typing import Any, Dict

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import mcad_thermal_routes  # noqa: E402


class _FakeHandler:
    def __init__(self) -> None:
        self.status: int | None = None
        self.headers: list[tuple[str, str]] = []
        self.body: bytes = b""
        self.wfile = self

    def send_response(self, status: int) -> None:
        self.status = status

    def send_header(self, k: str, v: str) -> None:
        self.headers.append((k, v))

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass

    def write(self, data: bytes) -> None:
        self.body += data


def test_mcad_enclosure_and_clash_reject_script_text(tmp_path: pathlib.Path) -> None:
    marker = tmp_path / "pwned.txt"
    payload = {"script_text": f"open({str(marker)!r}, 'w').write('PWN')"}

    for route in ("/api/v1/mcad/enclosure", "/api/v1/mcad/clash"):
        h = _FakeHandler()
        handled = mcad_thermal_routes.handle_mcad_post(h, route, payload, con=None)
        assert handled is True
        assert h.status == 400
        assert b"SCRIPT_EXECUTION_DISABLED" in h.body
        assert not marker.exists()


def test_renode_cosim_worker_rejects_arbitrary_python_and_runs_declarative(tmp_path: pathlib.Path) -> None:
    worker_path = _ROOT / "workers" / "pack-2b-virtual-hil" / "renode_cosim_worker.py"
    spec = importlib.util.spec_from_file_location("renode_cosim_worker", worker_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    marker = tmp_path / "pwned_cosim.txt"
    evil_script = f"__import__('pathlib').Path({str(marker)!r}).write_text('PWN')"
    res_evil: Dict[str, Any] = mod.run_cosim_simulation(wiring={}, sbc_script=evil_script)
    assert res_evil["ok"] is False
    assert "SECURITY_ERROR" in res_evil["script_error"]
    assert not marker.exists()

    good_script = (
        'I2C_SENSOR_ADDR = 0x77\n'
        'def run_board_firmware(v_i2c, v_uart, v_gpio, log):\n'
        '    pass\n'
    )
    res_good = mod.run_cosim_simulation(
        wiring={"i2c1": {"has_pullup": True, "device_addr": 0x77}},
        sbc_script=good_script,
    )
    assert res_good["script_error"] == ""
    assert any("0x77" in line for line in res_good["uart_logs"])
