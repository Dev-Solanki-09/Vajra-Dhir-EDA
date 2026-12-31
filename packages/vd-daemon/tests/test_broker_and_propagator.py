"""Task 3.1A tests: Single-writer broker.py, durable MCP handle schema, ADR, worktrees & magic verifier."""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

from board_store import init_db, seed_reference_board  # noqa: E402


def test_broker_tx_pragmas_and_actor_ctx_reset(tmp_path: pathlib.Path) -> None:
    import broker

    db_path = tmp_path / "broker_pragmas.vd.db"
    con = init_db(db_path)
    lock_path = tmp_path / ".vd-cache" / "hwir.lock"
    try:
        with broker.broker_tx(con, actor_kind="human", allow_lock_override=1, lock_path=lock_path) as tx_con:
            row = tx_con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
            assert row is not None and row[0] == "human" and int(row[1]) == 1
            assert lock_path.is_file()
            cache_sz = int(tx_con.execute("PRAGMA cache_size").fetchone()[0])
            wal_auto = int(tx_con.execute("PRAGMA wal_autocheckpoint").fetchone()[0])
            assert cache_sz == -16000
            assert wal_auto == 1000

        after = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
        assert after is not None and after[0] == "readonly_untrusted" and int(after[1]) == 0

        # Error inside broker_tx must roll back and still reset _tx_actor_ctx
        with pytest.raises(RuntimeError, match="boom"):
            with broker.broker_tx(con, actor_kind="human", allow_lock_override=1, lock_path=lock_path):
                raise RuntimeError("boom")

        after_err = con.execute("SELECT actor_kind, allow_lock_override FROM _tx_actor_ctx WHERE singleton = 1").fetchone()
        assert after_err is not None and after_err[0] == "readonly_untrusted" and int(after_err[1]) == 0
    finally:
        con.close()


def test_commit_tx_base_rev_409_locked_423_history_and_undo_redo(tmp_path: pathlib.Path) -> None:
    import broker

    db_path = tmp_path / "commit_tx.vd.db"
    history_dir = tmp_path / ".vd-history"
    con = init_db(db_path)
    try:
        seed_reference_board(con)
        unlocked = con.execute("SELECT id, x_nm, y_nm FROM components WHERE locked = 0 LIMIT 1").fetchone()
        locked = con.execute("SELECT id, x_nm, y_nm FROM components WHERE locked = 1 LIMIT 1").fetchone()
        assert unlocked is not None and locked is not None
        uid, ux, uy = str(unlocked[0]), int(unlocked[1]), int(unlocked[2])
        lid, lx, ly = str(locked[0]), int(locked[1]), int(locked[2])

        cur_rev = int(con.execute("SELECT rev_lamport FROM projects LIMIT 1").fetchone()[0])

        # Stale base_rev -> 409 REVISION_CONFLICT
        st_409, body_409 = broker.commit_tx(
            con,
            {
                "_auth_principal": "human",
                "actor_kind": "human",
                "base_rev": cur_rev + 99,
                "ops": [{"op": "MOVE_COMPONENT", "component_id": uid, "x_nm": ux + 1_000_000, "y_nm": uy}],
            },
            history_dir=history_dir,
        )
        assert st_409 == 409
        assert body_409["error_code"] == "REVISION_CONFLICT"

        # Agent touching locked=1 -> 423 KERNEL_LOCK_VIOLATION
        st_423, body_423 = broker.commit_tx(
            con,
            {
                "_auth_principal": "agent",
                "actor_kind": "agent",
                "base_rev": cur_rev,
                "ops": [{"op": "MOVE_COMPONENT", "component_id": lid, "x_nm": lx + 1_000_000, "y_nm": ly}],
            },
            history_dir=history_dir,
        )
        assert st_423 == 423
        assert body_423["error_code"] == "KERNEL_LOCK_VIOLATION"

        # Valid commit writes rolling .vd-history/rev_<N>.patch.json
        st_ok, body_ok = broker.commit_tx(
            con,
            {
                "_auth_principal": "human",
                "actor_kind": "human",
                "base_rev": cur_rev,
                "ops": [{"op": "MOVE_COMPONENT", "component_id": uid, "x_nm": ux + 3_000_000, "y_nm": uy}],
            },
            history_dir=history_dir,
            proj_dir=tmp_path,
        )
        assert st_ok == 200
        new_rev = int(body_ok["rev_id"])
        assert new_rev == cur_rev + 1
        patch_file = history_dir / f"rev_{new_rev}.patch.json"
        assert patch_file.is_file()
        patch_data = json.loads(patch_file.read_text(encoding="utf-8"))
        assert patch_data["rev_id"] == new_rev

        # Undo & Redo
        st_u, _ = broker.undo_or_redo_tx(con, redo=False, proj_dir=tmp_path)
        assert st_u == 200
        assert int(con.execute("SELECT x_nm FROM components WHERE id = ?", (uid,)).fetchone()[0]) == ux

        st_r, _ = broker.undo_or_redo_tx(con, redo=True, proj_dir=tmp_path)
        assert st_r == 200
        assert int(con.execute("SELECT x_nm FROM components WHERE id = ?", (uid,)).fetchone()[0]) == ux + 3_000_000
    finally:
        con.close()


def test_adr_decisions_and_speculative_worktree_lifecycle(tmp_path: pathlib.Path) -> None:
    import broker

    db_path = tmp_path / "wt.vd.db"
    wt_root = tmp_path / ".vd-worktrees"
    con = init_db(db_path)
    try:
        seed_reference_board(con)
        proj_id = str(con.execute("SELECT id FROM projects LIMIT 1").fetchone()[0])

        # ADR add + list
        adr = broker.decision_add(
            con,
            project_id=proj_id,
            title="Use 4L 7628 stackup",
            rationale="90-ohm USB diff pair and solid In1.Cu GND plane",
            constraints={"impedance_ohm": 90},
        )
        assert adr["decision_id"]
        listed = broker.decision_list(con, project_id=proj_id)
        assert len(listed) == 1 and listed[0]["title"] == "Use 4L 7628 stackup"

        # Worktree create, edit unlocked + attempt locked, compare, merge
        wt = broker.branch_create(con, branch_id="opt-a", worktrees_root=wt_root, main_db=db_path)
        assert wt["db_path"].is_file()

        wt_con = sqlite3.connect(str(wt["db_path"]))
        try:
            unlocked_id, ux = wt_con.execute("SELECT id, x_nm FROM components WHERE locked = 0 LIMIT 1").fetchone()
            locked_id, lx = wt_con.execute("SELECT id, x_nm FROM components WHERE locked = 1 LIMIT 1").fetchone()
            wt_con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'human', allow_lock_override = 1 WHERE singleton = 1")
            wt_con.execute("UPDATE components SET x_nm = ? WHERE id = ?", (int(ux) + 5_000_000, unlocked_id))
            wt_con.execute("UPDATE components SET x_nm = ? WHERE id = ?", (int(lx) + 5_000_000, locked_id))
            wt_con.execute("UPDATE _tx_actor_ctx SET actor_kind = 'readonly_untrusted', allow_lock_override = 0 WHERE singleton = 1")
            wt_con.commit()
        finally:
            wt_con.close()

        cmp_res = broker.branch_compare(con, branch_id="opt-a", worktrees_root=wt_root)
        assert cmp_res["changed_count"] == 2
        assert len(cmp_res["lock_conflicts"]) == 1

        merge_res = broker.branch_merge(con, branch_id="opt-a", worktrees_root=wt_root)
        assert merge_res["merged_count"] == 1
        assert len(merge_res["violet_ghosts"]) == 1
        # Unlocked entity updated, locked entity preserved!
        assert int(con.execute("SELECT x_nm FROM components WHERE id = ?", (unlocked_id,)).fetchone()[0]) == int(ux) + 5_000_000
        assert int(con.execute("SELECT x_nm FROM components WHERE id = ?", (locked_id,)).fetchone()[0]) == int(lx)
    finally:
        con.close()


def test_verify_artifact_magic_all_eight_formats_and_spoof_rejection(tmp_path: pathlib.Path) -> None:
    import broker

    valid_samples = {
        "gerber": b"G04 Vajra Gerber*\n%FSLAX46Y46*%\n%MOMM*%\nM02*\n",
        "excellon": b"M48\nMETRIC,TZ\nT1C0.300\n%\nM30\n",
        "step": b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n",
        "kicad_pcb": b'(kicad_pcb (version 20240108) (generator "vajra"))\n',
        "kicad_sch": b'(kicad_sch (version 20231120) (generator "vajra"))\n',
        "pdf": b"%PDF-1.7\n%Vajra-Dhir Dossier\n%%EOF\n",
        "ipc2581": b'<?xml version="1.0"?><IPC-2581 revision="C"></IPC-2581>',
        "gds": b"\x00\x06\x00\x02\x02\x58\x00\x1c\x01\x02\x00\x00\x00\x00\x00\x00",
    }

    for kind, payload in valid_samples.items():
        good = tmp_path / f"good.{kind}"
        good.write_bytes(payload)
        ok, msg = broker.verify_artifact_magic(good, kind)
        assert ok is True, f"Expected valid {kind}, got {msg}"

        tiny = tmp_path / f"tiny.{kind}"
        tiny.write_bytes(b"short")
        ok_t, _ = broker.verify_artifact_magic(tiny, kind)
        assert ok_t is False

        spoof = tmp_path / f"spoof.{kind}"
        spoof.write_bytes(b"NOT_A_REAL_HEADER_AT_ALL_0123456789")
        ok_s, _ = broker.verify_artifact_magic(spoof, kind)
        assert ok_s is False


def test_durable_mcp_handles_constraints_and_cross_principal_isolation(tmp_path: pathlib.Path) -> None:
    import broker

    db_path = tmp_path / "handles.vd.db"
    con = init_db(db_path)
    try:
        broker.ensure_mcp_handle_tables(con)

        # CHECK constraint rejects invalid status
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO mcp_task_handles (task_id, principal_id, status, ttl_ms, expires_at_utc, rev_id) "
                "VALUES ('bad-1', 'agent-a', 'bogus_status', 60000, '2026-12-12T00:00:00Z', 1)"
            )

        t1 = broker.create_task_handle(con, "agent-a", rev_id=7, ttl_ms=30_000, input_requests=[{"kind": "form"}])
        assert len(t1["task_id"]) >= 32  # >= 128-bit CSPRNG token_urlsafe(24)
        assert t1["status"] == "working"
        assert t1["principal_id"] == "agent-a"

        got = broker.get_task_handle(con, t1["task_id"], "agent-a")
        assert got["task_id"] == t1["task_id"] and got["rev_id"] == 7

        # Unknown ID vs cross-principal lookup MUST raise byte-identical error message
        with pytest.raises(broker.HandleNotFoundError) as exc_unknown:
            broker.get_task_handle(con, "nonexistent-task-id-0000", "agent-a")
        with pytest.raises(broker.HandleNotFoundError) as exc_cross:
            broker.get_task_handle(con, t1["task_id"], "agent-b")
        assert str(exc_unknown.value) == str(exc_cross.value) == "Handle not found"

        with pytest.raises(broker.HandleNotFoundError) as exc_upd_cross:
            broker.update_task_handle(con, t1["task_id"], "agent-b", status="completed")
        assert str(exc_upd_cross.value) == str(exc_unknown.value)

        with pytest.raises(broker.HandleNotFoundError) as exc_cancel_cross:
            broker.request_task_cancel(con, t1["task_id"], "agent-b")
        assert str(exc_cancel_cross.value) == str(exc_unknown.value)

        # Elicitation handle lifecycle & cross-principal isolation
        e1 = broker.create_elicitation_handle(
            con,
            "agent-a",
            rev_id=7,
            ttl_ms=60_000,
            task_id=t1["task_id"],
            input_requests=[{"prompt": "Approve fab signoff?"}],
        )
        assert len(e1["handle_id"]) >= 32
        assert e1["status"] == "input_required"

        with pytest.raises(broker.HandleNotFoundError) as exc_elicit_unknown:
            broker.resolve_elicitation_handle(con, "nonexistent-handle", "agent-a")
        with pytest.raises(broker.HandleNotFoundError) as exc_elicit_cross:
            broker.resolve_elicitation_handle(con, e1["handle_id"], "agent-b")
        assert str(exc_elicit_unknown.value) == str(exc_elicit_cross.value) == "Handle not found"

        resolved = broker.resolve_elicitation_handle(
            con,
            e1["handle_id"],
            "agent-a",
            status="completed",
            result_or_error={"approved": True},
        )
        assert resolved["status"] == "completed"
        assert resolved["result_or_error"] == {"approved": True}

        cancelled = broker.request_task_cancel(con, t1["task_id"], "agent-a")
        assert cancelled["cancel_requested"] == 1
        assert cancelled["status"] == "cancelled"
    finally:
        con.close()


def test_propagator_multiplexed_ws_session_rpc_and_kicad_named_pipe_discovery(monkeypatch, tmp_path: pathlib.Path) -> None:
    import socket as _sock
    import threading
    import propagator
    from kicad import cli_runner

    # 1. KiCad IPC discovery never uses %TEMP%\kicad\api.sock on win32 and honors overrides
    monkeypatch.delenv("KICAD_API_SOCKET", raising=False)
    monkeypatch.delenv("KICAD_API_TOKEN", raising=False)
    monkeypatch.setattr(cli_runner.sys, "platform", "win32")
    monkeypatch.setattr(cli_runner.os, "listdir", lambda p: ["kicad-api-9999"] if p == r"\\.\pipe" else [])
    ep = cli_runner._discover_kicad_ipc_endpoint()
    assert ep == r"\\.\pipe\kicad-api-9999"
    assert "%TEMP%" not in ep and "api.sock" not in ep

    monkeypatch.setenv("KICAD_API_SOCKET", r"\\.\pipe\kicad-api-custom")
    monkeypatch.setenv("KICAD_API_TOKEN", "tok-123")
    probe = cli_runner.probe_kicad_ipc()
    assert probe["scope"] == "pcb_editor_only"
    assert probe["ipc_endpoint"] == r"\\.\pipe\kicad-api-custom"
    assert probe["token_configured"] is True

    # 2. Single /ws/session multiplexed channel carries both Tier-1 STATE_DELTA and ui-control RPC
    from ws_framing import encode_ws_frame, read_ws_message

    s_srv, s_cli = _sock.socketpair()
    try:
        stop_ev = threading.Event()

        class _FakeHeaders:
            def get(self, k: str, default: str | None = None) -> str | None:
                return "dGhlIHNhbXBsZSBub25jZQ==" if k.lower() == "sec-websocket-key" else default

        class _FakeHandler:
            headers = _FakeHeaders()
            connection = s_srv
            server = None

            def send_response(self, code: int, msg: str = "") -> None:
                pass

            def send_header(self, k: str, v: str) -> None:
                pass

            def end_headers(self) -> None:
                pass

        import urllib.parse
        t = threading.Thread(
            target=propagator.handle_ws_session,
            args=(_FakeHandler(), urllib.parse.urlparse("/ws/session?tab_id=tab-1")),
            kwargs={"shutdown_event": stop_ev, "host": "127.0.0.1", "default_port": 41900},
            daemon=True,
        )
        t.start()

        # Drain HTTP upgrade headers if written or initial hello JSON frame
        s_cli.settimeout(2.0)
        op, payload = read_ws_message(s_cli, require_masked=False)
        hello = json.loads(payload.decode("utf-8"))
        assert hello["type"] == "hello" and hello["tab_id"] == "tab-1"

        # Tier-1 STATE_DELTA push over same /ws/session socket
        propagator.emit_tier1_delta({"type": "STATE_DELTA", "rev_id": 42, "changed_entities": ["R1"]})
        op2, p2 = read_ws_message(s_cli, require_masked=False)
        ev2 = json.loads(p2.decode("utf-8"))
        assert ev2["type"] == "STATE_DELTA" and ev2["rev_id"] == 42

        # Reverse UI-Control RPC over same /ws/session socket
        rpc_res_holder: dict = {}

        def _call_rpc() -> None:
            rpc_res_holder["res"] = propagator.dispatch_session_ui_rpc("ui_get_state", {}, timeout_s=2.0)

        rpc_t = threading.Thread(target=_call_rpc, daemon=True)
        rpc_t.start()
        _, rpc_req_bytes = read_ws_message(s_cli, require_masked=False)
        rpc_req = json.loads(rpc_req_bytes.decode("utf-8"))
        assert rpc_req["method"] == "ui_get_state"
        s_cli.sendall(encode_ws_frame(0x1, json.dumps({"jsonrpc": "2.0", "id": rpc_req["id"], "result": {"ok": True, "revId": 42}}).encode("utf-8")))
        rpc_t.join(timeout=2.0)
        assert rpc_res_holder["res"]["revId"] == 42

        stop_ev.set()
        s_cli.sendall(encode_ws_frame(0x8, b""))
        t.join(timeout=2.0)
    finally:
        s_cli.close()
        s_srv.close()


def test_facade_deleted_and_phase3_hygiene() -> None:
    """Task 3.4C exit gate: temporary strangler-fig facades deleted & zero legacy refs remain."""
    import re

    repo_root = pathlib.Path(__file__).resolve().parents[3]
    daemon_src = repo_root / "packages" / "vd-daemon" / "src"

    for facade in ("db_tx.py", "sync_propagator.py", "mcp_live_server.py"):
        assert not (daemon_src / facade).exists(), f"Strangler-fig facade must be deleted: {facade}"

    import_re = re.compile(
        r"(?m)^\s*(?:from\s+\.?(?:db_tx|sync_propagator|mcp_live_server)\s+import|"
        r"import\s+(?:db_tx|sync_propagator|mcp_live_server)\b)"
    )
    offenders: list[str] = []
    for base in (repo_root / "packages", repo_root / "scripts"):
        if not base.is_dir():
            continue
        for py in base.rglob("*.py"):
            if "__pycache__" in py.parts or ".venv" in py.parts:
                continue
            txt = py.read_text(encoding="utf-8", errors="replace")
            if import_re.search(txt):
                offenders.append(str(py.relative_to(repo_root)))
    assert not offenders, f"Deleted facade imports still remain: {offenders}"

    # Zero @modelcontextprotocol/sdk v1 in any package.json
    sdk_v1_hits: list[str] = []
    for pkg_json in [repo_root / "package.json", *repo_root.glob("apps/*/package.json"), *repo_root.glob("packages/*/package.json")]:
        if pkg_json.is_file() and '"@modelcontextprotocol/sdk"' in pkg_json.read_text(encoding="utf-8", errors="replace"):
            sdk_v1_hits.append(str(pkg_json.relative_to(repo_root)))
    assert not sdk_v1_hits, f"Legacy @modelcontextprotocol/sdk v1 found in: {sdk_v1_hits}"

    # Zero deprecated SEP-2577 or forbidden tasks/list|tasks/result MethodBindings in mcp_protocol_2026.py
    mcp_txt = (daemon_src / "mcp_protocol_2026.py").read_text(encoding="utf-8")
    for forbidden in (
        'MethodBinding("sampling/createMessage"',
        'MethodBinding("roots/list"',
        'MethodBinding("logging/setLevel"',
        'MethodBinding("tasks/list"',
        'MethodBinding("tasks/result"',
    ):
        assert forbidden not in mcp_txt, f"Forbidden MCP binding found: {forbidden}"


