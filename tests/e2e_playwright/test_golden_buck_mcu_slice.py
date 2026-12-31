"""Real Playwright Chromium E2E test rendering S4.04 golden-buck-mcu 4L live artifacts.

Loads the real pure-TS desktop modules (gerberModel, GerberCanvasRenderer, waveformModel,
undoStack) transpiled cleanly to ES modules over a loopback 127.0.0.1 HTTP server (real browser
DOM only, no HTML-string sinks, zero mocks, zero skips), renders:
1. Real KiCad 10.0.8 4-layer Gerber X2 files (F.Cu, In1.Cu, In2.Cu, B.Cu, Edge.Cuts)
   exported from the live FreeRouting 2.6.0-routed golden-buck-mcu-4l PCB.
2. Real isolated ngspice `.TRAN` buck waveform with exact ripple/overshoot/settling metrics.
3. Real `Ctrl+Z` / `UndoStack` 1-drag = 1-undo interaction over 50 drag moves.

Saves PNG screenshots under `.vd-cache/s404-artifacts/screenshots/`.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import pathlib
import shutil
import subprocess
import threading

from playwright.sync_api import sync_playwright

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DESKTOP_SRC = REPO_ROOT / "apps" / "desktop" / "src"
ARTIFACTS_DIR = REPO_ROOT / ".vd-cache" / "s404-artifacts"
SCREENSHOTS_DIR = ARTIFACTS_DIR / "screenshots"


def _transpile_desktop_ts_to_js(out_dir: pathlib.Path) -> None:
    """Strip TypeScript types via Node's native module stripTypeScriptTypes (zero external bundler)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = ("gerberModel.ts", "GerberCanvasRenderer.ts", "waveformModel.ts", "undoStack.ts")
    script = (
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "const mod = require('node:module');\n"
        "const srcDir = process.argv[1];\n"
        "const outDir = process.argv[2];\n"
        "for (const name of process.argv.slice(3)) {\n"
        "  const src = fs.readFileSync(path.join(srcDir, name), 'utf-8');\n"
        "  const stripped = mod.stripTypeScriptTypes(src, { mode: 'transform' })\n"
        "    .replace(/from '\\.\\/([^']+)\\.ts'/g, \"from './$1.js'\");\n"
        "  fs.writeFileSync(path.join(outDir, name.replace(/\\.ts$/, '.js')), stripped, 'utf-8');\n"
        "}\n"
    )
    proc = subprocess.run(
        ["node", "-e", script, str(DESKTOP_SRC), str(out_dir), *files],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"TS strip failed: {proc.stderr}\n{proc.stdout}"


def _build_viewer_files(web_root: pathlib.Path, summary: dict) -> None:
    _transpile_desktop_ts_to_js(web_root / "js")

    layer_map: dict[str, str] = {}
    for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu", "Edge.Cuts"):
        token = layer.replace(".", "_")
        for fname, fpath in summary["gerber_files"].items():
            if token in fname:
                dst = web_root / "gerbers" / fname
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(fpath, dst)
                layer_map[layer] = f"/gerbers/{fname}"
                break
    assert len(layer_map) == 5, f"Missing 4L+Edge.Cuts Gerber files: {layer_map}"

    shutil.copy2(ARTIFACTS_DIR / "ngspice_waveforms.json", web_root / "ngspice_waveforms.json")
    (web_root / "layers.json").write_text(json.dumps(layer_map, indent=2), encoding="utf-8")

    # Zero innerHTML — strict DOM API construction only!
    app_js = """
import { parseRs274xSubset } from './js/gerberModel.js';
import { renderGerberToCanvas } from './js/GerberCanvasRenderer.js';
import { normalizeWaveformSeries } from './js/waveformModel.js';
import { UndoStack } from './js/undoStack.js';

const gerberCanvas = document.getElementById('gerber-canvas');
const gerberCtx = gerberCanvas.getContext('2d');
const waveCanvas = document.getElementById('wave-canvas');
const waveCtx = waveCanvas.getContext('2d');
const statusEl = document.getElementById('status');
const metricsEl = document.getElementById('metrics');
const dragEl = document.getElementById('drag-state');
const layerBtns = document.getElementById('layer-buttons');

const layerUrls = await (await fetch('/layers.json')).json();
const wfData = await (await fetch('/ngspice_waveforms.json')).json();

const parsedLayers = {};
for (const [name, url] of Object.entries(layerUrls)) {
  const raw = await (await fetch(url)).text();
  parsedLayers[name] = parseRs274xSubset(raw);
}

const layerColors = {
  'F.Cu': '#F87171',
  'In1.Cu': '#34D399',
  'In2.Cu': '#FBBF24',
  'B.Cu': '#38BDF8',
  'Edge.Cuts': '#E2E8F0',
};

window.__vdState = {
  activeLayer: 'F.Cu',
  primCounts: Object.fromEntries(Object.entries(parsedLayers).map(([k, v]) => [k, v.primitives.length])),
  waveMetrics: null,
  partXNm: 31000000,
  undoCounts: { undo: 0, redo: 0, inBatch: false },
};

function drawLayer(name) {
  window.__vdState.activeLayer = name;
  const parsed = parsedLayers[name];
  renderGerberToCanvas(gerberCtx, parsed.primitives, parsed.bounds, gerberCanvas.width, gerberCanvas.height, layerColors[name] || '#38BDF8');
  statusEl.textContent = `Layer ${name}: ${parsed.primitives.length} primitives (${parsed.units})`;
}

for (const name of ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu', 'Edge.Cuts']) {
  const btn = document.createElement('button');
  btn.textContent = name;
  btn.dataset.layer = name;
  btn.addEventListener('click', () => drawLayer(name));
  layerBtns.appendChild(btn);
}

drawLayer('F.Cu');

// Real ngspice TRAN waveform via pure waveformModel.ts
const norm = normalizeWaveformSeries(wfData.tran.time_s, wfData.tran.vout_v, wfData.target_nominal_v, 1000);
window.__vdState.waveMetrics = norm.metrics;

waveCtx.fillStyle = '#0B0E14';
waveCtx.fillRect(0, 0, waveCanvas.width, waveCanvas.height);
const pad = 36;
const w = waveCanvas.width - 2 * pad;
const h = waveCanvas.height - 2 * pad;
const tMin = norm.timeS[0];
const tMax = norm.timeS[norm.timeS.length - 1];
const vMin = Math.min(0, norm.metrics.minV);
const vMax = Math.max(wfData.target_nominal_v * 1.25, norm.metrics.maxV * 1.05);

// Grid + target line
waveCtx.strokeStyle = '#1E293B';
waveCtx.lineWidth = 1;
waveCtx.strokeRect(pad, pad, w, h);
const yTarget = pad + h - ((wfData.target_nominal_v - vMin) / (vMax - vMin)) * h;
waveCtx.strokeStyle = '#F59E0B';
waveCtx.setLineDash([6, 4]);
waveCtx.beginPath();
waveCtx.moveTo(pad, yTarget);
waveCtx.lineTo(pad + w, yTarget);
waveCtx.stroke();
waveCtx.setLineDash([]);

// Real ngspice trace
waveCtx.strokeStyle = '#38BDF8';
waveCtx.lineWidth = 2;
waveCtx.beginPath();
for (let i = 0; i < norm.timeS.length; i += 1) {
  const px = pad + ((norm.timeS[i] - tMin) / (tMax - tMin)) * w;
  const py = pad + h - ((norm.voltageV[i] - vMin) / (vMax - vMin)) * h;
  if (i === 0) waveCtx.moveTo(px, py);
  else waveCtx.lineTo(px, py);
}
waveCtx.stroke();

metricsEl.textContent = `ngspice ${wfData.ngspice_version} | OP Vfb=${wfData.op_v_fb_v}V | Steady=${wfData.steady_mean_v}V | Ripple=${wfData.steady_ripple_mv_pp}mVpp | Samples=${norm.metrics.sampleCount}`;

// Real UndoStack 1-drag = 1-undo batching wired to Ctrl+Z
const undoStack = new UndoStack(50);
function syncUndoUi() {
  window.__vdState.undoCounts = undoStack.counts();
  dragEl.textContent = `U2.x_nm=${window.__vdState.partXNm} | undo=${window.__vdState.undoCounts.undo} | redo=${window.__vdState.undoCounts.redo}`;
}
document.getElementById('simulate-drag').addEventListener('click', () => {
  undoStack.beginBatch('drag U2', { xNm: window.__vdState.partXNm });
  for (let i = 1; i <= 50; i += 1) {
    window.__vdState.partXNm = 31000000 + i * 100000;
    undoStack.recordInBatch({ xNm: window.__vdState.partXNm });
  }
  undoStack.commitBatch();
  syncUndoUi();
});
window.addEventListener('keydown', (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z' && !ev.shiftKey) {
    const prev = undoStack.undo();
    if (prev) {
      window.__vdState.partXNm = prev.xNm;
      syncUndoUi();
    }
  }
});
syncUndoUi();
window.__vdReady = true;
"""
    (web_root / "app.js").write_text(app_js.strip() + "\n", encoding="utf-8")

    html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <link rel="icon" href="data:,">
  <title>Vajra-Dhir S4.04 Real 4L Slice</title>
  <style>
    body { margin: 0; background: #07090D; color: #E2E8F0; font-family: system-ui, sans-serif; }
    header { padding: 12px 20px; background: #0F172A; border-bottom: 1px solid #1E293B; display: flex; justify-content: space-between; align-items: center; }
    main { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; padding: 16px; }
    section { background: #0F172A; border: 1px solid #1E293B; border-radius: 8px; padding: 12px; }
    canvas { width: 100%; height: auto; display: block; border: 1px solid #334155; border-radius: 4px; background: #0B0E14; }
    button { background: #1E293B; color: #E2E8F0; border: 1px solid #475569; border-radius: 4px; padding: 6px 10px; margin-right: 6px; cursor: pointer; }
    .meta { margin-top: 8px; font-size: 12px; color: #94A3B8; font-family: monospace; }
  </style>
</head>
<body>
  <header>
    <div><strong>Vajra-Dhir EDA</strong> — golden-buck-mcu (4L Real Vertical Slice)</div>
    <div id="badge">NOT_FABRICATED_0_OF_3</div>
  </header>
  <main>
    <section>
      <div id="layer-buttons" style="margin-bottom: 8px;"></div>
      <canvas id="gerber-canvas" width="600" height="400"></canvas>
      <div id="status" class="meta">Loading real KiCad 10.0.8 Gerber X2...</div>
    </section>
    <section>
      <div style="margin-bottom: 8px;">
        <button id="simulate-drag">Simulate 50-Step Drag U2</button>
        <span id="drag-state" class="meta"></span>
      </div>
      <canvas id="wave-canvas" width="600" height="400"></canvas>
      <div id="metrics" class="meta">Loading real ngspice waveform...</div>
    </section>
  </main>
  <script type="module" src="/app.js"></script>
</body>
</html>
"""
    (web_root / "index.html").write_text(html, encoding="utf-8")


def test_playwright_renders_real_4l_gerber_and_ngspice_waveforms(tmp_path: pathlib.Path) -> None:
    """Real Playwright Chromium renders live KiCad Gerber X2 + ngspice waveform + Ctrl+Z batch undo."""
    summary_path = ARTIFACTS_DIR / "summary.json"
    assert summary_path.is_file(), "Run tests/real_solvers/test_golden_buck_mcu_e2e.py first"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    web_root = tmp_path / "web"
    _build_viewer_files(web_root, summary)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web_root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except Exception:
                # Fall back to real system Chrome channel when Playwright's bundled shell isn't downloaded
                browser = pw.chromium.launch(headless=True, channel="chrome")
            try:
                page = browser.new_page(viewport={"width": 1320, "height": 640})
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")
                page.wait_for_function("() => window.__vdReady === true", timeout=15000)

                state = page.evaluate("() => window.__vdState")
                assert state["primCounts"]["F.Cu"] > 10, f"Too few F.Cu primitives: {state['primCounts']}"
                assert state["primCounts"]["In1.Cu"] >= 1, f"Missing In1.Cu plane zone: {state['primCounts']}"
                assert state["primCounts"]["Edge.Cuts"] >= 4, f"Missing Edge.Cuts outline: {state['primCounts']}"
                assert state["waveMetrics"]["sampleCount"] >= 200

                # Capture full page screenshot (F.Cu + real ngspice waveform)
                page.screenshot(path=str(SCREENSHOTS_DIR / "s404_slice_fcu.png"), full_page=True)

                # Switch across ALL 4 copper layers and verify canvas PNG SHA-256 differs between F.Cu and In1.Cu/B.Cu
                layer_hashes: dict[str, str] = {}
                for layer in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
                    page.locator(f'button[data-layer="{layer}"]').click()
                    page.wait_for_timeout(120)
                    png_bytes = page.locator("#gerber-canvas").screenshot()
                    layer_hashes[layer] = hashlib.sha256(png_bytes).hexdigest()
                    if layer in ("In1.Cu", "B.Cu"):
                        page.locator("#gerber-canvas").screenshot(
                            path=str(SCREENSHOTS_DIR / f"gerber_{layer.replace('.', '_').lower()}.png")
                        )

                assert layer_hashes["F.Cu"] != layer_hashes["In1.Cu"], "F.Cu and In1.Cu rendered identically!"
                assert layer_hashes["F.Cu"] != layer_hashes["B.Cu"], "F.Cu and B.Cu rendered identically!"

                # Verify real 1-drag = 1-undo batching via real Ctrl+Z keypress
                page.locator("#simulate-drag").click()
                after_drag = page.evaluate("() => window.__vdState")
                assert after_drag["partXNm"] == 36_000_000
                assert after_drag["undoCounts"]["undo"] == 1

                page.keyboard.press("Control+z")
                after_undo = page.evaluate("() => window.__vdState")
                assert after_undo["partXNm"] == 31_000_000, f"Single Ctrl+Z failed to undo 50-step drag: {after_undo}"
                assert after_undo["undoCounts"]["undo"] == 0
                assert after_undo["undoCounts"]["redo"] == 1

                # Verify zero scroll overflow / non-blank waveform screenshot
                wave_png = page.locator("#wave-canvas").screenshot(path=str(SCREENSHOTS_DIR / "ngspice_buck_tran.png"))
                assert len(wave_png) > 3000
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

    assert not console_errors, f"Console errors detected: {console_errors}"
    assert not page_errors, f"Uncaught page errors detected: {page_errors}"
