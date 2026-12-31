"""M-ACT-09 (M-CRIT-11, M-CRIT-17) WAL RO concurrency, bounded WS framing (1009), LRU caps, and 38-module reactive spine."""

from __future__ import annotations

import json
import pathlib
import socket
import struct
import sys
import threading
import time
from collections import OrderedDict

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import acp_broker  # noqa: E402
import artifact_graph  # noqa: E402
import board_store  # noqa: E402
import broker  # noqa: E402
import job_runner  # noqa: E402
import ws_framing  # noqa: E402


def test_16_thread_wal_ro_get_not_blocked_by_db_lock(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "wal_stress.vd.db"
    con = board_store.init_db(db_path)
    try:
        board_store.seed_reference_board(con)
        latencies_ms: list[float] = []
        lat_lock = threading.Lock()
        holder_entered = threading.Event()
        release_holder = threading.Event()

        def _slow_writer() -> None:
            with broker.DB_LOCK:
                holder_entered.set()
                release_holder.wait(timeout=1.5)

        t_w = threading.Thread(target=_slow_writer, daemon=True)
        t_w.start()
        assert holder_entered.wait(timeout=2.0)

        def _ro_reader() -> None:
            ro = board_store.get_ro_connection(db_path)
            t0 = time.perf_counter()
            cnt = ro.execute("SELECT COUNT(*) FROM components").fetchone()[0]
            assert cnt >= 12
            dt = (time.perf_counter() - t0) * 1000.0
            with lat_lock:
                latencies_ms.append(dt)

        readers = [threading.Thread(target=_ro_reader) for _ in range(16)]
        for r in readers:
            r.start()
        for r in readers:
            r.join(timeout=2.0)
        release_holder.set()
        t_w.join(timeout=2.0)

        assert len(latencies_ms) == 16
        latencies_ms.sort()
        p95 = latencies_ms[int(0.95 * len(latencies_ms)) - 1]
        # Writer holds DB_LOCK for up to 1,500 ms until all 16 readers finish; 150 ms p95 bound tolerates shared CI VM jitter
        assert p95 < 150.0, f"RO WAL GET p95 too high during DB_LOCK hold: {p95:.2f} ms"
    finally:
        con.close()


def test_oversized_ws_frame_closes_with_1009_and_parsers_unified() -> None:
    # Verify fs_pty_routes and propagator use ws_framing.read_ws_message
    pty_src = (_DAEMON_SRC / "fs_pty_routes.py").read_text(encoding="utf-8")
    ui_src = (_DAEMON_SRC / "propagator.py").read_text(encoding="utf-8")
    assert "read_ws_message" in pty_src
    assert "read_ws_message" in ui_src

    s_srv, s_cli = socket.socketpair()
    try:
        s_srv.settimeout(2.0)
        s_cli.settimeout(2.0)
        # Send masked client header claiming 100 MB payload (0x81, 0xFF, uint64 100 MiB, 4-byte mask)
        hdr = bytes([0x81, 0xFF]) + struct.pack("!Q", 100 * 1024 * 1024) + b"\x01\x02\x03\x04"
        s_cli.sendall(hdr)

        with pytest.raises(ws_framing.WebSocketProtocolError):
            ws_framing.read_ws_message(s_srv, require_masked=True)

        close_raw = s_cli.recv(64)
        assert len(close_raw) >= 4
        assert (close_raw[0] & 0x0F) == 0x8
        close_code = struct.unpack("!H", close_raw[2:4])[0]
        assert close_code == 1009
    finally:
        s_srv.close()
        s_cli.close()


def test_lru_caps_on_jobs_and_acp_sessions() -> None:
    assert isinstance(job_runner._JOBS, OrderedDict)
    assert isinstance(acp_broker._SESSIONS, OrderedDict)
    assert hasattr(job_runner, "MAX_JOBS") and job_runner.MAX_JOBS <= 256
    assert hasattr(acp_broker, "MAX_SESSIONS") and acp_broker.MAX_SESSIONS <= 128


def test_38_modules_registered_in_artifact_graph_and_state_delta_under_4kb(tmp_path: pathlib.Path) -> None:
    assert len(artifact_graph.REGISTERED_BACKEND_MODULES) >= 38
    db_path = tmp_path / "spine.vd.db"
    con = board_store.init_db(db_path)
    try:
        pid = board_store.seed_reference_board(con)
        artifact_graph.record_artifact(
            con,
            artifact_id="drc:rev1",
            project_id=pid,
            artifact_kind="drc",
            artifact_sha256="a" * 64,
            upstream_sha256_map={"pcb": "old_sha"},
        )
        inv = artifact_graph.invalidate_downstream_on_change(con, upstream_key="pcb", new_sha256="new_sha")
        assert "drc:rev1" in inv

        delta = artifact_graph.build_state_delta_event(
            rev_id=2,
            changed_entities=["U2", "R1"],
            invalidated_artifacts=inv,
        )
        assert delta["type"] == "STATE_DELTA"
        assert len(json.dumps(delta).encode("utf-8")) < 4096
    finally:
        con.close()
