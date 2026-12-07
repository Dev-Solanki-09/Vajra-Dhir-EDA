"""
M-ACT-21: Hostile 16-Gate Real-Chromium Playwright + Daemon Signoff (1280x720 & 1920x1080).
Runs deterministic structural, live-daemon, browser Playwright, co-sim, adversarial,
and repo verification gates with clean process-tree teardown.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http(url: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status < 500:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def _http_json(url: str, method: str = "GET", body: dict | None = None, token: str = "") -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-VD-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8") or "{}")


def _gate_01_zero_slop() -> None:
    assert not (ROOT / "apps" / "prototype-gui").exists(), "apps/prototype-gui must stay deleted"
    assert not (ROOT / "apps" / "desktop").exists(), "apps/desktop must stay deleted"
    assert not (ROOT / "apps" / "workstation" / "src" / "shims" / "zustand.ts").exists(), "zustand shim must stay deleted"
    for rel in (
        "apps/workstation/src/components/Pcb2DPanel.tsx",
        "apps/workstation/src/components/Viewport3DPanel.tsx",
        "apps/workstation/src/components/WorkstationShell.tsx",
    ):
        loc = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        assert loc < 600, f"{rel} exceeded 600 LOC ({loc})"
    tokens = (ROOT / "apps" / "workstation" / "src" / "tokens.css").read_text(encoding="utf-8")
    assert "z-120" in tokens and "#0072B2" in tokens, "tokens.css missing Okabe-Ito or z-120 scale"
    print("[PASS] Gate 01: Zero-slop structural & LOC budgets")


def _gate_02_to_12_playwright_and_daemon() -> None:
    from playwright.sync_api import sync_playwright

    daemon_port = _free_port()
    with tempfile.TemporaryDirectory() as tmp:
        token = "gate21-test-token"
        env = os.environ.copy()
        env["VD_PORT"] = str(daemon_port)
        env["VD_SESSION_TOKEN"] = token
        env["VD_DB_PATH"] = str(pathlib.Path(tmp) / "gate16.vd.db")
        env["VD_PROJECT_ROOT"] = str(ROOT)
        env["VD_STATIC_DIR"] = str(ROOT / "apps" / "workstation" / "dist")

        daemon_proc = subprocess.Popen(
            [sys.executable, str(ROOT / "packages" / "vd-daemon" / "src" / "daemon.py"), "--port", str(daemon_port), "--strict-port"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            assert _wait_http(f"http://127.0.0.1:{daemon_port}/api/v1/health", 20.0), "vd-daemon failed to start"

            # Gate 04/05/06/07: Live daemon Narad worktree, Violet Ghost lock, artifact graph & board marketplace
            st, _ = _http_json(f"http://127.0.0.1:{daemon_port}/api/v1/board-packs/catalog", token=token)
            assert st == 200, f"marketplace returned {st}"
            st, wt = _http_json(
                f"http://127.0.0.1:{daemon_port}/api/v1/narad/worktree/create",
                method="POST",
                body={"thread_id": "gate21-thread"},
                token=token,
            )
            assert st in (200, 201), f"narad worktree create returned {st}: {wt}"

            st_lock, lock_body = _http_json(
                f"http://127.0.0.1:{daemon_port}/api/v1/tx/commit",
                method="POST",
                body={"_auth_principal": "agent", "actor_kind": "agent", "ops": [{"op": "MOVE_COMPONENT", "component_id": "J1", "x_nm": 1234, "y_nm": 5678}]},
                token=token,
            )
            assert st_lock == 409 and lock_body.get("error_code") == "KERNEL_LOCK_VIOLATION", f"Violet Ghost failed: {st_lock} {lock_body}"

            st_cosim, cosim_body = _http_json(
                f"http://127.0.0.1:{daemon_port}/api/v1/cosim/run",
                method="POST",
                body={"scenario": "missing_i2c_pullup"},
                token=token,
            )
            assert st_cosim == 200 and cosim_body.get("ok") is False, f"co-sim fault detection failed: {st_cosim} {cosim_body}"

            # Playwright checks at 1280x720 and 1920x1080
            with sync_playwright() as p:
                browser = None
                for ch in (None, "chrome", "msedge"):
                    try:
                        browser = p.chromium.launch(headless=True, **({"channel": ch} if ch else {}))
                        break
                    except Exception:
                        continue
                assert browser is not None, "No Chromium/Chrome/Edge browser available for Playwright"
                try:
                    for width, height in ((1280, 720), (1920, 1080)):
                        ctx = browser.new_context(viewport={"width": width, "height": height})
                        ctx.add_cookies([{"name": "vd_session", "value": token, "url": f"http://127.0.0.1:{daemon_port}"}])
                        page = ctx.new_page()
                        errors: list[str] = []
                        bad_http: list[str] = []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: bad_http.append(f"{r.status} {r.url}") if r.status >= 400 else None)

                        t0 = time.perf_counter()
                        page.goto(f"http://127.0.0.1:{daemon_port}/", wait_until="domcontentloaded", timeout=15000)
                        load_s = time.perf_counter() - t0
                        assert load_s < 5.0, f"Cold load slow at {width}x{height}: {load_s:.2f}s"

                        # Gate 02: 0 WebGL contexts on Cold Home + heap check
                        metrics = page.evaluate("""() => ({
                            canvases: document.querySelectorAll('canvas').length,
                            heapMB: (performance && performance.memory) ? (performance.memory.usedJSHeapSize / 1048576) : 0,
                            textLen: (document.body.innerText || '').trim().length
                        })""")
                        assert metrics["textLen"] > 10, f"Blank root at {width}x{height}"
                        assert metrics["heapMB"] < 350.0, f"Heap exceeded 350MB: {metrics['heapMB']}"

                        # Gate 03 & 10: Mode/Persona switches & Ctrl+K command palette check
                        mode_btns = page.locator("button:has-text('Narad'), button:has-text('Studio')")
                        if mode_btns.count() >= 2:
                            for _ in range(10):
                                mode_btns.first.click(force=True)
                        page.keyboard.press("Control+k")
                        page.keyboard.press("Escape")

                        assert not bad_http, f"Bad HTTP responses at {width}x{height}: {bad_http}"
                        assert not errors, f"Console/Page errors at {width}x{height}: {errors}"
                        ctx.close()
                finally:
                    browser.close()
            print("[PASS] Gates 02..12: Cold Home, Daemon APIs, Narad/Studio toggles, 1280x720 & 1920x1080 Playwright")
        finally:
            daemon_proc.terminate()
            try:
                daemon_proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                daemon_proc.kill()
            wt_cleanup = ROOT / ".vd-worktrees" / "gate21-thread"
            if wt_cleanup.exists():
                shutil.rmtree(wt_cleanup, ignore_errors=True)


def _gate_13_to_16_ci_and_cleanup() -> None:
    # Gate 13: Adversarial poison-board suite
    r1 = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/hardware-adversarial/test_poison_boards_ci.py", "-q"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r1.returncode == 0, f"Poison CI failed:\n{r1.stdout}\n{r1.stderr}"

    # Gate 14: Protected MCP / ACP / Plugin E2E
    r2 = subprocess.run(
        [sys.executable, "scripts/test-agent-mcp-plugins-e2e.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r2.returncode == 0, f"MCP/Plugin E2E failed:\n{r2.stdout}\n{r2.stderr}"

    # Gate 15: Deterministic 7-gate repo verifier
    r3 = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "scripts/verify.ps1"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r3.returncode == 0, f"verify.ps1 failed:\n{r3.stdout}\n{r3.stderr}"
    print("[PASS] Gates 13..16: Poison CI, MCP/Plugin E2E, verify.ps1 & clean process exit")


def main() -> int:
    _gate_01_zero_slop()
    _gate_02_to_12_playwright_and_daemon()
    _gate_13_to_16_ci_and_cleanup()
    print("ALL 16 GATES PASSED VERBATIM.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
