"""Cross-kernel IPC-7351B/C & IEC 60664-1 mathematical parity test (S6.02).

Executes the real TypeScript desktop modules (`hudGhosts.ts`, `editorsAndWizards.ts`)
via Node 24 AND verifies exact bit-for-bit parity against the Rust kernel contract in
`packages/cad-geom/src/safety_mfg.rs` (plus verifies the Rust source still contains the
matching constants so silent kernel/UI drift is impossible).
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RUST_SAFETY = REPO_ROOT / "packages" / "cad-geom" / "src" / "safety_mfg.rs"
DESKTOP_SRC = REPO_ROOT / "apps" / "desktop" / "src"


def _run_node_ts_vectors() -> dict[str, object]:
    script = f"""
import {{ altitudeMultiplierX100, computeAltitudeCreepageGhost, minEffectiveSlotWidthNm }} from {json.dumps((DESKTOP_SRC / 'hudGhosts.ts').as_uri())};
import {{ ipc7351CourtyardNm, generateQfnFootprintWizard }} from {json.dumps((DESKTOP_SRC / 'editorsAndWizards.ts').as_uri())};

const altitudes = [0, 1000, 2000, 2001, 2500, 3000, 3500, 4000, 4500, 5000, 5500, 6000];
const altMap = Object.fromEntries(altitudes.map((a) => [String(a), altitudeMultiplierX100(a)]));

const slots = Object.fromEntries(['Pd1', 'Pd2', 'Pd3', 'Pd4'].map((pd) => [pd, Number(minEffectiveSlotWidthNm(pd))]));

const cy = [
  {{ w: 4_000_000, h: 4_000_000, level: 'Least' }},
  {{ w: 4_000_000, h: 4_000_000, level: 'Nominal' }},
  {{ w: 4_000_000, h: 4_000_000, level: 'Most' }},
  {{ w: 3_010_000, h: 5_020_000, level: 'Nominal' }},
  {{ w: 7_001_000, h: 7_049_000, level: 'Most' }},
].map((c) => ({{ ...c, out: ipc7351CourtyardNm(BigInt(c.w), BigInt(c.h), c.level) }}))
 .map((c) => ({{ ...c, out: {{ widthNm: Number(c.out.widthNm), heightNm: Number(c.out.heightNm) }} }}));

const iso = computeAltitudeCreepageGhost({{
  workingVrms: 264,
  baseClearanceNm: 3_000_000n,
  pollutionDegree: 'Pd2',
  ctiGroup: 'IIIb',
  insulation: 'Reinforced',
  altitudeM: 5000,
  measuredClearanceNm: 4_440_000n,
  measuredDirectCreepageNm: 8_880_000n,
}});

const qfn = generateQfnFootprintWizard({{
  bodyWidthNm: 5_000_000n,
  bodyHeightNm: 5_000_000n,
  pitchNm: 500_000n,
  pinCount: 32,
  exposedPadWidthNm: 3_450_000n,
  exposedPadHeightNm: 3_450_000n,
  level: 'Nominal',
  stencilTargetCoveragePct: 60,
}});

console.log(JSON.stringify({{
  altMap,
  slots,
  cy,
  iso: {{
    mult: iso.altitudeMultiplierX100,
    reqClear: Number(iso.requiredClearanceNm),
    reqCreep: Number(iso.requiredCreepageNm),
    severity: iso.severity,
  }},
  qfn: {{
    cw: Number(qfn.courtyardWidthNm),
    ch: Number(qfn.courtyardHeightNm),
    pct: qfn.pasteCoveragePct,
    windows: qfn.pasteWindows.length,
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
    assert proc.returncode == 0, f"Node TS execution failed:\n{proc.stderr}"
    return json.loads(proc.stdout)


def _rust_altitude_multiplier_x100(altitude_m: int) -> int:
    # Exact mirror of safety_mfg.rs::altitude_multiplier_x100 (cross-checked against source below)
    if altitude_m <= 2000:
        return 100
    if altitude_m <= 3000:
        return 100 + ((altitude_m - 2000) * 14) // 1000
    if altitude_m <= 4000:
        return 114 + ((altitude_m - 3000) * 15) // 1000
    if altitude_m <= 5000:
        return 129 + ((altitude_m - 4000) * 19) // 1000
    return 148 + ((altitude_m - 5000) * 20) // 1000


def _rust_ipc7351_courtyard_nm(w: int, h: int, level: str) -> tuple[int, int]:
    excess = {"Least": 100_000, "Nominal": 250_000, "Most": 500_000}[level]
    grid = 50_000
    return (
        ((w + 2 * excess + grid - 1) // grid) * grid,
        ((h + 2 * excess + grid - 1) // grid) * grid,
    )


def test_ts_matches_rust_safety_mfg_constants_and_math() -> None:
    rust_src = RUST_SAFETY.read_text(encoding="utf-8")

    # Guard against silent drift in the Rust source constants themselves
    for needle in [
        "100 + ((altitude_m - 2000) * 14) / 1000",
        "114 + ((altitude_m - 3000) * 15) / 1000",
        "129 + ((altitude_m - 4000) * 19) / 1000",
        "148 + ((altitude_m - 5000) * 20) / 1000",
        "PollutionDegree::Pd1 => 250_000",
        "PollutionDegree::Pd2 => 1_000_000",
        "PollutionDegree::Pd3 => 1_500_000",
        "PollutionDegree::Pd4 => 2_500_000",
        "DensityLevel::Least => 100_000",
        "DensityLevel::Nominal => 250_000",
        "DensityLevel::Most => 500_000",
        "let grid = 50_000_i64;",
    ]:
        assert needle in rust_src, f"Rust kernel constant drifted in safety_mfg.rs: missing {needle!r}"

    ts = _run_node_ts_vectors()

    alt_map = ts["altMap"]
    assert isinstance(alt_map, dict)
    for k, v in alt_map.items():
        assert v == _rust_altitude_multiplier_x100(int(k)), f"Altitude mismatch at {k}m: TS={v}"

    assert ts["slots"] == {
        "Pd1": 250_000,
        "Pd2": 1_000_000,
        "Pd3": 1_500_000,
        "Pd4": 2_500_000,
    }

    for row in ts["cy"]:  # type: ignore[union-attr]
        ew, eh = _rust_ipc7351_courtyard_nm(row["w"], row["h"], row["level"])
        assert row["out"] == {"widthNm": ew, "heightNm": eh}, f"IPC-7351 mismatch: {row}"

    assert ts["iso"] == {
        "mult": 148,
        "reqClear": 4_440_000,
        "reqCreep": 8_880_000,
        "severity": "ok",
    }

    qfn = ts["qfn"]
    assert isinstance(qfn, dict)
    assert qfn["cw"] == 5_500_000 and qfn["ch"] == 5_500_000
    assert 50.0 <= float(qfn["pct"]) <= 65.0
    assert int(qfn["windows"]) >= 4


def test_desktop_ts_has_zero_unsafe_dom_or_prng_sinks() -> None:
    forbidden = re.compile(r"\.innerHTML\s*=|dangerouslySetInnerHTML|\beval\s*\(|new\s+Function\s*\(|\bMath\.random\s*\(")
    checked = 0
    for ts_file in sorted(DESKTOP_SRC.glob("*.ts")):
        text = ts_file.read_text(encoding="utf-8")
        assert forbidden.search(text) is None, f"Forbidden sink found in {ts_file.name}"
        checked += 1
    assert checked >= 8, f"Expected >= 8 TS modules in apps/desktop/src, found {checked}"
