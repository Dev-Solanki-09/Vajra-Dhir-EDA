"""Phase 4 (M-ACT-18) verification: ReactiveBus, SSE streaming, kicad_bridge decomposition, and --refill-all-zones DRC."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import time
import urllib.parse
from typing import Any

SRC_DIR = pathlib.Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import core_routes  # noqa: E402
import kicad.cli_runner as cli_runner  # noqa: E402
import kicad_bridge  # noqa: E402
from reactive_bus import ReactiveBus, get_reactive_bus  # noqa: E402


def test_reactive_bus_topic_filtering_and_bounded_backpressure() -> None:
    bus = ReactiveBus()
    with (
        bus.subscribe(topic_prefix="tx.", max_queue=2) as tx_sub,
        bus.subscribe(topic_prefix="drc.", max_queue=4) as drc_sub,
    ):
        s1 = bus.publish("tx.committed", {"rev_id": 1}, rev_id=1, origin="pcb-2d")
        s2 = bus.publish("drc.completed", {"passed": True}, origin="kicad-cli")
        s3 = bus.publish("tx.undone", {"rev_id": 2}, rev_id=2, origin="global-hotkey")
        s4 = bus.publish("tx.redone", {"rev_id": 3}, rev_id=3, origin="global-hotkey")

        assert [s1, s2, s3, s4] == [1, 2, 3, 4]

        # tx_sub had max_queue=2 so s1 was evicted when s4 arrived
        first = tx_sub.get(timeout=0.1)
        second = tx_sub.get(timeout=0.1)
        assert first is not None and first["type"] == "tx.undone"
        assert second is not None and second["type"] == "tx.redone"
        assert tx_sub.get(timeout=0.05) is None

        drc_ev = drc_sub.get(timeout=0.1)
        assert drc_ev is not None and drc_ev["type"] == "drc.completed"
        assert drc_ev["payload"]["passed"] is True

    stats = bus.stats()
    assert stats["subscribers"] == 0
    assert stats["published_count"] == 4
    assert stats["dropped_count"] == 1


def test_sse_events_stream_delivers_reactive_bus_events() -> None:
    bus = get_reactive_bus()
    bus.reset()

    class _FakeWFile:
        def __init__(self) -> None:
            self.chunks: list[bytes] = []
            self.lock = threading.Lock()
            self.event_seen = threading.Event()

        def write(self, data: bytes) -> int:
            with self.lock:
                self.chunks.append(data)
                if b"event: tx.committed" in data:
                    self.event_seen.set()
            return len(data)

        def flush(self) -> None:
            pass

        def text(self) -> str:
            with self.lock:
                return b"".join(self.chunks).decode("utf-8", errors="replace")

    class _FakeHandler:
        def __init__(self) -> None:
            self.wfile = _FakeWFile()
            self.status: int | None = None
            self.headers: dict[str, str] = {}

        def send_response(self, code: int) -> None:
            self.status = code

        def send_header(self, k: str, v: str) -> None:
            self.headers[k] = v

        def _send_cors(self) -> None:
            pass

        def end_headers(self) -> None:
            pass

    handler = _FakeHandler()
    sse_lock = threading.Lock()
    sse_tab_events: dict[str, threading.Event] = {}
    shutdown_event = threading.Event()

    t = threading.Thread(
        target=core_routes.handle_core_get,
        args=(
            handler,
            "/api/v1/events/stream",
            urllib.parse.urlparse("/api/v1/events/stream?tab_id=test-tab&topic=tx."),
        ),
        kwargs={
            "host": "127.0.0.1",
            "default_port": 41900,
            "db_dir": pathlib.Path("."),
            "mod_cache": {},
            "sse_lock": sse_lock,
            "sse_tab_events": sse_tab_events,
            "shutdown_event": shutdown_event,
        },
        daemon=True,
    )
    t.start()

    # Wait briefly for subscription registration then publish an event
    deadline = time.monotonic() + 2.0
    while bus.stats()["subscribers"] == 0 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert bus.stats()["subscribers"] == 1

    bus.publish("drc.completed", {"passed": True})  # filtered out by topic=tx.
    bus.publish("tx.committed", {"rev_id": 42}, rev_id=42, origin="test")

    assert handler.wfile.event_seen.wait(timeout=2.0)
    shutdown_event.set()
    t.join(timeout=2.0)

    raw = handler.wfile.text()
    assert "event: hello" in raw
    assert "event: tx.committed" in raw
    assert '"rev_id": 42' in raw
    assert "event: drc.completed" not in raw


def test_run_drc_passes_refill_all_zones_and_publishes_event(monkeypatch: Any) -> None:
    bus = get_reactive_bus()
    bus.reset()

    captured_cmds: list[list[str]] = []

    def _fake_run_kicad_cli(args: list[str], cwd: Any = None, timeout_sec: float = 240.0) -> dict[str, Any]:
        captured_cmds.append(list(args))
        out_idx = args.index("-o") + 1
        out_path = pathlib.Path(args[out_idx])
        out_path.write_text(
            json.dumps({"violations": [{"type": "clearance", "severity": "warning", "description": "demo"}]}),
            encoding="utf-8",
        )
        return {
            "returncode": 0,
            "cmd": ["kicad-cli", *args],
            "stdout": "",
            "stderr": "",
            "kicad_version": "10.0.8",
        }

    monkeypatch.setattr(cli_runner, "_run_kicad_cli", _fake_run_kicad_cli)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        pcb_path = tmp_path / "board.kicad_pcb"
        pcb_path.write_text("(kicad_pcb (version 20240108))", encoding="utf-8")
        bridge = kicad_bridge.KiCad10Bridge(cas_dir=tmp_path / "cas")

        with bus.subscribe(topic_prefix="drc.") as sub:
            res = bridge.run_drc(pcb_path)
            ev = sub.get(timeout=0.5)

    assert len(captured_cmds) == 1
    assert "--refill-zones" in captured_cmds[0]
    assert captured_cmds[0][:3] == ["pcb", "drc", "--refill-zones"]
    assert res["refill_zones"] is True
    assert res["refill_all_zones"] is True
    assert res["passed"] is True
    assert res["warning_count"] == 1
    assert ev is not None
    assert ev["type"] == "drc.completed"
    assert ev["payload"]["refill_all_zones"] is True


def test_kicad_bridge_decomposition_line_budgets() -> None:
    facade_lines = len((SRC_DIR / "kicad_bridge.py").read_text(encoding="utf-8").splitlines())
    assert facade_lines <= 200, f"kicad_bridge.py facade too large: {facade_lines}"

    kicad_dir = SRC_DIR / "kicad"
    for mod in ("sexpr.py", "cst_store.py", "pcb_sync.py", "sch_sync.py", "cli_runner.py"):
        p = kicad_dir / mod
        assert p.is_file(), f"Missing decomposed module: {p}"
        count = len(p.read_text(encoding="utf-8").splitlines())
        assert count < 1000, f"{mod} exceeds 1000 LOC: {count}"
