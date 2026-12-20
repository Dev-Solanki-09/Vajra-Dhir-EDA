"""M-ACT-15 (M-CRIT-22, M-CRIT-27) regression tests: CSP without unsafe-eval, MCAD streaming, 422 validation, /ready."""

from __future__ import annotations

import json
import pathlib
import sys
import threading
from typing import Any

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import core_routes  # noqa: E402
import mcad_thermal_routes  # noqa: E402
import router_routes  # noqa: E402
import static_server  # noqa: E402
from board_store import init_db  # noqa: E402
from broker import DB_LOCK  # noqa: E402


class _FakeHandler:
    def __init__(self, con: Any = None) -> None:
        self.con = con
        self.headers: dict[str, str] = {}
        self.status: int | None = None
        self.resp_headers: dict[str, str] = {}
        self.body: bytes = b""
        self.wfile = self

    def send_response(self, status: int) -> None:
        self.status = status

    def send_header(self, k: str, v: str) -> None:
        self.resp_headers[k] = v

    def _send_cors(self) -> None:
        pass

    def end_headers(self) -> None:
        pass

    def write(self, data: bytes) -> None:
        self.body += data

    def json_body(self) -> dict[str, Any]:
        return json.loads(self.body.decode("utf-8"))


def test_step_worker_csp_has_no_unsafe_eval_and_mcad_streams(tmp_path: pathlib.Path, monkeypatch: Any) -> None:
    assert "'unsafe-eval'" not in static_server.STEP_WORKER_CSP
    assert "'unsafe-inline'" not in static_server.STEP_WORKER_CSP

    step_file = tmp_path / "box.step"
    step_file.write_bytes(b"ISO-10303-21;" + b"A" * 130_000)
    monkeypatch.setattr(mcad_thermal_routes, "lookup_mcad_artifact", lambda _sha: step_file)

    h = _FakeHandler()
    assert mcad_thermal_routes.handle_mcad_get(h, "/api/v1/mcad/artifact/" + ("a" * 64)) is True
    assert h.status == 200
    assert h.resp_headers["Content-Length"] == str(step_file.stat().st_size)
    assert len(h.body) == step_file.stat().st_size


def test_router_and_thermal_422_and_ready_endpoint(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "r422.vd.db")
    try:
        h_bad_num = _FakeHandler(con)
        assert router_routes.handle_router_post(h_bad_num, "/api/v1/route/auto", {"track_width_mm": "bad"}, con=con) is True
        assert h_bad_num.status == 422

        h_neg = _FakeHandler(con)
        assert router_routes.handle_router_post(h_neg, "/api/v1/route/auto", {"track_width_mm": -0.5}, con=con) is True
        assert h_neg.status == 422

        h_th = _FakeHandler(con)
        assert mcad_thermal_routes.handle_mcad_post(h_th, "/api/v1/thermal/solve", {"ambient_temp_c": "nan_str"}, con=con) is True
        assert h_th.status == 422

        h_rdy = _FakeHandler(con)
        ev = threading.Event()
        assert core_routes.handle_core_get(
            h_rdy,
            "/api/v1/ready",
            None,  # type: ignore[arg-type]
            host="127.0.0.1",
            default_port=41900,
            db_dir=tmp_path,
            mod_cache={},
            sse_lock=threading.Lock(),
            sse_tab_events={},
            shutdown_event=ev,
        ) is True
        assert h_rdy.status == 200
        assert h_rdy.json_body()["ready"] is True

        ev.set()
        h_rdy2 = _FakeHandler(con)
        core_routes.handle_core_get(
            h_rdy2,
            "/api/v1/ready",
            None,  # type: ignore[arg-type]
            host="127.0.0.1",
            default_port=41900,
            db_dir=tmp_path,
            mod_cache={},
            sse_lock=threading.Lock(),
            sse_tab_events={},
            shutdown_event=ev,
        )
        assert h_rdy2.status == 503
        assert h_rdy2.json_body()["ready"] is False
        _ = DB_LOCK
    finally:
        con.close()
