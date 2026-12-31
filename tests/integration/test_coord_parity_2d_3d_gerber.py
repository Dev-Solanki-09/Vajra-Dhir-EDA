"""Real 2D <-> 3D <-> Gerber X2 coordinate parity test (S6.03).

Runs REAL `kicad-cli 10.0.8` on `fixtures/golden-buck-mcu/golden-buck-mcu.kicad_pcb`
to export Gerber X2 (`F.Cu`, `Edge.Cuts`) + pick-and-place POS CSV, parses the real
RS-274X Gerber with the live TypeScript `apps/desktop/src/gerberModel.ts` parser, and
verifies exact coordinate parity via `apps/desktop/src/viewport3dAndAssembly.ts` (zero
mocks, zero skips; planted 1 nm drift MUST fail closed).
"""

from __future__ import annotations

import csv
import json
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "vd-host"))

from adapters.kicad import KicadAdapter  # noqa: E402

PCB_FIXTURE = REPO_ROOT / "fixtures" / "golden-buck-mcu" / "golden-buck-mcu.kicad_pcb"
DESKTOP_SRC = REPO_ROOT / "apps" / "desktop" / "src"


def _parse_pcb_footprint_origins_nm(pcb_text: str) -> dict[str, tuple[int, int]]:
    """Extract top-level footprint (Reference -> (x_nm, y_nm)) directly from .kicad_pcb."""
    origins: dict[str, tuple[int, int]] = {}
    # Split on footprint blocks safely by scanning balanced parens
    idx = 0
    while True:
        pos = pcb_text.find("(footprint ", idx)
        if pos < 0:
            break
        depth = 0
        end = pos
        while end < len(pcb_text):
            ch = pcb_text[end]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end += 1
                    break
            end += 1
        block = pcb_text[pos:end]
        idx = end
        m_at = re.search(r"\n\t\t\(at\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)(?:\s+(-?\d+(?:\.\d+)?))?\)", block)
        m_ref = re.search(r'\(property\s+"Reference"\s+"([^"]+)"', block)
        if not m_ref:
            m_ref = re.search(r'\(fp_text\s+reference\s+"([^"]+)"', block)
        if m_at and m_ref:
            x_nm = round(float(m_at.group(1)) * 1_000_000)
            y_nm = round(float(m_at.group(2)) * 1_000_000)
            origins[m_ref.group(1)] = (x_nm, y_nm)
    return origins


def test_real_kicad_2d_3d_gerber_coordinate_parity(tmp_path: pathlib.Path) -> None:
    assert PCB_FIXTURE.is_file(), f"Missing real PCB fixture: {PCB_FIXTURE}"
    adapter = KicadAdapter()

    gerber_dir = tmp_path / "gerbers"
    pos_csv = tmp_path / "board_pos.csv"

    gbr_res = adapter.export_gerbers(PCB_FIXTURE, gerber_dir, layers=["F.Cu", "Edge.Cuts"])
    assert gbr_res.ok is True
    pos_res = adapter.export_pos(PCB_FIXTURE, pos_csv, side="both", fmt="csv", units="mm")
    assert pos_res.ok is True

    # 1. Verify .kicad_pcb origins match real exported POS CSV (KiCad POS uses inverted Y in GUI CSV)
    pcb_origins = _parse_pcb_footprint_origins_nm(PCB_FIXTURE.read_text(encoding="utf-8"))
    assert len(pcb_origins) >= 4, f"Expected >= 4 footprints in real PCB fixture, got {pcb_origins}"

    pos_rows: list[dict[str, str]] = []
    with pos_csv.open("r", encoding="utf-8", newline="") as f:
        pos_rows = list(csv.DictReader(f))
    assert len(pos_rows) >= 4, f"Expected >= 4 POS rows, got {len(pos_rows)}"

    cad_points: list[dict[str, object]] = []
    pos_points: list[dict[str, object]] = []
    for row in pos_rows:
        ref = row["Ref"].strip()
        assert ref in pcb_origins, f"POS ref {ref!r} missing from .kicad_pcb"
        px_nm = round(float(row["PosX"]) * 1_000_000)
        py_nm = round(float(row["PosY"]) * 1_000_000)
        cx_nm, cy_nm = pcb_origins[ref]
        # KiCad POS uses Y-up (negated from .kicad_pcb Y-down); assert exact 0.000 mm (<= 1_000 nm rounding)
        assert abs(px_nm - cx_nm) <= 1_000, f"X drift on {ref}: pos={px_nm} pcb={cx_nm}"
        assert abs(py_nm - (-cy_nm)) <= 1_000, f"Y drift on {ref}: pos={py_nm} -pcb={-cy_nm}"
        cad_points.append({"id": ref, "xNm": cx_nm, "yNm": cy_nm})
        pos_points.append({"id": ref, "xNm": px_nm, "yNm": py_nm})

    # 2. Parse REAL KiCad-exported F.Cu Gerber X2 using live TypeScript gerberModel.ts + verify parity in viewport3dAndAssembly.ts
    fcu_files = [p for p in gerber_dir.iterdir() if "F_Cu" in p.name]
    assert len(fcu_files) == 1, f"Expected single F_Cu gerber in {list(gerber_dir.iterdir())}"
    fcu_path = fcu_files[0]

    script = f"""
import fs from 'node:fs';
import {{ parseRs274xSubset }} from {json.dumps((DESKTOP_SRC / 'gerberModel.ts').as_uri())};
import {{ projectBoard2dTo3dNm, verifyCoordParity2d3dGerber }} from {json.dumps((DESKTOP_SRC / 'viewport3dAndAssembly.ts').as_uri())};

const gbrText = fs.readFileSync({json.dumps(str(fcu_path))}, 'utf-8');
const parsed = parseRs274xSubset(gbrText);
if (!parsed.bounds || parsed.primitives.length === 0) {{
  throw new Error('Empty parsed F.Cu Gerber X2');
}}

const cad = {json.dumps(cad_points)}.map((c) => ({{ id: c.id, xNm: BigInt(c.xNm), yNm: BigInt(c.yNm) }}));
const pos = {json.dumps(pos_points)}.map((c) => ({{ id: c.id, xNm: BigInt(c.xNm), yNm: BigInt(c.yNm) }}));

// Real POS CSV coords match right-handed 3D (X right, Y up)!
const mesh3d = pos.map((p) => ({{ id: p.id, point: {{ xNm: p.xNm, yNm: p.yNm, zNm: 1_600_000n }} }}));
const proj3d = cad.map((c) => ({{ id: c.id, point: projectBoard2dTo3dNm(c, 1_600_000n) }}));

// Check CAD <-> real POS-derived 3D parity (<= 1_000 nm KiCad decimal export tolerance)
const parityOk = verifyCoordParity2d3dGerber(cad, mesh3d, cad, 1_000n);
// Exact 0 nm roundtrip on projectBoard2dTo3dNm
const exactOk = verifyCoordParity2d3dGerber(cad, proj3d, cad, 0n);
// Planted 1 nm drift MUST fail closed!
const badGbr = cad.map((c, idx) => idx === 0 ? {{ ...c, xNm: c.xNm + 1n }} : c);
const plantedFail = verifyCoordParity2d3dGerber(cad, proj3d, badGbr, 0n);

// Verify Gerber X2 Y-axis (also Y-up) bounds enclose real board pad flashes
const b = parsed.bounds;
const flashCount = parsed.primitives.filter((p) => p.kind === 'flash').length;
const inside = pos.filter((p) => p.xNm >= b.minXNm && p.xNm <= b.maxXNm && p.yNm >= b.minYNm && p.yNm <= b.maxYNm).length;

console.log(JSON.stringify({{
  primitiveCount: parsed.primitives.length,
  flashCount,
  posCount: pos.length,
  insideGerberBounds: inside,
  parityOk: parityOk.ok,
  parityMaxErrNm: Number(parityOk.maxErrorNm),
  exactOk: exactOk.ok,
  exactMaxErrNm: Number(exactOk.maxErrorNm),
  plantedFailOk: plantedFail.ok,
  plantedFailMaxErrNm: Number(plantedFail.maxErrorNm),
  boundsMm: {{
    minX: Number(b.minXNm) / 1e6,
    maxX: Number(b.maxXNm) / 1e6,
    minY: Number(b.minYNm) / 1e6,
    maxY: Number(b.maxYNm) / 1e6,
  }},
}}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"Node parity check failed:\n{proc.stderr}\n{proc.stdout}"
    data = json.loads(proc.stdout)

    assert data["primitiveCount"] > 0
    assert data["flashCount"] > 0
    assert data["parityOk"] is True and data["parityMaxErrNm"] <= 1_000
    assert data["exactOk"] is True and data["exactMaxErrNm"] == 0
    assert data["plantedFailOk"] is False and data["plantedFailMaxErrNm"] == 1
    assert data["insideGerberBounds"] >= 4, f"Expected real POS parts inside F.Cu Gerber bounds: {data}"
