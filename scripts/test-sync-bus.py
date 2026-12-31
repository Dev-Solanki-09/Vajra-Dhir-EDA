"""Task 3.1B sync-bus verification: 0 echo loops, <4KB STATE_DELTA, Tier-2 debounce + STALE, single /ws/session WS."""

from __future__ import annotations

import json
import pathlib
import sys
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
DAEMON_SRC = REPO_ROOT / "packages" / "vd-daemon" / "src"
if str(DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(DAEMON_SRC))


def test_twenty_rapid_commits_zero_echo_loops_and_sub_4kb_deltas(tmp_path: pathlib.Path | None = None) -> None:
    import tempfile
    from board_store import init_db, seed_reference_board
    import propagator

    ctx_dir = tmp_path if tmp_path is not None else pathlib.Path(tempfile.mkdtemp(prefix="vd_syncbus_"))
    db_path = ctx_dir / "sync20.vd.db"
    con = init_db(db_path)
    try:
        seed_reference_board(con)
        row = con.execute("SELECT id, x_nm, y_nm FROM components WHERE locked = 0 LIMIT 1").fetchone()
        assert row is not None
        cid, base_x, base_y = str(row[0]), int(row[1]), int(row[2])

        seen_revs: list[int] = []
        for idx in range(20):
            cur_rev = int(con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0])
            st, body = propagator.commit_and_propagate(
                con,
                {
                    "_auth_principal": "human",
                    "actor_kind": "human",
                    "base_rev": cur_rev,
                    "origin_pane_id": f"pane-{idx % 3}",
                    "ops": [
                        {
                            "op": "MOVE_COMPONENT",
                            "component_id": cid,
                            "x_nm": base_x + (idx + 1) * 100_000,
                            "y_nm": base_y,
                        }
                    ],
                },
                history_dir=ctx_dir / ".vd-history",
                proj_dir=ctx_dir,
                debounce_sec=0.45,
            )
            assert st == 200, f"Commit {idx} failed: {body}"
            delta_bytes = len(json.dumps(body).encode("utf-8"))
            assert delta_bytes < 4096, f"STATE_DELTA exceeded 4KB: {delta_bytes} bytes"
            rev_id = int(body["rev_id"])
            assert not seen_revs or rev_id > seen_revs[-1], "Non-monotonic rev_id indicates echo/loop"
            seen_revs.append(rev_id)

        assert len(seen_revs) == 20
    finally:
        con.close()


def test_tier2_debounced_propagation_and_artifact_graph_stale(tmp_path: pathlib.Path | None = None) -> None:
    import tempfile
    import artifact_graph
    from board_store import init_db, seed_reference_board
    import propagator

    ctx_dir = tmp_path if tmp_path is not None else pathlib.Path(tempfile.mkdtemp(prefix="vd_tier2_"))
    db_path = ctx_dir / "tier2.vd.db"
    con = init_db(db_path)
    try:
        seed_reference_board(con)
        proj_id = str(con.execute("SELECT id FROM projects LIMIT 1").fetchone()[0])
        artifact_graph.record_artifact(
            con,
            artifact_id="drc-main",
            project_id=proj_id,
            artifact_kind="drc",
            artifact_sha256="aaa111",
            upstream_sha256_map={"pcb": "pcb-old"},
        )
        row = con.execute("SELECT id, x_nm, y_nm FROM components WHERE locked = 0 LIMIT 1").fetchone()
        assert row is not None
        cid, ox, oy = str(row[0]), int(row[1]), int(row[2])

        import threading
        flushed: list[tuple[int, list[str]]] = []
        done_ev = threading.Event()

        def _on_tier2(rev_id: int, targets: list[str]) -> None:
            flushed.append((rev_id, targets))
            done_ev.set()

        propagator.schedule_tier2_propagation(
            con,
            [{"op": "MOVE_COMPONENT", "component_id": cid, "x_nm": ox + 1_000_000, "y_nm": oy}],
            rev_id=10,
            delay_sec=0.42,
            proj_dir=ctx_dir,
            on_flush=_on_tier2,
        )
        # Immediate second edit cancels first debounce timer (only 1 flush fires)
        propagator.schedule_tier2_propagation(
            con,
            [{"op": "MOVE_COMPONENT", "component_id": cid, "x_nm": ox + 2_000_000, "y_nm": oy}],
            rev_id=11,
            delay_sec=0.42,
            proj_dir=ctx_dir,
            on_flush=_on_tier2,
        )
        assert done_ev.wait(timeout=3.0), "Tier-2 debounced flush did not fire within timeout"
        time.sleep(0.1)
        assert len(flushed) == 1, f"Expected 1 coalesced Tier-2 flush, got {len(flushed)}"
        assert flushed[0][0] == 11
        for expected_ext in (".kicad_pcb", ".kicad_sch", ".ato", "system.yaml", "board_pins.h", "board.repl", ".cir", "enclosure.py"):
            assert any(expected_ext in t for t in flushed[0][1]), f"Missing Tier-2 target {expected_ext}"

        summary = artifact_graph.get_artifact_freshness_summary(con)
        assert summary["all_fresh"] is False
        assert "drc-main" in summary["stale_artifacts"]
    finally:
        con.close()


def test_single_ws_session_channel_in_frontend_and_daemon() -> None:
    store_ts = (REPO_ROOT / "apps" / "workstation" / "src" / "store" / "useDesignStore.ts").read_text(encoding="utf-8")
    bridge_ts = (REPO_ROOT / "apps" / "workstation" / "src" / "store" / "uiControlBridge.ts").read_text(encoding="utf-8")
    daemon_py = (REPO_ROOT / "packages" / "vd-daemon" / "src" / "daemon.py").read_text(encoding="utf-8")

    assert "/ws/session" in store_ts
    assert "new WebSocket(" not in bridge_ts, "uiControlBridge.ts must multiplex onto /ws/session instead of opening a 2nd WebSocket"
    assert "/ws/session" in daemon_py


def main() -> int:
    test_twenty_rapid_commits_zero_echo_loops_and_sub_4kb_deltas()
    test_tier2_debounced_propagation_and_artifact_graph_stale()
    test_single_ws_session_channel_in_frontend_and_daemon()
    print("SYNC_BUS_TESTS: PASS (3/3)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
