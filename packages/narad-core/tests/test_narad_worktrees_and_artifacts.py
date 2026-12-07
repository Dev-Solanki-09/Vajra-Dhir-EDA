"""M-ACT-11 TDD Suite: Parallel .vd-worktrees/<thread_id>/, hw-merge Violet Ghost, Artifacts & Inline Comments."""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_NARAD_PARENT = _ROOT / "packages" / "narad-core"
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
for p in (str(_NARAD_PARENT), str(_DAEMON_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_parallel_worktrees_merge_and_preserve_locked_violet_ghost(tmp_path: pathlib.Path) -> None:
    import board_store
    from narad_core.worktrees import create_worktree_snapshot, hw_merge

    main_db = tmp_path / "main.vd.db"
    con = board_store.init_db(main_db)
    try:
        board_store.seed_reference_board(con)
        # Pick 1 unlocked component (e.g. R1) and 1 locked component (J1)
        r1 = con.execute("SELECT id, x_nm, y_nm FROM components WHERE refdes = 'R1'").fetchone()
        j1 = con.execute("SELECT id, x_nm, y_nm FROM components WHERE refdes = 'J1'").fetchone()
        assert r1 is not None and j1 is not None

        wt1 = create_worktree_snapshot(main_db=main_db, worktrees_root=tmp_path / ".vd-worktrees", thread_id="thr-1")
        wt2 = create_worktree_snapshot(main_db=main_db, worktrees_root=tmp_path / ".vd-worktrees", thread_id="thr-2")
        assert wt1["db_path"].is_file() and wt2["db_path"].is_file()

        # Thread 1 moves unlocked R1
        c1 = sqlite3.connect(str(wt1["db_path"]))
        c1.execute("UPDATE _tx_actor_ctx SET actor_kind='human', allow_lock_override=1 WHERE singleton=1")
        c1.execute("UPDATE components SET x_nm = ? WHERE id = ?", (int(r1[1]) + 1_000_000, r1[0]))
        c1.commit()
        c1.close()

        # Thread 2 attempts to move locked J1 -> main_con must preserve J1 and emit Violet Ghost!
        c2 = sqlite3.connect(str(wt2["db_path"]))
        c2.execute("UPDATE _tx_actor_ctx SET actor_kind='human', allow_lock_override=1 WHERE singleton=1")
        c2.execute("UPDATE components SET x_nm = ? WHERE id = ?", (int(j1[1]) + 5_000_000, j1[0]))
        c2.commit()
        c2.close()

        # Main DB is untouched before merge
        assert con.execute("SELECT x_nm FROM components WHERE id = ?", (r1[0],)).fetchone()[0] == r1[1]

        m1 = hw_merge(con, wt1["db_path"], thread_id="thr-1")
        assert m1["merged_count"] >= 1 and len(m1["violet_ghosts"]) == 0
        assert con.execute("SELECT x_nm FROM components WHERE id = ?", (r1[0],)).fetchone()[0] == int(r1[1]) + 1_000_000

        m2 = hw_merge(con, wt2["db_path"], thread_id="thr-2")
        assert len(m2["violet_ghosts"]) == 1
        assert m2["violet_ghosts"][0]["refdes"] == "J1"
        assert con.execute("SELECT x_nm FROM components WHERE id = ?", (j1[0],)).fetchone()[0] == j1[1]
    finally:
        con.close()


def test_artifacts_inline_comments_and_narad_routes(tmp_path: pathlib.Path) -> None:
    import board_store
    import narad_routes

    con = board_store.init_db(tmp_path / "narad_routes.vd.db")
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
        assert narad_routes.handle_narad_post(
            h1,
            "/api/v1/narad/artifact",
            {"title": "Buck Compensation Plan", "kind": "plan", "content": "1. Check phase margin >= 45 deg"},
        )
        assert h1.status == 200
        aid = h1.body["artifact"]["artifact_id"]

        h2 = _FakeHandler(con)
        assert narad_routes.handle_narad_post(
            h2,
            "/api/v1/narad/artifact/comment",
            {"artifact_id": aid, "anchor": "line:1", "author": "engineer", "comment": "Target >= 55 deg at 3A"},
        )
        assert h2.status == 200 and len(h2.body["artifact"]["comments"]) == 1

        h3 = _FakeHandler(con)
        assert narad_routes.handle_narad_get(h3, "/api/v1/narad/artifacts")
        assert h3.status == 200 and any(a["artifact_id"] == aid for a in h3.body["artifacts"])
    finally:
        con.close()
