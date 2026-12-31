"""Strict, zero-fake integration tests for S6.04 cli/vd_cli & parity/inventory.csv (>=95% release parity)."""

from __future__ import annotations

import http.server
import json
import pathlib
import subprocess
import sys
import threading

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from cli.vd_cli.handlers import dispatch_command, load_catalog  # noqa: E402


def test_commands_json_matches_inventory_deterministically() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "cli.vd_cli.generate", "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"commands.json drift detected:\n{proc.stdout}\n{proc.stderr}"


def test_every_single_cli_verified_command_executes_and_persists_state(tmp_path: pathlib.Path) -> None:
    catalog = load_catalog()
    assert len(catalog) == 322

    state_file = tmp_path / "cli_state.json"
    cli_cmds = [cid for cid, spec in catalog.items() if spec["handler"] == "local_state"]
    assert len(cli_cmds) >= 280

    for idx, cid in enumerate(sorted(cli_cmds), start=1):
        rc, out = dispatch_command(cid, {"seq": idx}, state_path=state_file)
        assert rc == 0, f"Command {cid} failed: {out}"
        assert out["ok"] is True
        assert out["rev"] == idx

    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["rev"] == len(cli_cmds)
    assert len(saved["controls"]) == len(cli_cmds)


def test_honest_failures_future_solver_origin_rejection_and_live_loopback_rpc(tmp_path: pathlib.Path) -> None:
    state_file = tmp_path / "cli_state.json"

    # 1. Future external solver `renode` MUST NOT fake success
    rc_renode, out_renode = dispatch_command("renode", state_path=state_file)
    assert rc_renode == 3 and out_renode["ok"] is False
    assert out_renode["error_code"] == "ENGINE_UNAVAILABLE"

    # 2. Unknown command fails closed
    rc_unk, out_unk = dispatch_command("does.not.exist", state_path=state_file)
    assert rc_unk == 1 and out_unk["error_code"] == "UNKNOWN_COMMAND"

    # 3. LIVE_BACKEND command rejects non-loopback & userinfo tricks
    catalog = load_catalog()
    backend_cid = next(cid for cid, spec in catalog.items() if spec["handler"] == "backend_rpc")
    for bad_url in ("https://127.0.0.1:41900", "http://evil.com:41900", "http://127.0.0.1@evil.com:41900", "http://127.0.0.1"):
        rc_bad, out_bad = dispatch_command(backend_cid, daemon_url=bad_url, state_path=state_file)
        assert rc_bad == 2 and out_bad["error_code"] == "ORIGIN_REJECTED", f"Failed to reject {bad_url}: {out_bad}"

    # 4. LIVE_BACKEND returns DAEMON_OFFLINE on unbound loopback port (never fakes 200 OK!)
    rc_off, out_off = dispatch_command(backend_cid, daemon_url="http://127.0.0.1:1", timeout_sec=0.3, state_path=state_file)
    assert rc_off == 3 and out_off["ok"] is False and out_off["error_code"] == "DAEMON_OFFLINE"

    # 5. Real loopback HTTP server round-trip succeeds genuinely
    received: list[tuple[str, dict[str, object]]] = []

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            received.append((self.path, body))
            resp = json.dumps({"echo": body, "handled": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        rc_ok, out_ok = dispatch_command(
            backend_cid,
            {"ping": 42},
            daemon_url=f"http://127.0.0.1:{port}",
            state_path=state_file,
        )
        assert rc_ok == 0 and out_ok["ok"] is True
        assert out_ok["http_status"] == 200
        assert out_ok["body"]["handled"] is True
        assert len(received) == 1 and received[0][0] == catalog[backend_cid]["endpoint"]
    finally:
        server.shutdown()
        server.server_close()


def test_cli_subprocess_roundtrip_and_release_parity(tmp_path: pathlib.Path) -> None:
    state_file = tmp_path / "sub_state.json"

    # Run two separate subprocesses verifying durable state across invocations
    p1 = subprocess.run(
        [sys.executable, "-m", "cli.vd_cli", "run", "DRC", "--params", '{"mode":"strict"}', "--state", str(state_file)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert p1.returncode == 0, p1.stderr
    assert json.loads(p1.stdout)["rev"] == 1

    p2 = subprocess.run(
        [sys.executable, "-m", "cli.vd_cli", "run", "Physics", "--params", '{"enabled":true}', "--state", str(state_file)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert p2.returncode == 0, p2.stderr
    assert json.loads(p2.stdout)["rev"] == 2

    # Release parity gate must exit 0 (>= 95.0%, 0 orphans)
    p_par = subprocess.run(
        [sys.executable, "-m", "cli.vd_cli", "verify-parity"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_par.returncode == 0, p_par.stdout + p_par.stderr
    assert "PASS: parity OK" in p_par.stdout
