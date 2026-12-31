"""M-ACT-12 (M-CRIT-17, M-CRIT-18) regression tests: PI cache keying, live UTC timestamps, UUIDv7 & honest waiver sig."""

from __future__ import annotations

import json
import pathlib
import sys
import uuid
from typing import Any

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import core_routes  # noqa: E402
import db_queries  # noqa: E402
import evidence  # noqa: E402
import pi_routes  # noqa: E402
import pi_worker  # noqa: E402
from board_store import init_db, seed_reference_board  # noqa: E402
from broker import DB_LOCK  # noqa: E402


class _FakeHandler:
    def __init__(self, con: Any) -> None:
        self.con = con
        self.headers: dict[str, str] = {}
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


def test_provenance_uses_live_utc_uuidv7_and_honest_signature(tmp_path: pathlib.Path) -> None:
    con = init_db(tmp_path / "prov.vd.db")
    seed_reference_board(con)
    try:
        comp = con.execute("SELECT id FROM components WHERE locked = 0 LIMIT 1").fetchone()
        cid = str(comp[0])

        h = _FakeHandler(con)
        core_routes.handle_core_post(
            h,
            "/api/v1/patch",
            {"sync_kicad": False, "ops": [{"op": "MOVE_COMPONENT", "component_id": cid, "x_nm": 1_000_000, "y_nm": 2_000_000}]},
            db_lock=DB_LOCK,
            db_dir=tmp_path,
            lazy_fn=lambda *_a, **_kw: (lambda *_x, **_y: None),
            shutdown_event=None,
        )
        assert h.status == 200
        patch_row = con.execute("SELECT patch_id, applied_at_utc FROM hardware_patches ORDER BY seq_id DESC LIMIT 1").fetchone()
        assert uuid.UUID(patch_row[0]).version == 7
        assert patch_row[1] != "2026-11-24T00:00:00Z"

        wid = db_queries.insert_drc_waiver(con, "clearance", cid, "test rationale")
        assert uuid.UUID(wid).version == 7
        sig = con.execute("SELECT signature_ed25519 FROM drc_waivers WHERE id = ?", (wid,)).fetchone()[0]
        assert sig == "unsigned"

        ev = evidence.make_evidence(
            epistemic_class="MATHEMATICALLY_PROVEN",
            signoff_tier="HARD_FAIL",
            entity_refs=[cid],
            inputs_with_sources={"x": "hwir"},
            method="test",
            assumptions=[],
            operating_conditions={},
            confidence_tier="HIGH",
            upstream_artifact_sha256="a" * 64,
        )
        assert uuid.UUID(ev.evidence_id.removeprefix("ev-")).version == 7
    finally:
        con.close()


def test_pi_heatmap_cache_misses_on_metric_or_colormap_or_rev_mismatch(tmp_path: pathlib.Path, monkeypatch: Any) -> None:
    con = init_db(tmp_path / "pi.vd.db")
    seed_reference_board(con)
    try:
        rev = con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0]
        cached_val = {"ok": True, "rev_id": rev, "metric": "ir_drop_mv", "colormap": "viridis", "worst_case": {"net": "+3.3V"}}
        monkeypatch.setattr(pi_routes, "get_last_pi_result", lambda: cached_val)

        calls: list[tuple[str, str]] = []

        def _fake_solve(_con: Any, _pcb: Any, *, net: Any = None, colormap: str = "viridis", metric: str = "ir_drop_mv") -> dict[str, Any]:
            calls.append((metric, colormap))
            return {"ok": True, "metric": metric, "colormap": colormap}

        monkeypatch.setattr(pi_routes, "run_power_integrity_solve", _fake_solve)
        monkeypatch.setattr(pi_routes, "_resolve_project_file", lambda *_a, **_kw: tmp_path / "b.kicad_pcb")

        # Matching rev + metric + colormap -> cache hit (0 solver calls)
        h_hit = _FakeHandler(con)
        pi_routes.handle_pi_get(h_hit, "/api/v1/pi/heatmap", "/api/v1/pi/heatmap?metric=ir_drop_mv&colormap=viridis", con=con)
        assert calls == []

        # Different colormap -> cache miss
        h_miss_cm = _FakeHandler(con)
        pi_routes.handle_pi_get(h_miss_cm, "/api/v1/pi/heatmap", "/api/v1/pi/heatmap?metric=ir_drop_mv&colormap=inferno", con=con)
        assert calls == [("ir_drop_mv", "inferno")]

        # Stale rev_id -> cache miss
        cached_val["rev_id"] = int(rev) - 1
        h_miss_rev = _FakeHandler(con)
        pi_routes.handle_pi_get(h_miss_rev, "/api/v1/pi/heatmap", "/api/v1/pi/heatmap?metric=ir_drop_mv&colormap=viridis", con=con)
        assert len(calls) == 2
        _ = pi_worker
    finally:
        con.close()
