"""M-ACT-06 (M-CRIT-03, M-CRIT-04) regression tests: SQLite concurrency torture & _tx_actor_ctx reset."""

from __future__ import annotations

import concurrent.futures
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import broker  # noqa: E402
from board_store import init_db  # noqa: E402

_TEST_TOKEN = "vd-m-act-06-token"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _req(base: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"X-VD-Token": _TEST_TOKEN}
    if data is not None:
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_sqlite_tx_always_resets_actor_ctx_on_success_and_error(tmp_path: pathlib.Path) -> None:
    db_path = tmp_path / "test.vd.db"
    con = init_db(db_path)
    try:
        row0 = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
        assert tuple(row0) == ("readonly_untrusted", 0)

        with broker.broker_tx(con, actor_kind="human", allow_lock_override=1):
            inside = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
            assert tuple(inside) == ("human", 1)

        after_ok = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
        assert tuple(after_ok) == ("readonly_untrusted", 0)

        try:
            with broker.broker_tx(con, actor_kind="human", allow_lock_override=1):
                raise RuntimeError("boom")
        except RuntimeError:
            pass

        after_err = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
        assert tuple(after_err) == ("readonly_untrusted", 0)
    finally:
        con.close()


def test_16_thread_sqlite_concurrency_torture_zero_errors() -> None:
    port = _free_port()
    with tempfile.TemporaryDirectory(prefix="vd_m_act_06_", ignore_cleanup_errors=True) as tmp_dir:
        tmp = pathlib.Path(tmp_dir)
        env = dict(os.environ)
        env["VD_DB_DIR"] = str(tmp / "db")
        env["VD_SESSION_TOKEN"] = _TEST_TOKEN

        proc = subprocess.Popen(
            [sys.executable, "packages/vd-daemon/src/daemon.py", str(port)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(80):
                try:
                    code, _ = _req(base, "GET", "/api/v1/health")
                    if code == 200:
                        break
                except Exception:
                    time.sleep(0.1)
            else:
                raise TimeoutError("vd-daemon failed to start")

            st_b, board = _req(base, "GET", "/api/v1/board")
            assert st_b == 200
            unlocked = [c for c in board.get("components", []) if not c.get("locked")]
            assert unlocked, "Expected at least one unlocked component"
            cid = unlocked[0]["id"]

            errors: list[str] = []

            def _worker(idx: int) -> None:
                deadline = time.monotonic() + 3.0
                step = 0
                while time.monotonic() < deadline:
                    op = (idx + step) % 3
                    try:
                        if op == 0:
                            st, res = _req(base, "POST", "/api/v1/agent-simulate-move", {
                                "component_id": cid,
                                "dx_nm": 10_000,
                                "dy_nm": 0,
                            })
                            if st not in (200, 409):
                                errors.append(f"move status {st}: {res}")
                        elif op == 1:
                            st, res = _req(base, "GET", "/api/v1/board")
                            if st != 200:
                                errors.append(f"board status {st}: {res}")
                        else:
                            st, res = _req(base, "POST", "/api/v1/undo", {})
                            if st not in (200, 400):
                                errors.append(f"undo status {st}: {res}")
                    except Exception as exc:
                        errors.append(f"exc: {exc}")
                    step += 1

            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
                futs = [pool.submit(_worker, i) for i in range(16)]
                for f in futs:
                    f.result()

            assert errors == [], f"Concurrency torture errors: {errors[:5]}"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
