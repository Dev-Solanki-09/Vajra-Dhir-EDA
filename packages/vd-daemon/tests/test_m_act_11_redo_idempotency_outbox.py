"""M-ACT-11 (M-CRIT-16, Gold Nugget #2/#3) regression tests: 6-op redo, Idempotency-Key, file_outbox."""

from __future__ import annotations

import json
import pathlib
import sys
from typing import Any

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import core_routes  # noqa: E402
import file_outbox  # noqa: E402
from board_store import init_db, seed_reference_board  # noqa: E402
from broker import DB_LOCK  # noqa: E402


class _FakeHandler:
    def __init__(self, con: Any, headers: dict[str, str] | None = None) -> None:
        self.con = con
        self.headers = headers or {}
        self._auth_principal = "human"
        self.status: int | None = None
        self.body: bytes = b""
        self.wfile = self

    def send_response(self, status: int) -> None:
        self.status = status

    def send_header(self, k: str, v: str) -> None:
        pass

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass

    def write(self, data: bytes) -> None:
        self.body += data

    def json_body(self) -> dict[str, Any]:
        return json.loads(self.body.decode("utf-8"))


def _noop_lazy(_mod: str, _fn: str) -> Any:
    return lambda *_a, **_kw: None


def test_redo_supports_move_rotate_lock_trace_and_via(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "redo.vd.db")
    seed_reference_board(con)
    try:
        comp = con.execute("SELECT id, x_nm, y_nm, rot_mdeg, locked FROM components WHERE locked = 0 LIMIT 1").fetchone()
        cid = str(comp[0])

        # Patch with MOVE, ROTATE, SET_LOCK, ADD_TRACE_SEGMENT, ADD_VIA
        h = _FakeHandler(con)
        assert core_routes.handle_core_post(
            h,
            "/api/v1/patch",
            {
                "sync_kicad": False,
                "ops": [
                    {"op": "MOVE_COMPONENT", "component_id": cid, "x_nm": 12_345_000, "y_nm": 23_456_000},
                    {"op": "ROTATE_COMPONENT", "component_id": cid, "rot_mdeg": 90000},
                    {"op": "SET_LOCK", "component_id": cid, "locked": True},
                    {"op": "ADD_TRACE_SEGMENT", "net_name": "GND", "x1_nm": 0, "y1_nm": 0, "x2_nm": 1_000_000, "y2_nm": 0},
                    {"op": "ADD_VIA", "net_name": "GND", "x_nm": 1_000_000, "y_nm": 0},
                ],
            },
            db_lock=DB_LOCK,
            db_dir=tmp_path,
            lazy_fn=_noop_lazy,
            shutdown_event=None,
        ) is True
        assert h.status == 200

        # Undo
        h_u = _FakeHandler(con)
        assert core_routes.handle_core_post(h_u, "/api/v1/undo", {}, db_lock=DB_LOCK, db_dir=tmp_path, lazy_fn=_noop_lazy, shutdown_event=None) is True
        assert h_u.status == 200

        # Redo
        h_r = _FakeHandler(con)
        assert core_routes.handle_core_post(h_r, "/api/v1/redo", {}, db_lock=DB_LOCK, db_dir=tmp_path, lazy_fn=_noop_lazy, shutdown_event=None) is True
        assert h_r.status == 200

        c_after = con.execute("SELECT x_nm, y_nm, rot_mdeg, locked FROM components WHERE id = ?", (cid,)).fetchone()
        assert tuple(c_after) == (12_345_000, 23_456_000, 90000, 1)
        assert con.execute("SELECT COUNT(*) FROM traces WHERE COALESCE(deleted, 0) = 0").fetchone()[0] >= 1
        assert con.execute("SELECT COUNT(*) FROM vias WHERE COALESCE(deleted, 0) = 0").fetchone()[0] >= 1
    finally:
        con.close()


def test_relative_move_idempotency_key_executes_once(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "idem.vd.db")
    seed_reference_board(con)
    try:
        comp = con.execute("SELECT id, x_nm FROM components WHERE locked = 0 LIMIT 1").fetchone()
        cid, x0 = str(comp[0]), int(comp[1])

        for _ in range(2):
            h = _FakeHandler(con, headers={"Idempotency-Key": "move-key-1"})
            core_routes.handle_core_post(
                h,
                "/api/v1/agent-simulate-move",
                {"component_id": cid, "dx_nm": 500_000, "dy_nm": 0},
                db_lock=DB_LOCK,
                db_dir=tmp_path,
                lazy_fn=_noop_lazy,
                shutdown_event=None,
            )
            assert h.status == 200

        x1 = int(con.execute("SELECT x_nm FROM components WHERE id = ?", (cid,)).fetchone()[0])
        assert x1 == x0 + 500_000
    finally:
        con.close()


def test_file_outbox_crash_recovery_flushes_pending_header(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "outbox.vd.db")
    try:
        target = tmp_path / "firmware" / "include" / "board_pins.h"
        file_outbox.enqueue_file_write(con, target, "#pragma once\n#define PIN_LED PA5\n")
        con.commit()
        assert not target.exists()

        flushed = file_outbox.flush_file_outbox(con)
        assert flushed == ["board_pins.h"]
        assert "#define PIN_LED PA5" in target.read_text(encoding="utf-8")
        pending = con.execute("SELECT COUNT(*) FROM file_outbox WHERE status = 'pending'").fetchone()[0]
        assert pending == 0
    finally:
        con.close()
