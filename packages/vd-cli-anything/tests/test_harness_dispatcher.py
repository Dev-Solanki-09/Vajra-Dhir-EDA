"""TDD tests for Task 3.2C: CLI-Anything converter (harness_factory) & vd harness dispatcher."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

_PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
_REPO_ROOT = _PKG_ROOT.parents[1]


def test_load_convertible_targets_excludes_cli_anything_and_no_stub_bloat() -> None:
    from cli_anything.vd_common.harness_factory import load_convertible_targets

    before_hooks = list(sys.meta_path)
    targets = load_convertible_targets()
    names = {t["name"] for t in targets}

    assert len(targets) == 213, f"Expected 214 manifest entries minus CLI-Anything = 213, got {len(targets)}"
    assert "CLI-Anything" not in names
    assert "ngspice" in names
    assert list(sys.meta_path) == before_hooks

    # Verify zero 211 stub directories pre-created under cli_anything/
    ns_dirs = {p.name for p in (_PKG_ROOT / "cli_anything").iterdir() if p.is_dir() and p.name != "__pycache__"}
    assert ns_dirs == {"vd_common", "vajra", "vault", "kicad"}


def test_list_harnesses_and_get_skill() -> None:
    from cli_anything.vd_common.harness_factory import get_harness_skill, list_harnesses

    listing = list_harnesses()
    installed = {h["project"] for h in listing["installed"]}
    assert installed == {"vajra", "vault", "kicad"}
    assert listing["convertible_count"] == 0

    dev_listing = list_harnesses(include_dev_scaffolds=True)
    assert dev_listing["convertible_count"] == 213

    skill_info = get_harness_skill("vajra")
    assert skill_info["project"] == "vajra"
    assert "cli-anything-vajra" in skill_info["content"]


def test_convert_project_to_harness_emits_pep420_click_skeleton(tmp_path: pathlib.Path) -> None:
    from cli_anything.vd_common.harness_factory import convert_project_to_harness, materialize_harness

    assert materialize_harness is convert_project_to_harness

    with pytest.raises(ValueError, match="CLI-Anything"):
        convert_project_to_harness("CLI-Anything", tmp_path)

    res = convert_project_to_harness("ngspice", tmp_path)
    out_pkg = pathlib.Path(res["package_dir"])
    assert not (tmp_path / "cli_anything" / "__init__.py").exists()
    assert (out_pkg / "__init__.py").is_file()
    assert (out_pkg / "ngspice_cli.py").is_file()
    assert (tmp_path / "NGSPICE.md").is_file()
    assert (tmp_path / "SKILL.md").is_file()
    assert (out_pkg / "tests" / "test_core.py").is_file()

    cli_src = (out_pkg / "ngspice_cli.py").read_text(encoding="utf-8")
    assert "import click" in cli_src
    assert "argparse" not in cli_src
    assert "sync-ui" in cli_src
    assert "sync_to_human_workstation" in cli_src


def test_convert_all_targets_and_on_demand_run_across_213_projects(tmp_path: pathlib.Path) -> None:
    from cli_anything.vd_common.harness_factory import convert_all_targets, list_harnesses, run_harness

    listing = list_harnesses()
    assert all(h["harness_tier"] == "bespoke" and h["backend_integrated"] is True for h in listing["installed"])

    batch = convert_all_targets(out_dir=tmp_path)
    assert batch["converted_count"] == 213
    assert "CLI-Anything" not in batch["converted_projects"]
    assert not (tmp_path / "cli_anything" / "__init__.py").exists()

    # Any of the 213 integrated projects can run agent-native + human-integrated on demand and labels scaffolds honestly
    res = run_harness("ngspice", ["info", "--json"], materialize_root=tmp_path)
    assert res["returncode"] == 0, res
    info = json.loads(res["stdout"])
    assert info["project"] == "ngspice"
    assert info["harness_tier"] == "scaffold"
    assert info["backend_integrated"] is False
    assert info["human_integration"]["loopback_url"].startswith("http://127.0.0.1:")

    skill_text = (tmp_path / "SKILL.md").read_text(encoding="utf-8")
    assert "harness_tier: scaffold" in skill_text
    assert "backend_integrated: false" in skill_text


def test_human_bridge_loopback_sync_and_offline_fallback() -> None:
    import http.server
    import threading
    from cli_anything.vd_common.human_bridge import is_strict_loopback_url, sync_to_human_workstation

    assert is_strict_loopback_url("http://127.0.0.1:41900") is True
    assert is_strict_loopback_url("http://localhost:41900") is True
    assert is_strict_loopback_url("http://[::1]:41900") is True
    assert is_strict_loopback_url("https://127.0.0.1:41900") is False
    assert is_strict_loopback_url("http://127.0.0.1@evil.com") is False
    assert is_strict_loopback_url("http://user:pass@127.0.0.1:41900") is False

    received: list[dict] = []

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            received.append({"path": self.path, "body": body})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"applied":true,"rev_id":42,"type":"STATE_DELTA"}')

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        res = sync_to_human_workstation(
            project="ngspice",
            action="run-tran",
            payload={"rev_id": 5, "summary": "Buck transient"},
            base_url=f"http://127.0.0.1:{port}",
        )
        assert res["synced"] is True
        assert len(received) == 1
        assert received[0]["path"] == "/api/v1/tx/preview"
    finally:
        srv.shutdown()
        srv.server_close()

    offline = sync_to_human_workstation(
        project="ngspice",
        action="run-tran",
        payload={"rev_id": 5},
        base_url="http://127.0.0.1:1",
    )
    assert offline["synced"] is False
    assert offline["offline_standalone"] is True


def test_commit_board_ops_routes_to_live_daemon_without_split_brain(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import http.server
    import threading
    from cli_anything.vajra.core.board_session import commit_board_ops, init_board_db

    db_path = tmp_path / "splitbrain.vd.db"
    init_board_db(db_path, seed=True)
    calls: list[str] = []

    class _TxHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            calls.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"applied":true,"rev_id":99,"type":"STATE_DELTA"}')

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TxHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("VD_DAEMON_URL", f"http://127.0.0.1:{port}")
        res = commit_board_ops(db_path, ops=[], summary="daemon authoritative commit")
        assert res["via_daemon"] is True
        assert res["offline_standalone"] is False
        assert res["rev_id"] == 99
        assert calls == ["/api/v1/tx/commit"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_run_harness_dispatches_installed_vajra_and_cli_preserves_compile(tmp_path: pathlib.Path) -> None:
    from cli_anything.vd_common.harness_factory import run_harness

    db_path = tmp_path / "disp.vd.db"
    res_init = run_harness("vajra", ["init-board", "--db", str(db_path), "--seed", "--json"])
    assert res_init["returncode"] == 0, res_init
    assert json.loads(res_init["stdout"])["seeded"] is True

    main_rs = (_REPO_ROOT / "packages" / "cli" / "src" / "main.rs").read_text(encoding="utf-8")
    assert "WireHarnessCompiler::compile" in main_rs
    assert '"list"' in main_rs and '"convert"' in main_rs and '"materialize"' in main_rs
