"""Real headless Chrome Playwright E2E test for S6.02 (HUD Ghosts, 1-Drag=1-Undo, IPC-7351 Wizard,
Offline Monaco LRU-8 & Live 5,000-Net Constraint Manager < 16 ms).

Serves live transpiled apps/desktop/src/*.ts over 127.0.0.1 using pure DOM APIs
(zero .innerHTML, zero mocks, zero skips).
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
OUT_SHOTS = REPO_ROOT / ".vd-cache" / "s602-editors" / "screenshots"

TS_MODULES = [
    "shellModel.ts",
    "undoStack.ts",
    "hudGhosts.ts",
    "editorsAndWizards.ts",
    "codeAndConstraintEngine.ts",
]


def _build_web(web_root: pathlib.Path) -> None:
    js_dir = web_root / "js"
    js_dir.mkdir(parents=True, exist_ok=True)
    script = (
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "const mod = require('node:module');\n"
        "const srcDir = process.argv[1];\n"
        "const outDir = process.argv[2];\n"
        "const files = JSON.parse(process.argv[3]);\n"
        "for (const f of files) {\n"
        "  const src = fs.readFileSync(path.join(srcDir, f), 'utf-8');\n"
        "  let out = mod.stripTypeScriptTypes(src, { mode: 'transform' });\n"
        "  out = out.replace(/from\\s+'(\\.\\/[^']+)\\.ts'/g, \"from '$1.js'\");\n"
        "  fs.writeFileSync(path.join(outDir, f.replace(/\\.ts$/, '.js')), out, 'utf-8');\n"
        "}\n"
    )
    import json

    proc = subprocess.run(
        ["node", "-e", script, str(DESKTOP_SRC), str(js_dir), json.dumps(TS_MODULES)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stripTypeScriptTypes failed: {proc.stderr}"

    app_js = """
import { THEMES } from './js/shellModel.js';
import { UndoStack } from './js/undoStack.js';
import {
  DragBatchController,
  computeAltitudeCreepageGhost,
  computeDecouplingTetherGhost,
  computeImpedanceHudGhost,
  computeSplitPlaneHaloGhost,
} from './js/hudGhosts.js';
import { generateQfnFootprintWizard } from './js/editorsAndWizards.js';
import { ConstraintManager, MonacoTabLruCache } from './js/codeAndConstraintEngine.js';

const theme = THEMES.darkroom;
document.body.style.background = theme.surface;
document.body.style.color = theme.inkPrimary;

const undo = new UndoStack(100);
const dragCtrl = new DragBatchController(undo);
const lru = new MonacoTabLruCache(8);

let u1 = { id: 'U1', xNm: 10_000_000n, yNm: 10_000_000n, rotationMdeg: 0, locked: false };
const j1 = { id: 'J1', xNm: 2_000_000n, yNm: 2_000_000n, rotationMdeg: 0, locked: true };
const capPad = { xNm: 12_000_000n, yNm: 10_000_000n };
const splitGap = { id: 'SPLIT_1', segment: { a: { xNm: 20_000_000n, yNm: 0n }, b: { xNm: 20_000_000n, yNm: 40_000_000n } } };
let altitudeM = 2000;
let lastError = '';
let lastDragStartPx = null;

const u1El = document.getElementById('part-u1');
const j1El = document.getElementById('part-j1');
const hudImp = document.getElementById('hud-imp');
const hudHalo = document.getElementById('hud-halo');
const hudTether = document.getElementById('hud-tether');
const hudAlt = document.getElementById('hud-alt');
const toastEl = document.getElementById('toast');
const altInput = document.getElementById('alt-slider');
const wizOut = document.getElementById('wiz-out');
const lruOut = document.getElementById('lru-out');
const cmOut = document.getElementById('cm-out');

function pxToNm(px) { return BigInt(Math.round(px)) * 100_000n; } // 1 px = 0.1 mm
function nmToPx(nm) { return Number(nm / 100_000n); }

function renderHud(comp) {
  const imp = computeImpedanceHudGhost({
    traceLengthNm: 25_000_000n + (comp.xNm - 10_000_000n),
    widthNm: 280_000n,
    dielectricHeightNm: 180_000n,
    copperThicknessNm: 35_000n,
    er: 4.4,
    referenceLengthNm: 25_000_000n,
  });
  const halo = computeSplitPlaneHaloGhost(
    { a: { xNm: 10_000_000n, yNm: comp.yNm }, b: { xNm: comp.xNm, yNm: comp.yNm } },
    [splitGap],
  );
  const tether = computeDecouplingTetherGhost(capPad, { xNm: comp.xNm, yNm: comp.yNm });
  const alt = computeAltitudeCreepageGhost({
    workingVrms: 264,
    baseClearanceNm: 3_000_000n,
    pollutionDegree: 'Pd2',
    ctiGroup: 'IIIb',
    insulation: 'Reinforced',
    altitudeM,
    measuredClearanceNm: 4_000_000n,
    measuredDirectCreepageNm: 9_000_000n,
  });

  u1El.style.left = `${nmToPx(comp.xNm)}px`;
  u1El.style.top = `${nmToPx(comp.yNm)}px`;
  hudImp.textContent = imp.label;
  hudHalo.textContent = halo.label;
  hudHalo.dataset.severity = halo.severity;
  hudTether.textContent = tether.label;
  hudTether.dataset.severity = tether.severity;
  hudAlt.textContent = alt.label;
  hudAlt.dataset.severity = alt.severity;
  toastEl.textContent = lastError;

  window.__vdS602 = {
    u1XNm: comp.xNm.toString(),
    u1YNm: comp.yNm.toString(),
    j1XNm: j1.xNm.toString(),
    undoCount: undo.counts().undo,
    redoCount: undo.counts().redo,
    isDragging: dragCtrl.isDragging(),
    haloCrosses: halo.crossesGap,
    tetherSeverity: tether.severity,
    altitudeMultX100: alt.altitudeMultiplierX100,
    altitudeSeverity: alt.severity,
    lastError,
  };
}

let activeTarget = null;

function onDown(target, ev) {
  ev.preventDefault();
  lastError = '';
  const res = dragCtrl.pointerDown(target, Math.round(performance.now() * 1000));
  if (!res.ok) {
    lastError = res.errorCode;
    renderHud(u1);
    return;
  }
  activeTarget = target;
  lastDragStartPx = { x: ev.clientX, y: ev.clientY };
}

u1El.addEventListener('mousedown', (ev) => onDown(u1, ev));
j1El.addEventListener('mousedown', (ev) => onDown(j1, ev));

window.addEventListener('mousemove', (ev) => {
  if (!activeTarget || !lastDragStartPx || !dragCtrl.isDragging()) return;
  const dxNm = pxToNm(ev.clientX - lastDragStartPx.x);
  const dyNm = pxToNm(ev.clientY - lastDragStartPx.y);
  const mv = dragCtrl.pointerMove(dxNm, dyNm, Math.round(performance.now() * 1000));
  u1 = mv.current;
  renderHud(u1);
});

window.addEventListener('mouseup', () => {
  if (!activeTarget || !dragCtrl.isDragging()) return;
  const up = dragCtrl.pointerUp();
  if (up.committed) u1 = up.committed;
  activeTarget = null;
  lastDragStartPx = null;
  renderHud(u1);
});

window.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape' && dragCtrl.isDragging()) {
    u1 = dragCtrl.cancel();
    activeTarget = null;
    lastDragStartPx = null;
    renderHud(u1);
    return;
  }
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
    ev.preventDefault();
    const prev = undo.undo();
    if (prev) u1 = prev;
    renderHud(u1);
    return;
  }
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'y') {
    ev.preventDefault();
    const next = undo.redo();
    if (next) u1 = next;
    renderHud(u1);
  }
});

altInput.addEventListener('input', () => {
  altitudeM = Number(altInput.value);
  renderHud(u1);
});

document.getElementById('btn-qfn').addEventListener('click', () => {
  const qfn = generateQfnFootprintWizard({
    bodyWidthNm: 5_000_000n,
    bodyHeightNm: 5_000_000n,
    pitchNm: 500_000n,
    pinCount: 32,
    exposedPadWidthNm: 3_450_000n,
    exposedPadHeightNm: 3_450_000n,
    level: 'Nominal',
    stencilTargetCoveragePct: 60,
  });
  wizOut.textContent = `QFN32 cy=${Number(qfn.courtyardWidthNm)/1e6}x${Number(qfn.courtyardHeightNm)/1e6}mm | paste=${qfn.pasteCoveragePct.toFixed(1)}% (${qfn.pasteWindows.length} panes)`;
  window.__vdWiz = {
    cwNm: qfn.courtyardWidthNm.toString(),
    chNm: qfn.courtyardHeightNm.toString(),
    pastePct: qfn.pasteCoveragePct,
    panes: qfn.pasteWindows.length,
  };
});

document.getElementById('btn-lru').addEventListener('click', () => {
  lru.open('file:///f1.c', 'c', 'int a = 1;');
  lru.updateContent('file:///f1.c', 'int a = 2;'); // Dirty #1 MUST survive
  for (let i = 2; i <= 12; i += 1) {
    lru.open(`file:///f${i}.c`, 'c', `int v${i} = ${i};`);
  }
  lruOut.textContent = `LRU size=${lru.size()} | f1_alive=${lru.has('file:///f1.c')} | f2_alive=${lru.has('file:///f2.c')}`;
  window.__vdLru = {
    size: lru.size(),
    f1Alive: lru.has('file:///f1.c'),
    f2Alive: lru.has('file:///f2.c'),
    f12Alive: lru.has('file:///f12.c'),
  };
});

document.getElementById('btn-cm').addEventListener('click', () => {
  const cm = new ConstraintManager();
  cm.registerNetClass({
    netClass: 'DEFAULT',
    minWidthNm: 150_000n,
    maxWidthNm: 1_000_000n,
    minClearanceNm: 150_000n,
    maxLengthNm: 120_000_000n,
    maxVias: 4,
    maxSkewPs: 50,
    targetZ0Ohm: null,
    z0TolerancePct: 10,
    allowedLayers: null,
  });
  const nets = [];
  for (let i = 0; i < 5000; i += 1) {
    nets.push({
      netName: `N_${i}`,
      netClass: 'DEFAULT',
      widthNm: i === 50 || i === 51 ? 80_000n : 200_000n,
      clearanceNm: i === 75 ? 90_000n : 200_000n,
      lengthNm: 30_000_000n,
      viaCount: i === 99 ? 9 : 1,
      skewPs: 0.5,
      measuredZ0Ohm: null,
      layer: 'F.Cu',
    });
  }
  cm.evaluateAll(nets); // warmup
  const r = cm.evaluateAll(nets);
  cmOut.textContent = `CM 5k: ${r.elapsedMs.toFixed(2)} ms | violations=${r.violationCount}`;
  window.__vdCm = {
    evaluated: r.evaluatedCount,
    violations: r.violationCount,
    elapsedMs: r.elapsedMs,
    withinBudget: r.within16msBudget,
  };
});

renderHud(u1);
"""
    (web_root / "app.js").write_text(app_js, encoding="utf-8")

    html = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
<title>Vajra-Dhir S6.02 Editors &amp; HUD</title>
<style>
  body { margin: 0; font-family: system-ui, sans-serif; font-size: 13px; background: #0B0E14; color: #F1F5F9; }
  #hud { display: flex; gap: 10px; padding: 8px 12px; background: #131A26; border-bottom: 1px solid #334155; flex-wrap: wrap; }
  .pill { padding: 4px 8px; border-radius: 4px; border: 1px solid #334155; background: #0B0E14; }
  .pill[data-severity="fail"] { border-color: #D55E00; color: #FFB380; }
  .pill[data-severity="warn"] { border-color: #E69F00; color: #FDE68A; }
  .pill[data-severity="ok"] { border-color: #009E73; color: #A7F3D0; }
  #board { position: relative; width: 640px; height: 280px; margin: 12px; background: #0F172A; border: 1px solid #334155; user-select: none; }
  #split-line { position: absolute; left: 200px; top: 0; width: 2px; height: 280px; background: #D55E00; }
  .part { position: absolute; width: 42px; height: 28px; display: flex; align-items: center; justify-content: center; border-radius: 4px; cursor: grab; font-weight: 600; }
  #part-u1 { left: 100px; top: 100px; background: #0072B2; color: #F8FAFC; }
  #part-j1 { left: 20px; top: 20px; background: #CC79A7; color: #0B0E14; }
  #controls { display: flex; gap: 8px; padding: 8px 12px; align-items: center; flex-wrap: wrap; }
  button { background: #1E293B; color: #F1F5F9; border: 1px solid #475569; padding: 5px 10px; border-radius: 4px; cursor: pointer; }
  #toast { color: #FFB380; font-weight: 600; min-width: 140px; }
</style>
</head>
<body>
  <div id="hud">
    <span class="pill" id="hud-imp"></span>
    <span class="pill" id="hud-halo"></span>
    <span class="pill" id="hud-tether"></span>
    <span class="pill" id="hud-alt"></span>
  </div>
  <div id="board">
    <div id="split-line"></div>
    <div class="part" id="part-u1">U1</div>
    <div class="part" id="part-j1">J1*</div>
  </div>
  <div id="controls">
    <label>Altitude (m): <input id="alt-slider" type="range" min="0" max="6000" step="500" value="2000"></label>
    <button id="btn-qfn">Run QFN-32 Wizard</button>
    <button id="btn-lru">Run Monaco LRU-8</button>
    <button id="btn-cm">Run 5k Constraint Mgr</button>
    <span id="toast"></span>
  </div>
  <div style="padding: 4px 12px; display: flex; flex-direction: column; gap: 4px;">
    <div id="wiz-out"></div>
    <div id="lru-out"></div>
    <div id="cm-out"></div>
  </div>
  <script type="module" src="./app.js"></script>
</body>
</html>
"""
    (web_root / "index.html").write_text(html, encoding="utf-8")


def test_s602_hud_drag_undo_lock_wizard_lru_and_5k_constraints(tmp_path: pathlib.Path) -> None:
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
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")
                initial = page.evaluate("window.__vdS602")
                assert initial["u1XNm"] == "10000000"
                assert initial["haloCrosses"] is False
                assert initial["tetherSeverity"] == "ok"
                assert initial["altitudeMultX100"] == 100

                # 1. Real 50-step mouse drag crossing the split-plane line (x=200px) -> 1 undo entry!
                box = page.locator("#part-u1").bounding_box()
                assert box is not None
                sx = box["x"] + box["width"] / 2
                sy = box["y"] + box["height"] / 2
                page.mouse.move(sx, sy)
                page.mouse.down()
                for step in range(1, 51):
                    page.mouse.move(sx + step * 3, sy)
                page.mouse.up()

                after_drag = page.evaluate("window.__vdS602")
                assert after_drag["u1XNm"] == "25000000"
                assert after_drag["undoCount"] == 1
                assert after_drag["haloCrosses"] is True
                assert after_drag["tetherSeverity"] == "fail"

                # 2. Switch altitude slider to 5000 m -> exact 1.48x multiplier & fail severity!
                page.evaluate(
                    "const el = document.getElementById('alt-slider'); el.value = '5000'; el.dispatchEvent(new Event('input'));"
                )
                after_alt = page.evaluate("window.__vdS602")
                assert after_alt["altitudeMultX100"] == 148
                assert after_alt["altitudeSeverity"] == "fail"

                # Screenshot with HUD alerts active
                page.screenshot(path=str(OUT_SHOTS / "s602_hud_drag_alerts.png"))

                # 3. Single Ctrl+Z returns straight to exact pre-drag 10_000_000 nm; Ctrl+Y redoes; Ctrl+Z undoes
                page.keyboard.press("Control+z")
                after_undo = page.evaluate("window.__vdS602")
                assert after_undo["u1XNm"] == "10000000"
                assert after_undo["undoCount"] == 0
                assert after_undo["redoCount"] == 1
                assert after_undo["haloCrosses"] is False
                assert "Return plane continuous" in page.locator("#hud-halo").inner_text()
                page.keyboard.press("Control+y")
                after_redo = page.evaluate("window.__vdS602")
                assert after_redo["u1XNm"] == "25000000"
                assert after_redo["undoCount"] == 1
                assert after_redo["haloCrosses"] is True
                page.keyboard.press("Control+z")
                assert page.evaluate("window.__vdS602")["u1XNm"] == "10000000"

                # 4. Mid-drag Escape cancels cleanly with 0 undo entries added
                box2 = page.locator("#part-u1").bounding_box()
                assert box2 is not None
                sx2 = box2["x"] + box2["width"] / 2
                sy2 = box2["y"] + box2["height"] / 2
                page.mouse.move(sx2, sy2)
                page.mouse.down()
                page.mouse.move(sx2 + 90, sy2 + 20)
                page.keyboard.press("Escape")
                after_esc = page.evaluate("window.__vdS602")
                assert after_esc["u1XNm"] == "10000000"
                assert after_esc["undoCount"] == 0
                assert after_esc["isDragging"] is False

                # 5. Human-locked J1 rejects drag with KERNEL_LOCK_VIOLATION and 0 nm movement
                jbox = page.locator("#part-j1").bounding_box()
                assert jbox is not None
                jx = jbox["x"] + jbox["width"] / 2
                jy = jbox["y"] + jbox["height"] / 2
                page.mouse.move(jx, jy)
                page.mouse.down()
                page.mouse.move(jx + 120, jy + 60)
                page.mouse.up()
                after_lock = page.evaluate("window.__vdS602")
                assert after_lock["lastError"] == "KERNEL_LOCK_VIOLATION"
                assert after_lock["j1XNm"] == "2000000"
                assert after_lock["undoCount"] == 0

                # 6. QFN-32 IPC-7351/7525 Wizard (assert both JS state & rendered DOM text)
                page.click("#btn-qfn")
                wiz = page.evaluate("window.__vdWiz")
                assert wiz["cwNm"] == "5500000" and wiz["chNm"] == "5500000"
                assert 50.0 <= wiz["pastePct"] <= 65.0
                assert wiz["panes"] >= 4
                assert "cy=5.5x5.5mm" in page.locator("#wiz-out").inner_text()
                assert page.locator("#toast").inner_text() == "KERNEL_LOCK_VIOLATION"
                assert "1.48x @ 5000m" in page.locator("#hud-alt").inner_text()

                # 7. Offline Monaco LRU-8 (dirty f1 survives; clean f2 evicted)
                page.click("#btn-lru")
                lru = page.evaluate("window.__vdLru")
                assert lru == {"size": 8, "f1Alive": True, "f2Alive": False, "f12Alive": True}
                assert "f1_alive=true" in page.locator("#lru-out").inner_text()

                # 8. Live 5,000-net Constraint Manager inside real Chromium < 16 ms
                page.click("#btn-cm")
                cm = page.evaluate("window.__vdCm")
                assert cm["evaluated"] == 5000
                assert cm["violations"] == 4
                assert cm["withinBudget"] is True and cm["elapsedMs"] < 16.0, f"Chrome CM too slow: {cm}"
                assert "violations=4" in page.locator("#cm-out").inner_text()

                page.screenshot(path=str(OUT_SHOTS / "s602_all_panels_done.png"))
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

    assert console_errors == [], f"Console errors: {console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"
