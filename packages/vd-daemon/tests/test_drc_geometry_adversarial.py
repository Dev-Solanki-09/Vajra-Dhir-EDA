"""M-ACT-04 (M-CRIT-05, M-CRIT-12) adversarial geometric DRC and honest telemetry tests."""

from __future__ import annotations

import json
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import board_store  # noqa: E402
import core_routes  # noqa: E402
import sync_propagator  # noqa: E402


def test_crossing_traces_with_distant_midpoints_fail_drc() -> None:
    snap = {
        "board": {"width_nm": 50_000_000, "height_nm": 50_000_000},
        "components": [],
        "traces": [
            {
                "id": "t-12v",
                "net_id": "net-12v",
                "layer_name": "F.Cu",
                "x1_nm": 0,
                "y1_nm": 0,
                "x2_nm": 20_000_000,
                "y2_nm": 0,
                "width_nm": 250_000,
            },
            {
                "id": "t-gnd",
                "net_id": "net-gnd",
                "layer_name": "F.Cu",
                "x1_nm": 10_000_000,
                "y1_nm": -5_000_000,
                "x2_nm": 10_000_000,
                "y2_nm": 25_000_000,
                "width_nm": 250_000,
            },
        ],
    }
    rep = board_store.run_deterministic_verify(snap)
    assert rep["passed"] is False
    codes = {c["code"] for c in rep["checks"] if not c["passed"]}
    assert "DRC-CLEARANCE" in codes or "DRC-SHORT" in codes


def test_courtyard_obb_overlap_catches_5mm_leds_at_254mm_pitch() -> None:
    snap = {
        "board": {"width_nm": 50_000_000, "height_nm": 50_000_000},
        "components": [
            {
                "id": "d1",
                "refdes": "D1",
                "footprint": "LED_D5.0mm",
                "x_nm": 20_000_000,
                "y_nm": 23_080_000,
                "rot_mdeg": 0,
                "side": "top",
                "courtyard_w_nm": 5_800_000,
                "courtyard_h_nm": 5_800_000,
            },
            {
                "id": "d2",
                "refdes": "D2",
                "footprint": "LED_D5.0mm",
                "x_nm": 20_000_000,
                "y_nm": 25_620_000,
                "rot_mdeg": 0,
                "side": "top",
                "courtyard_w_nm": 5_800_000,
                "courtyard_h_nm": 5_800_000,
            },
        ],
        "traces": [],
    }
    rep = board_store.run_deterministic_verify(snap)
    assert rep["passed"] is False
    codes = {c["code"] for c in rep["checks"] if not c["passed"]}
    assert "VD-DRC-COURTYARD_OVERLAP" in codes


def test_unrouted_split_gnd_net_fails_drc() -> None:
    snap = {
        "board": {"width_nm": 50_000_000, "height_nm": 50_000_000},
        "components": [],
        "pads": [
            {"id": "p1", "net_id": "GND", "layer_name": "F.Cu", "x_nm": 10_000_000, "y_nm": 20_540_000},
            {"id": "p2", "net_id": "GND", "layer_name": "F.Cu", "x_nm": 10_000_000, "y_nm": 30_700_000},
        ],
        "traces": [
            {
                "id": "t1",
                "net_id": "GND",
                "layer_name": "F.Cu",
                "x1_nm": 10_000_000,
                "y1_nm": 20_540_000,
                "x2_nm": 18_000_000,
                "y2_nm": 20_220_000,
                "width_nm": 250_000,
            }
        ],
        "vias": [],
        "zones": [],
    }
    rep = board_store.run_deterministic_verify(snap)
    assert rep["passed"] is False
    codes = {c["code"] for c in rep["checks"] if not c["passed"]}
    assert "VD-DRC-UNROUTED_NET" in codes


def test_drc_full_endpoint_honest_engine_and_real_bom_cost(tmp_path: pathlib.Path) -> None:
    con = board_store.init_db(tmp_path / "honest.vd.db")
    try:
        con.execute(
            "INSERT INTO projects (id, name, domain, dlp_class, autonomy_level, current_gate, target_fab_or_pdk, max_bom_cost_usd, ambient_temp_max_c, spec_contract_json, rev_lamport, created_at_utc, updated_at_utc) "
            "VALUES ('p1', 'proj', 'pcb', 'NDA_AIRGAPPED', 'L3_GATE_COPILOT', 'G4_VIRTUAL_LAB', 'jlcpcb_4l_7628', 18.0, 40.0, '{}', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
        con.execute(
            "INSERT INTO boards (id, project_id, name, board_kind, outline_polygon_nm, thickness_nm, provenance) "
            "VALUES ('b1', 'p1', 'main', 'rigid_pcb', '[[0,0],[50000000,0],[50000000,50000000],[0,50000000]]', 1600000, 'human')"
        )
        for cid, ref, cost in (
            ("c1", "U1", 1.20),
            ("c2", "R1", 0.05),
            ("c3", "L1", 4.50),
            ("c4", "J1", None),
        ):
            params = json.dumps({"unit_cost_usd": cost}) if cost is not None else "{}"
            con.execute(
                "INSERT INTO components (id, board_id, refdes, value_str, mpn, package_name, footprint_ref, symbol_ref, functional_group, x_nm, y_nm, rot_mdeg, side, courtyard_w_nm, courtyard_h_nm, locked, params_json, provenance, rev_lamport) "
                "VALUES (?, 'b1', ?, 'val', 'mpn', '0603', '0603', 'Device:Generic', 'generic', 1000000, 1000000, 0, 'top', 2200000, 1300000, 0, ?, 'human', 1)",
                (cid, ref, params),
            )
        con.commit()
        st = sync_propagator.build_canonical_state(con)
        assert st["bom_summary"]["total_usd"] == 5.75
        assert st["bom_summary"]["unpriced_count"] == 1
    finally:
        con.close()

    class _FakeResHandler:
        def __init__(self, con_obj):
            self.con = con_obj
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
            def __init__(self, parent):
                self.parent = parent

            def write(self, b):
                self.parent.body = json.loads(b.decode("utf-8"))

        @property
        def wfile(self):
            return self._W(self)

    con2 = board_store.init_db(tmp_path / "drc_ep.vd.db")
    try:
        board_store.seed_reference_board(con2)
        h = _FakeResHandler(con2)
        import threading
        import urllib.parse

        core_routes.handle_core_get(
            h,
            "/api/v1/drc/full",
            urllib.parse.urlparse("/api/v1/drc/full"),
            host="127.0.0.1",
            default_port=41900,
            db_dir=tmp_path,
            mod_cache={},
            sse_lock=threading.Lock(),
            sse_tab_events={},
            shutdown_event=threading.Event(),
        )
        assert h.status == 200
        assert "kicad-cli" not in str(h.body.get("engine", "")).lower()
    finally:
        con2.close()
