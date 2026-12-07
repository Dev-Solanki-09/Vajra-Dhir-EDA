"""M-ACT-18 TDD Suite: .vd-board/ 7-Layer Validator, 20 SBC Digital Twins, Marketplace Importer & UNO R3 Shield."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_PACKS_PARENT = _ROOT / "packages" / "vd-board-packs"
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
for p in (str(_PACKS_PARENT), str(_DAEMON_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_bare_pad_footprint_rejected_by_validator() -> None:
    from vd_board_packs.validator import validate_board_pack

    bad_pack = {
        "board_id": "bad-bare-pad",
        "name": "Bad Board",
        "family": "custom",
        "outline_mm": [50.0, 50.0],
        "mount_holes_mm": [],
        "electrical_rails": [{"name": "5V", "voltage_v": 5.0, "max_ma": 500}],
        "pins": [{"number": "1", "name": "D0", "voltage_v": 5.0}],
        "pads": [{"number": "1", "layers": ["F.Cu"]}],  # Missing F.CrtYd, F.SilkS, F.Fab!
        "firmware_target": "avr",
    }
    with pytest.raises(ValueError, match="BARE_PAD_FORBIDDEN"):
        validate_board_pack(bad_pack)

    # Pin-pad bijection mismatch
    mismatch_pack = dict(bad_pack)
    mismatch_pack["pads"] = [
        {"number": "1", "layers": ["F.Cu", "F.CrtYd", "F.SilkS", "F.Fab"]},
        {"number": "2", "layers": ["F.Cu", "F.CrtYd", "F.SilkS", "F.Fab"]},
    ]
    with pytest.raises(ValueError, match="PIN_PAD_BIJECTION"):
        validate_board_pack(mismatch_pack)


def test_catalog_ships_required_sbc_twins_and_imports_via_marketplace(tmp_path: pathlib.Path) -> None:
    import board_pack_routes
    import board_store
    from vd_board_packs.catalog import BOARD_PACK_CATALOG
    from vd_board_packs.validator import validate_board_pack

    ids = {b["board_id"] for b in BOARD_PACK_CATALOG}
    for req_id in (
        "arduino-uno-r3",
        "arduino-nano",
        "arduino-mega-2560",
        "rpi-1-b-plus",
        "rpi-2-b",
        "rpi-3-b-plus",
        "rpi-4-b",
        "rpi-5-b",
        "rpi-5-hat-plus",
        "rpi-pico",
        "esp32-s3-devkitc",
        "stm32f4-nucleo-64",
    ):
        assert req_id in ids, f"Missing SBC digital twin: {req_id}"

    for pack in BOARD_PACK_CATALOG:
        assert validate_board_pack(pack)["valid"] is True

    con = board_store.init_db(tmp_path / "mkt.vd.db")
    try:
        board_store.seed_reference_board(con)

        class _FakeHandler:
            def __init__(self, c):
                self.con = c
                self.status = 0
                self.body = {}

            def send_response(self, s):
                self.status = s

            def send_header(self, k, v):
                pass

            def _send_cors(self):
                pass

            def end_headers(self):
                pass

            class _W:
                def __init__(self, p):
                    self.p = p

                def write(self, b):
                    self.p.body = json.loads(b.decode("utf-8"))

            @property
            def wfile(self):
                return self._W(self)

        h1 = _FakeHandler(con)
        assert board_pack_routes.handle_board_pack_get(h1, "/api/v1/board-packs/catalog")
        assert h1.status == 200 and len(h1.body["boards"]) >= 16

        h2 = _FakeHandler(con)
        assert board_pack_routes.handle_board_pack_post(h2, "/api/v1/board-packs/import", {"board_id": "rpi-5-hat-plus"}, con=con)
        assert h2.status == 200 and h2.body["ok"] is True and h2.body["pins_imported"] >= 40
    finally:
        con.close()


def test_arduino_uno_r3_digital_twin_has_full_fab_layers() -> None:
    from vd_board_packs.catalog import BOARD_PACK_CATALOG

    uno = next((b for b in BOARD_PACK_CATALOG if b["board_id"] == "arduino-uno-r3"), None)
    assert uno is not None
    all_layers = {lyr for p in uno["pads"] for lyr in p["layers"]}
    assert {"F.CrtYd", "F.SilkS", "F.Fab"}.issubset(all_layers)
    shield_dir = _ROOT / "designs" / "arduino-uno-rgb-blinker"
    if shield_dir.is_dir():
        assert not (shield_dir / "sim" / "simulation_demo.html").exists()
