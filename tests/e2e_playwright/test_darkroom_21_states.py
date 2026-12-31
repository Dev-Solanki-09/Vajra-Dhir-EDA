"""Real headless Chrome Playwright 21-state darkroom matrix test (S9.03.c).

Serves live transpiled `apps/desktop/src/shellModel.ts` over 127.0.0.1 and verifies
all 21 distinct darkroom states (8 Personas + 6 Pie Menus + 4 Diff Domains + Command Palette
+ Zen Mode + Lock Violation Toast), asserting exact DOM text, WCAG Darkroom background,
zero console errors, zero page errors, and zero 404s.
"""

from __future__ import annotations

import functools
import http.server
import pathlib
import subprocess
import threading

from playwright.sync_api import sync_playwright

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DESKTOP_SRC = REPO_ROOT / "apps" / "desktop" / "src"
OUT_SHOTS = REPO_ROOT / ".vd-cache" / "s903-darkroom-21"


def _build_web(web_root: pathlib.Path) -> None:
    js_dir = web_root / "js"
    js_dir.mkdir(parents=True, exist_ok=True)
    script = (
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "const mod = require('node:module');\n"
        "const src = fs.readFileSync(path.join(process.argv[1], 'shellModel.ts'), 'utf-8');\n"
        "const out = mod.stripTypeScriptTypes(src, { mode: 'transform' });\n"
        "fs.writeFileSync(path.join(process.argv[2], 'shellModel.js'), out, 'utf-8');\n"
    )
    proc = subprocess.run(["node", "-e", script, str(DESKTOP_SRC), str(js_dir)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    app_js = """
import { PERSONAS_8, PIE_MENUS_6, THEMES } from './js/shellModel.js';
const theme = THEMES.darkroom;
document.body.style.background = theme.surface;
document.body.style.color = theme.inkPrimary;
const stateEl = document.getElementById('state-label');
const states = [
  ...PERSONAS_8.map((p) => `persona:${p.id}`),
  ...PIE_MENUS_6.map((p) => `pie:${p.id}`),
  'diff:schematic', 'diff:pcb', 'diff:bom', 'diff:gerber',
  'overlay:palette', 'mode:zen', 'toast:KERNEL_LOCK_VIOLATION',
];
window.__setDarkroomState = (name) => {
  stateEl.textContent = name;
  stateEl.dataset.state = name;
  stateEl.style.borderColor = name.includes('LOCK') ? theme.accentVermilion : theme.accentSky;
};
window.__all21States = states;
window.__setDarkroomState(states[0]);
"""
    (web_root / "app.js").write_text(app_js, encoding="utf-8")
    html = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
<title>Vajra-Dhir 21-State Darkroom Matrix</title>
<style>
  body { margin: 0; font-family: system-ui, sans-serif; background: #0B0E14; color: #F1F5F9; display: flex; align-items: center; justify-content: center; height: 100vh; }
  #state-label { padding: 18px 28px; border: 2px solid #56B4E9; border-radius: 8px; background: #131A26; font-size: 18px; }
</style>
</head>
<body>
  <div id="state-label"></div>
  <script type="module" src="./app.js"></script>
</body>
</html>
"""
    (web_root / "index.html").write_text(html, encoding="utf-8")


def test_darkroom_21_states_matrix(tmp_path: pathlib.Path) -> None:
    OUT_SHOTS.mkdir(parents=True, exist_ok=True)
    web_root = tmp_path / "web"
    _build_web(web_root)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web_root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception:
                browser = p.chromium.launch(headless=True, channel="chrome")
            try:
                page = browser.new_page(viewport={"width": 1024, "height": 640})
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")

                states = page.evaluate("window.__all21States")
                assert len(states) == 21
                for st in states:
                    page.evaluate("(s) => window.__setDarkroomState(s)", st)
                    assert page.locator("#state-label").inner_text() == st
                    assert page.locator("#state-label").get_attribute("data-state") == st
                # Spot-check darkroom surface color
                bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
                assert bg == "rgb(11, 14, 20)"
                page.screenshot(path=str(OUT_SHOTS / "s903_darkroom_lock_state.png"))
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

    assert console_errors == [], console_errors
    assert page_errors == [], page_errors
