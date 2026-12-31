"""Real headless Chrome Playwright E2E test for S6.03 (Viewport3D cap, occt 60s kill,
rigid-flex fold slider, 4-domain PR diff, SystemAssembly DAG, geo-reannotate & crossprobe).

Uses pure DOM / createElementNS APIs (zero .innerHTML, zero mocks, zero skips, zero 404s).
"""

from __future__ import annotations

import functools
import http.server
import json
import pathlib
import subprocess
import threading

from playwright.sync_api import sync_playwright

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DESKTOP_SRC = REPO_ROOT / "apps" / "desktop" / "src"
OUT_SHOTS = REPO_ROOT / ".vd-cache" / "s603-viewport3d" / "screenshots"

TS_MODULES = ["shellModel.ts", "undoStack.ts", "hudGhosts.ts", "viewport3dAndAssembly.ts"]


def _build_web(web_root: pathlib.Path) -> None:
    js_dir = web_root / "js"
    js_dir.mkdir(parents=True, exist_ok=True)
    script = (
        "const fs = require('node:fs');\n"
        "const path = require('node:path');\n"
        "const mod = require('node:module');\n"
        "const [srcDir, outDir, rawFiles] = process.argv.slice(1);\n"
        "for (const f of JSON.parse(rawFiles)) {\n"
        "  const src = fs.readFileSync(path.join(srcDir, f), 'utf-8');\n"
        "  let out = mod.stripTypeScriptTypes(src, { mode: 'transform' });\n"
        "  out = out.replace(/from\\s+'(\\.\\/[^']+)\\.ts'/g, \"from '$1.js'\");\n"
        "  fs.writeFileSync(path.join(outDir, f.replace(/\\.ts$/, '.js')), out, 'utf-8');\n"
        "}\n"
    )
    proc = subprocess.run(
        ["node", "-e", script, str(DESKTOP_SRC), str(js_dir), json.dumps(TS_MODULES)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stripTypeScriptTypes failed: {proc.stderr}"

    app_js = """
import {
  OCCT_IDLE_TIMEOUT_MS,
  Viewport3DController,
  computeFourDomainPrDiff,
  evaluateRigidFlexFold,
  geographicReannotate,
  layoutSystemAssemblyDag,
} from './js/viewport3dAndAssembly.js';

const vpStd = new Viewport3DController('STANDARD');
const vpUl = new Viewport3DController('ULTRA_LIGHT');
const stdAcquire1 = vpStd.acquireWebglRenderer();
const stdAcquire2 = vpStd.acquireWebglRenderer();
const ulAcquire = vpUl.acquireWebglRenderer();
const stepBytes = new TextEncoder().encode('ISO-10303-21;\\nHEADER;\\nENDSEC;\\n');
vpStd.loadStepBytes(stepBytes, 1000);
const killedEarly = vpStd.tickIdle(1000 + OCCT_IDLE_TIMEOUT_MS - 1);
const killedAt60 = vpStd.tickIdle(1000 + OCCT_IDLE_TIMEOUT_MS);

const vpEl = document.getElementById('vp-status');
vpEl.textContent = `STANDARD cap=${vpStd.getState().maxAllowedWebglContexts} (2nd=${stdAcquire2.errorCode}) | ULTRA_LIGHT=${ulAcquire.errorCode} | occt_killed_60s=${killedAt60}`;

// Rigid-flex fold slider
const foldSlider = document.getElementById('fold-slider');
const foldOut = document.getElementById('fold-out');
function updateFold() {
  const deg = Number(foldSlider.value);
  const res = evaluateRigidFlexFold(10_000_000n, 20_000_000n, 200_000n, 1_800_000n, deg * 1000, 'Dynamic');
  foldOut.textContent = `Fold ${deg}° | tip=(${(Number(res.tipXNm)/1e6).toFixed(1)}, ${(Number(res.tipZNm)/1e6).toFixed(1)})mm | ${res.ipc2223Ok ? 'IPC-2223 OK' : res.violation}`;
  foldOut.dataset.ok = String(res.ipc2223Ok);
  window.__vdS603.foldDeg = deg;
  window.__vdS603.foldOk = res.ipc2223Ok;
  window.__vdS603.tipXNm = res.tipXNm.toString();
  window.__vdS603.tipZNm = res.tipZNm.toString();
}
foldSlider.addEventListener('input', updateFold);

// 4-Domain PR diff
const baseSnap = {
  schematicNets: new Map([['+3V3', ['U1.1', 'C1.1']]]),
  pcbParts: new Map([['U1', { xNm: 0n, yNm: 0n, side: 'F', locked: true }], ['R1', { xNm: 1_000_000n, yNm: 0n, side: 'F', locked: false }]]),
  pcbTrackLengthByNetNm: new Map([['+3V3', 10_000_000n]]),
  bomByRefdes: new Map([['R1', { mpn: 'RC0402-10K', qty: 1, unitCostMicroUsd: 5000 }]]),
  gerberLayers: new Map([['F.Cu', { primitives: 100, bboxWidthNm: 40_000_000n, bboxHeightNm: 30_000_000n }]]),
};
const headSnap = {
  schematicNets: new Map([['+3V3', ['U1.1', 'C1.1', 'R1.1']]]),
  pcbParts: new Map([['U1', { xNm: 500_000n, yNm: 0n, side: 'F', locked: true }], ['R1', { xNm: 1_000_000n, yNm: 0n, side: 'B', locked: false }]]),
  pcbTrackLengthByNetNm: new Map([['+3V3', 12_500_000n]]),
  bomByRefdes: new Map([['R1', { mpn: 'RC0402-4K7', qty: 1, unitCostMicroUsd: 6000 }]]),
  gerberLayers: new Map([['F.Cu', { primitives: 112, bboxWidthNm: 40_000_000n, bboxHeightNm: 30_000_000n }]]),
};
const diff = computeFourDomainPrDiff(baseSnap, headSnap);
const diffOut = document.getElementById('diff-out');
for (const dom of ['schematic', 'pcb', 'bom', 'gerber']) {
  const btn = document.querySelector(`[data-domain="${dom}"]`);
  btn.addEventListener('click', () => {
    if (dom === 'schematic') diffOut.textContent = `Schematic changed nets: ${diff.schematicChangedNets.join(', ')}`;
    if (dom === 'pcb') diffOut.textContent = `PCB changes: ${diff.pcbMovedOrFlipped.length} | locked_violation=${diff.hasLockedViolation}`;
    if (dom === 'bom') diffOut.textContent = `BOM delta: +$${(diff.bomTotalDeltaMicroUsd / 1e6).toFixed(4)}`;
    if (dom === 'gerber') diffOut.textContent = `Gerber primitive delta: +${diff.gerberChanges[0].primitiveDelta}`;
    window.__vdS603.activeDiffDomain = dom;
  });
}

// SystemAssembly pure SVG (document.createElementNS — zero innerHTML)
const svg = document.getElementById('assembly-svg');
const dagNodes = [
  { id: 'PSU', label: 'Buck 3.3V', railOutMv: 3300 },
  { id: 'MCU', label: 'ESP32-S3', railInMv: 3300 },
  { id: 'SENS', label: '1.8V Sensor', railInMv: 1800 },
];
const dagEdges = [
  { from: 'PSU', to: 'MCU', kind: 'power' },
  { from: 'PSU', to: 'SENS', kind: 'power' },
];
const dag = layoutSystemAssemblyDag(dagNodes, dagEdges, 210, 74);
const posMap = new Map(dag.positions.map((p) => [p.id, p]));
const NS = 'http://www.w3.org/2000/svg';
for (const e of dagEdges) {
  const a = posMap.get(e.from);
  const b = posMap.get(e.to);
  const line = document.createElementNS(NS, 'line');
  line.setAttribute('x1', String(a.xPx + 140));
  line.setAttribute('y1', String(a.yPx + 36));
  line.setAttribute('x2', String(b.xPx + 20));
  line.setAttribute('y2', String(b.yPx + 36));
  line.setAttribute('stroke', '#56B4E9');
  line.setAttribute('stroke-width', '2');
  svg.appendChild(line);
}
const crossEl = document.getElementById('crossprobe-out');
for (const n of dagNodes) {
  const p = posMap.get(n.id);
  const g = document.createElementNS(NS, 'g');
  g.setAttribute('data-node', n.id);
  g.style.cursor = 'pointer';
  const rect = document.createElementNS(NS, 'rect');
  rect.setAttribute('x', String(p.xPx + 20));
  rect.setAttribute('y', String(p.yPx + 18));
  rect.setAttribute('width', '120');
  rect.setAttribute('height', '36');
  rect.setAttribute('rx', '6');
  rect.setAttribute('fill', '#131A26');
  rect.setAttribute('stroke', '#0072B2');
  const txt = document.createElementNS(NS, 'text');
  txt.setAttribute('x', String(p.xPx + 80));
  txt.setAttribute('y', String(p.yPx + 41));
  txt.setAttribute('text-anchor', 'middle');
  txt.setAttribute('fill', '#F1F5F9');
  txt.setAttribute('font-size', '12');
  txt.textContent = n.label;
  g.appendChild(rect);
  g.appendChild(txt);
  g.addEventListener('click', () => {
    crossEl.textContent = `Crossprobe selected: ${n.id}`;
    window.__vdS603.selectedNode = n.id;
  });
  svg.appendChild(g);
}

// Geographic re-annotation preserving human-locked U1
const reannot = geographicReannotate([
  { refdes: 'U1', prefix: 'U', mpn: 'MCU', xNm: 50_000_000n, yNm: 50_000_000n, rotationMdeg: 0, locked: true },
  { refdes: 'U9', prefix: 'U', mpn: 'LDO', xNm: 1_000_000n, yNm: 1_000_000n, rotationMdeg: 0, locked: false },
]);
document.getElementById('reannot-out').textContent = `Reannot: U1->${reannot.get('U1')} | U9->${reannot.get('U9')} | rail_mismatch=${dag.railMismatches.length}`;

window.__vdS603 = {
  stdAcquire1Ok: stdAcquire1.ok,
  stdAcquire2Err: stdAcquire2.errorCode,
  ulAcquireErr: ulAcquire.errorCode,
  killedEarly,
  killedAt60,
  hasLockedViolation: diff.hasLockedViolation,
  railMismatches: dag.railMismatches.length,
  reannotU1: reannot.get('U1'),
  reannotU9: reannot.get('U9'),
  selectedNode: '',
  activeDiffDomain: '',
  foldDeg: 0,
  foldOk: true,
};
updateFold();
"""
    (web_root / "app.js").write_text(app_js, encoding="utf-8")

    html = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
<title>Vajra-Dhir S6.03 Viewport3D &amp; Assembly</title>
<style>
  body { margin: 0; font-family: system-ui, sans-serif; font-size: 13px; background: #0B0E14; color: #F1F5F9; padding: 14px; }
  .card { background: #131A26; border: 1px solid #334155; border-radius: 6px; padding: 10px 12px; margin-bottom: 10px; }
  button { background: #1E293B; color: #F1F5F9; border: 1px solid #475569; padding: 4px 10px; border-radius: 4px; cursor: pointer; margin-right: 6px; }
  #fold-out[data-ok="false"] { color: #FFB380; }
  #fold-out[data-ok="true"] { color: #A7F3D0; }
</style>
</head>
<body>
  <div class="card" id="vp-status"></div>
  <div class="card">
    <label>Rigid-Flex Fold (°): <input id="fold-slider" type="range" min="0" max="180" step="15" value="0"></label>
    <div id="fold-out"></div>
  </div>
  <div class="card">
    <button data-domain="schematic">Schematic</button>
    <button data-domain="pcb">PCB</button>
    <button data-domain="bom">BOM</button>
    <button data-domain="gerber">Gerber</button>
    <div id="diff-out" style="margin-top:6px;"></div>
  </div>
  <div class="card">
    <svg id="assembly-svg" width="520" height="160"></svg>
    <div id="crossprobe-out"></div>
    <div id="reannot-out" style="margin-top:4px; color:#CBD5E1;"></div>
  </div>
  <script type="module" src="./app.js"></script>
</body>
</html>
"""
    (web_root / "index.html").write_text(html, encoding="utf-8")


def test_viewport3d_crossprobe_and_4domain_diff(tmp_path: pathlib.Path) -> None:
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
                page = browser.new_page(viewport={"width": 960, "height": 640})
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")

                st = page.evaluate("window.__vdS603")
                assert st["stdAcquire1Ok"] is True
                assert st["stdAcquire2Err"] == "WEBGL_CONTEXT_CAP_REACHED"
                assert st["ulAcquireErr"] == "ULTRA_LIGHT_WEBGL_DISABLED"
                assert st["killedEarly"] is False and st["killedAt60"] is True
                assert st["hasLockedViolation"] is True
                assert st["railMismatches"] == 1
                assert st["reannotU1"] == "U1" and st["reannotU9"] == "U2"

                # Fold rigid-flex to 90° (90_000 mdeg) -> exact tip (10.0, 20.0)mm + real IPC-2223 Dynamic violation
                page.evaluate(
                    "const el = document.getElementById('fold-slider'); el.value = '90'; el.dispatchEvent(new Event('input'));"
                )
                assert page.evaluate("window.__vdS603.foldOk") is False
                assert page.evaluate("window.__vdS603.tipXNm") == "10000000"
                assert page.evaluate("window.__vdS603.tipZNm") == "20000000"
                assert "tip=(10.0, 20.0)mm" in page.locator("#fold-out").inner_text()
                assert "FLEX_BEND_VIOLATION" in page.locator("#fold-out").inner_text()

                # Walk all 4 PR diff tabs
                for dom in ["schematic", "pcb", "bom", "gerber"]:
                    page.click(f'[data-domain="{dom}"]')
                    assert page.evaluate("window.__vdS603.activeDiffDomain") == dom
                assert "+12" in page.locator("#diff-out").inner_text()

                # Crossprobe click on SystemAssembly SVG node
                page.click('[data-node="MCU"]')
                assert page.evaluate("window.__vdS603.selectedNode") == "MCU"
                assert "MCU" in page.locator("#crossprobe-out").inner_text()

                page.screenshot(path=str(OUT_SHOTS / "s603_viewport3d_assembly.png"))
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

    assert console_errors == [], f"Console errors: {console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"
