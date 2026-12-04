"""M-ACT-04 (M-CRIT-12, M-CRIT-13) regression tests: fs/browse confinement & ConPTY env/shell allowlists."""

from __future__ import annotations

import json
import os
import pathlib
import sys
from typing import Any, Dict

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON_SRC = _ROOT / "packages" / "vd-daemon" / "src"
if str(_DAEMON_SRC) not in sys.path:
    sys.path.insert(0, str(_DAEMON_SRC))

import fs_pty_routes  # noqa: E402
import pty_win  # noqa: E402


class _FakeHandler:
    def __init__(self, full_path: str) -> None:
        self.path = full_path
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


def test_fs_browse_blocks_windows_and_host_traversal(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "board.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
    monkeypatch.setattr(fs_pty_routes, "_ensure_active_workspace", lambda: ws)

    for bad_path in ("C:\\Windows", "C:\\", "/etc", str(tmp_path)):
        h = _FakeHandler(f"/api/v1/fs/browse?path={bad_path}")
        handled = fs_pty_routes.handle_fs_pty_get(h, "/api/v1/fs/browse", h.path)
        assert handled is True
        assert h.status == 403
        data = json.loads(h.body.decode("utf-8"))
        assert data["error"] == "PATH_OUTSIDE_WORKSPACE"

    h_ok = _FakeHandler(f"/api/v1/fs/browse?path={ws}")
    assert fs_pty_routes.handle_fs_pty_get(h_ok, "/api/v1/fs/browse", h_ok.path) is True
    assert h_ok.status == 200
    data_ok: Dict[str, Any] = json.loads(h_ok.body.decode("utf-8"))
    assert data_ok["drives"] == []
    assert any(e["name"] == "board.kicad_pcb" for e in data_ok["entries"])


def test_pty_env_allowlist_and_shell_validation(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret_tok = "SUPER_SECRET_VD_TOKEN_999"
    clean = pty_win._build_sanitized_pty_env({
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", "C:\\Windows"),
        "VD_SESSION_TOKEN": secret_tok,
        "VD_VAULT_PASSPHRASE": "secret-passphrase",
        "OPENAI_API_KEY": "sk-secret",
    })
    assert "VD_SESSION_TOKEN" not in clean
    assert "VD_VAULT_PASSPHRASE" not in clean
    assert "OPENAI_API_KEY" not in clean
    assert clean["PYTHONUTF8"] == "1"

    assert pty_win._resolve_win_pty_shell("") == pty_win._DEFAULT_WIN_PTY_SHELL
    assert pty_win._resolve_win_pty_shell("powershell.exe -NoLogo") == "powershell.exe -NoLogo"
    with pytest.raises(ValueError):
        pty_win._resolve_win_pty_shell("calc.exe")
    with pytest.raises(ValueError):
        pty_win._resolve_win_pty_shell("cmd.exe & calc.exe")

    if sys.platform == "win32":
        monkeypatch.setenv("VD_SESSION_TOKEN", secret_tok)
        monkeypatch.setenv("VD_PTY_SHELL", "cmd.exe /C echo TOKEN=[%VD_SESSION_TOKEN%]")
        proc = pty_win.WorkspacePty(cwd=tmp_path)
        try:
            out = b""
            for _ in range(20):
                chunk = proc.read(4096)
                if not chunk:
                    break
                out += chunk
                if b"TOKEN=[" in out:
                    break
            text = out.decode("utf-8", errors="replace")
            assert "TOKEN=[" in text
            assert secret_tok not in text
        finally:
            proc.close()
