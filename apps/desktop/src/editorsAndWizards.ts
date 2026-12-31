/**
 * Pure TypeScript Schematic/PCB Editors & IPC-7351/7525 Library Wizards (S6.02.b).
 *
 * Covers:
 * - Schematic Editor ERC model (PWR_OUT shorts, floating INPUT, undriven PWR_IN)
 * - PCB Editor model (`is_net_tie` exemption, locked-part guard, exact BigInt DRC crossings,
 *   Appearance/Selection/Properties filters)
 * - IPC-7351B/C Footprint Wizard (bit-for-bit parity with cad-geom::safety_mfg::ipc7351_courtyard_nm)
 * - IPC-7525 QFN Thermal-Pad Segmented Stencil Generator (50-65% paste area ratio)
 * - Symbol <-> Footprint Pin Parity Checker (`PIN_PARITY_MISMATCH`)
 * - 9-Tab PCB Calculator (IPC-2152, Microstrip, Diff Pair, Via, RF Stub, Divider, Creepage,
 *   Resistor Code, Thermal Via Array)
 * - `pl_editor` Drawing Sheet & `bitmap2component` deterministic RLE vectorizer
 */

import {
  type CtiGroup,
  type InsulationClass,
  type PollutionDegree,
  type SegmentNm,
  SPEED_OF_LIGHT_M_PER_S,
  computeAltitudeCreepageGhost,
  computeImpedanceHudGhost,
  segmentsIntersectExact,
} from './hudGhosts.ts';

// ---------------------------------------------------------------------------
// 1. IPC-7351B/C Footprint & IPC-7525 Stencil Wizards
// ---------------------------------------------------------------------------

export type DensityLevel = 'Least' | 'Nominal' | 'Most';

/** Exact parity with packages/cad-geom/src/safety_mfg.rs::ipc7351_courtyard_nm. */
export function ipc7351CourtyardNm(
  bodyWidthNm: bigint,
  bodyHeightNm: bigint,
  level: DensityLevel,
): { widthNm: bigint; heightNm: bigint } {
  if (bodyWidthNm <= 0n || bodyHeightNm <= 0n) {
    throw new Error('INVALID_SCHEMA: body dimensions must be positive');
  }
  const excess =
    level === 'Least' ? 100_000n : level === 'Nominal' ? 250_000n : 500_000n;
  const grid = 50_000n;
  const roundUp50um = (v: bigint): bigint => ((v + grid - 1n) / grid) * grid;
  return {
    widthNm: roundUp50um(bodyWidthNm + 2n * excess),
    heightNm: roundUp50um(bodyHeightNm + 2n * excess),
  };
}

export interface QfnWizardInput {
  bodyWidthNm: bigint;
  bodyHeightNm: bigint;
  pitchNm: bigint;
  pinCount: number;
  exposedPadWidthNm: bigint;
  exposedPadHeightNm: bigint;
  level: DensityLevel;
  stencilTargetCoveragePct?: number;
}

export interface PasteWindowNm {
  readonly xNm: bigint;
  readonly yNm: bigint;
  readonly widthNm: bigint;
  readonly heightNm: bigint;
}

export interface QfnWizardResult {
  courtyardWidthNm: bigint;
  courtyardHeightNm: bigint;
  padWidthNm: bigint;
  padLengthNm: bigint;
  pasteWindows: PasteWindowNm[];
  pasteCoveragePct: number;
  gridRows: number;
  gridCols: number;
}

/** Generate IPC-7351B QFN courtyard + IPC-7525 window-pane segmented thermal-pad stencil. */
export function generateQfnFootprintWizard(input: QfnWizardInput): QfnWizardResult {
  if (input.pinCount < 4 || input.pinCount % 4 !== 0) {
    throw new Error('INVALID_SCHEMA: QFN pinCount must be a multiple of 4 (>= 4)');
  }
  if (input.pitchNm <= 0n || input.exposedPadWidthNm <= 0n || input.exposedPadHeightNm <= 0n) {
    throw new Error('INVALID_SCHEMA: QFN pitch and exposed pad dimensions must be positive');
  }
  const targetPct = input.stencilTargetCoveragePct ?? 60;
  if (!Number.isFinite(targetPct) || targetPct < 50 || targetPct > 65) {
    throw new Error(`INVALID_SCHEMA: IPC-7525 paste coverage target must be in [50, 65]% (got ${targetPct})`);
  }

  const cy = ipc7351CourtyardNm(input.bodyWidthNm, input.bodyHeightNm, input.level);
  const padWidthNm = (input.pitchNm * 52n) / 100n;
  const padLengthNm = input.level === 'Most' ? 950_000n : input.level === 'Nominal' ? 850_000n : 750_000n;

  // Choose grid so each window pane stays <= ~1.5 mm and achieves exact target coverage
  const chooseCells = (dimNm: bigint): number => Math.max(2, Math.min(6, Math.ceil(Number(dimNm) / 1_500_000)));
  const gridCols = chooseCells(input.exposedPadWidthNm);
  const gridRows = chooseCells(input.exposedPadHeightNm);

  const cellW = input.exposedPadWidthNm / BigInt(gridCols);
  const cellH = input.exposedPadHeightNm / BigInt(gridRows);
  // Linear scale per axis = sqrt(targetCoverageFraction)
  const scaleMilli = BigInt(Math.round(Math.sqrt(targetPct / 100) * 1000));
  const winW = (cellW * scaleMilli) / 1000n;
  const winH = (cellH * scaleMilli) / 1000n;
  if (winW <= 0n || winH <= 0n) {
    throw new Error('INVALID_SCHEMA: exposed pad too small for segmented stencil windows');
  }

  const pasteWindows: PasteWindowNm[] = [];
  const startX = -input.exposedPadWidthNm / 2n;
  const startY = -input.exposedPadHeightNm / 2n;
  for (let r = 0; r < gridRows; r += 1) {
    for (let c = 0; c < gridCols; c += 1) {
      const cx = startX + BigInt(c) * cellW + cellW / 2n;
      const cyPos = startY + BigInt(r) * cellH + cellH / 2n;
      pasteWindows.push({
        xNm: cx - winW / 2n,
        yNm: cyPos - winH / 2n,
        widthNm: winW,
        heightNm: winH,
      });
    }
  }

  const totalPasteArea = BigInt(pasteWindows.length) * winW * winH;
  const padArea = input.exposedPadWidthNm * input.exposedPadHeightNm;
  const pasteCoveragePct = Number((totalPasteArea * 10_000n) / padArea) / 100;

  return {
    courtyardWidthNm: cy.widthNm,
    courtyardHeightNm: cy.heightNm,
    padWidthNm,
    padLengthNm,
    pasteWindows,
    pasteCoveragePct,
    gridRows,
    gridCols,
  };
}

// ---------------------------------------------------------------------------
// 2. Symbol <-> Footprint Pin Parity Checker
// ---------------------------------------------------------------------------

export interface PinParityResult {
  ok: boolean;
  errorCode: 'PIN_PARITY_MISMATCH' | null;
  missingInFootprint: string[];
  extraInFootprint: string[];
  duplicateSymbolPins: string[];
  duplicateFootprintPins: string[];
}

export function verifySymbolFootprintParity(
  symbolPins: ReadonlyArray<string>,
  footprintPads: ReadonlyArray<string>,
): PinParityResult {
  const findDupes = (items: ReadonlyArray<string>): string[] => {
    const seen = new Set<string>();
    const dupes = new Set<string>();
    for (const raw of items) {
      const key = raw.trim();
      if (seen.has(key)) dupes.add(key);
      seen.add(key);
    }
    return [...dupes].sort();
  };

  const symSet = new Set(symbolPins.map((p) => p.trim()).filter(Boolean));
  const fpSet = new Set(footprintPads.map((p) => p.trim()).filter(Boolean));
  const missingInFootprint = [...symSet].filter((p) => !fpSet.has(p)).sort();
  const extraInFootprint = [...fpSet].filter((p) => !symSet.has(p)).sort();
  const duplicateSymbolPins = findDupes(symbolPins);
  const duplicateFootprintPins = findDupes(footprintPads);

  const ok =
    missingInFootprint.length === 0 &&
    extraInFootprint.length === 0 &&
    duplicateSymbolPins.length === 0 &&
    duplicateFootprintPins.length === 0;

  return {
    ok,
    errorCode: ok ? null : 'PIN_PARITY_MISMATCH',
    missingInFootprint,
    extraInFootprint,
    duplicateSymbolPins,
    duplicateFootprintPins,
  };
}

// ---------------------------------------------------------------------------
// 3. Schematic ERC Model
// ---------------------------------------------------------------------------

export type ElecPinType = 'INPUT' | 'OUTPUT' | 'BIDIR' | 'PWR_IN' | 'PWR_OUT' | 'PASSIVE' | 'OPEN_COLLECTOR' | 'PWR_FLAG';

export interface SchematicPin {
  refdes: string;
  pin: string;
  net: string;
  elecType: ElecPinType;
}

export interface ErcViolation {
  code: 'PWR_OUT_SHORT' | 'OUTPUT_CONFLICT' | 'UNCONNECTED_INPUT' | 'UNDRIVEN_POWER_NET';
  net: string;
  pins: string[];
  severity: 'error' | 'warning';
}

export function runSchematicErc(pins: ReadonlyArray<SchematicPin>): ErcViolation[] {
  const byNet = new Map<string, SchematicPin[]>();
  const violations: ErcViolation[] = [];

  for (const pin of pins) {
    const net = pin.net.trim();
    if (!net) {
      if (pin.elecType === 'INPUT' || pin.elecType === 'PWR_IN') {
        violations.push({
          code: 'UNCONNECTED_INPUT',
          net: '<unconnected>',
          pins: [`${pin.refdes}.${pin.pin}`],
          severity: 'error',
        });
      }
      continue;
    }
    const list = byNet.get(net) ?? [];
    list.push(pin);
    byNet.set(net, list);
  }

  for (const [net, netPins] of byNet.entries()) {
    const pwrOuts = netPins.filter((p) => p.elecType === 'PWR_OUT');
    if (pwrOuts.length > 1) {
      violations.push({
        code: 'PWR_OUT_SHORT',
        net,
        pins: pwrOuts.map((p) => `${p.refdes}.${p.pin}`),
        severity: 'error',
      });
    }
    const outputs = netPins.filter((p) => p.elecType === 'OUTPUT');
    if (outputs.length > 1) {
      violations.push({
        code: 'OUTPUT_CONFLICT',
        net,
        pins: outputs.map((p) => `${p.refdes}.${p.pin}`),
        severity: 'error',
      });
    }
    const pwrIns = netPins.filter((p) => p.elecType === 'PWR_IN');
    const hasPowerDriver = netPins.some((p) => p.elecType === 'PWR_OUT' || p.elecType === 'PWR_FLAG');
    if (pwrIns.length > 0 && !hasPowerDriver) {
      violations.push({
        code: 'UNDRIVEN_POWER_NET',
        net,
        pins: pwrIns.map((p) => `${p.refdes}.${p.pin}`),
        severity: 'error',
      });
    }
    if (netPins.length === 1 && netPins[0].elecType === 'INPUT') {
      violations.push({
        code: 'UNCONNECTED_INPUT',
        net,
        pins: [`${netPins[0].refdes}.${netPins[0].pin}`],
        severity: 'error',
      });
    }
  }

  return violations;
}

// ---------------------------------------------------------------------------
// 4. PCB Editor Model (`is_net_tie` exemption + exact BigInt crossings)
// ---------------------------------------------------------------------------

export interface PcbTrack {
  readonly id: string;
  readonly net: string;
  readonly layer: string;
  readonly widthNm: bigint;
  readonly segment: SegmentNm;
  readonly locked?: boolean;
}

export interface NetTieBridge {
  readonly refdes: string;
  readonly isNetTie: boolean;
  readonly nets: readonly [string, string];
  readonly layer: string;
}

export interface PcbCrossingViolation {
  trackA: string;
  trackB: string;
  netA: string;
  netB: string;
  layer: string;
}

export interface EditorVisibilityFilter {
  showTracks: boolean;
  showVias: boolean;
  showZones: boolean;
  showCourtyards: boolean;
  activeLayer: string;
}

function isExemptByNetTie(
  netA: string,
  netB: string,
  layer: string,
  netTies: ReadonlyArray<NetTieBridge>,
): boolean {
  for (const nt of netTies) {
    if (!nt.isNetTie || nt.layer !== layer) continue;
    const [n1, n2] = nt.nets;
    if ((n1 === netA && n2 === netB) || (n1 === netB && n2 === netA)) {
      return true;
    }
  }
  return false;
}

export function checkPcbTrackCrossings(
  tracks: ReadonlyArray<PcbTrack>,
  netTies: ReadonlyArray<NetTieBridge> = [],
): PcbCrossingViolation[] {
  const violations: PcbCrossingViolation[] = [];
  for (let i = 0; i < tracks.length; i += 1) {
    const a = tracks[i];
    for (let j = i + 1; j < tracks.length; j += 1) {
      const b = tracks[j];
      if (a.layer !== b.layer || a.net === b.net) continue;
      if (isExemptByNetTie(a.net, b.net, a.layer, netTies)) continue;
      if (segmentsIntersectExact(a.segment, b.segment)) {
        violations.push({
          trackA: a.id,
          trackB: b.id,
          netA: a.net,
          netB: b.net,
          layer: a.layer,
        });
      }
    }
  }
  return violations;
}

export function mutatePcbTrackWidth(
  track: PcbTrack,
  newWidthNm: bigint,
): { ok: true; track: PcbTrack } | { ok: false; errorCode: 'KERNEL_LOCK_VIOLATION' | 'INVALID_SCHEMA'; message: string } {
  if (track.locked) {
    return {
      ok: false,
      errorCode: 'KERNEL_LOCK_VIOLATION',
      message: `Track '${track.id}' is human-locked`,
    };
  }
  if (newWidthNm <= 0n) {
    return {
      ok: false,
      errorCode: 'INVALID_SCHEMA',
      message: 'Track width must be positive',
    };
  }
  return { ok: true, track: { ...track, widthNm: newWidthNm } };
}

// ---------------------------------------------------------------------------
// 5. 9-Tab PCB Calculator
// ---------------------------------------------------------------------------

/** Tab 1: IPC-2152 (conservative IPC-2221 curve) trace width in mm. */
export function calcIpc2152TrackWidthMm(
  currentA: number,
  tempRiseC: number,
  copperThicknessOz: number,
  internalLayer: boolean,
): number {
  if (!Number.isFinite(currentA) || currentA <= 0 || !Number.isFinite(tempRiseC) || tempRiseC <= 0 || !Number.isFinite(copperThicknessOz) || copperThicknessOz <= 0) {
    throw new Error('INVALID_SCHEMA: IPC-2152 inputs must be positive');
  }
  const k = internalLayer ? 0.024 : 0.048;
  const areaMil2 = (currentA / (k * tempRiseC ** 0.44)) ** (1 / 0.725);
  const thicknessMil = copperThicknessOz * 1.378;
  const widthMil = areaMil2 / thicknessMil;
  return widthMil * 0.0254;
}

/** Tab 2: Microstrip Z0. */
export function calcMicrostripZ0Ohm(
  widthNm: bigint,
  heightNm: bigint,
  thicknessNm: bigint,
  er: number,
): number {
  return computeImpedanceHudGhost({
    traceLengthNm: 10_000_000n,
    widthNm,
    dielectricHeightNm: heightNm,
    copperThicknessNm: thicknessNm,
    er,
  }).z0Ohm;
}

/** Tab 3: Edge-coupled differential pair Zdiff (Ohm). */
export function calcDiffPairZdiffOhm(z0SingleOhm: number, spacingNm: bigint, heightNm: bigint): number {
  if (!Number.isFinite(z0SingleOhm) || z0SingleOhm <= 0 || spacingNm <= 0n || heightNm <= 0n) {
    throw new Error('INVALID_SCHEMA: diff pair inputs must be positive');
  }
  const sOverH = Number(spacingNm) / Number(heightNm);
  return 2 * z0SingleOhm * (1 - 0.48 * Math.exp(-0.96 * sOverH));
}

/** Tab 4: Via DC resistance (mOhm) and loop inductance (nH). */
export function calcViaMetrics(
  drillMm: number,
  platingMm: number,
  boardThicknessMm: number,
): { inductanceNh: number; barrelAreaMm2: number; resistanceMohm: number } {
  if (drillMm <= 0 || platingMm <= 0 || boardThicknessMm <= 0) {
    throw new Error('INVALID_SCHEMA: via dimensions must be positive');
  }
  // Standard Goldfarb-Pucel approximate via inductance (nH)
  const h = boardThicknessMm;
  const d = drillMm;
  const inductanceNh = 0.2 * h * (Math.log((4 * h) / d) + 1);
  const outerD = d + 2 * platingMm;
  const barrelAreaMm2 = (Math.PI / 4) * (outerD * outerD - d * d);
  // Copper resistivity 1.724e-5 Ohm*mm
  const resistanceMohm = ((1.724e-5 * h) / barrelAreaMm2) * 1000;
  return { inductanceNh, barrelAreaMm2, resistanceMohm };
}

/** Tab 5: RF guided wavelength and quarter-wave stub length (mm). */
export function calcRfStubLengthMm(freqHz: number, erEff: number): { lambdaMm: number; quarterWaveMm: number } {
  if (!Number.isFinite(freqHz) || freqHz <= 0 || !Number.isFinite(erEff) || erEff < 1) {
    throw new Error('INVALID_SCHEMA: frequency must be > 0 and erEff >= 1');
  }
  const lambdaMm = (SPEED_OF_LIGHT_M_PER_S / (freqHz * Math.sqrt(erEff))) * 1000;
  return { lambdaMm, quarterWaveMm: lambdaMm / 4 };
}

/** Tab 6: Voltage divider output and load-free ratio. */
export function calcVoltageDivider(vinV: number, rTopOhm: number, rBotOhm: number): { voutV: number; dividerCurrentMa: number } {
  if (!Number.isFinite(vinV) || rTopOhm < 0 || rBotOhm <= 0) {
    throw new Error('INVALID_SCHEMA: invalid divider resistances');
  }
  const total = rTopOhm + rBotOhm;
  const voutV = (vinV * rBotOhm) / total;
  return { voutV, dividerCurrentMa: (vinV / total) * 1000 };
}

/** Tab 7: IEC 60664-1 altitude creepage & clearance tab. */
export function calcSpacingTab(
  workingVrms: number,
  baseClearanceNm: bigint,
  pd: PollutionDegree,
  cti: CtiGroup,
  insulation: InsulationClass,
  altitudeM: number,
): { requiredClearanceNm: bigint; requiredCreepageNm: bigint; multiplierX100: number } {
  const g = computeAltitudeCreepageGhost({
    workingVrms,
    baseClearanceNm,
    pollutionDegree: pd,
    ctiGroup: cti,
    insulation,
    altitudeM,
    measuredClearanceNm: 0n,
    measuredDirectCreepageNm: 0n,
  });
  return {
    requiredClearanceNm: g.requiredClearanceNm,
    requiredCreepageNm: g.requiredCreepageNm,
    multiplierX100: g.altitudeMultiplierX100,
  };
}

/** Tab 8: 3-digit / 4-digit / R-notation SMD resistor decoder (returns Ohms). */
export function decodeSmdResistorCode(code: string): number {
  const clean = code.trim().toUpperCase();
  if (/^\d*R\d+$/.test(clean) || /^\d+R\d*$/.test(clean)) {
    const val = Number.parseFloat(clean.replace('R', '.'));
    if (Number.isFinite(val)) return val;
  }
  if (/^\d{3}$/.test(clean)) {
    const sig = Number.parseInt(clean.slice(0, 2), 10);
    const mul = Number.parseInt(clean.slice(2), 10);
    return sig * 10 ** mul;
  }
  if (/^\d{4}$/.test(clean)) {
    const sig = Number.parseInt(clean.slice(0, 3), 10);
    const mul = Number.parseInt(clean.slice(3), 10);
    return sig * 10 ** mul;
  }
  throw new Error(`INVALID_SCHEMA: unsupported SMD resistor code '${code}'`);
}

/** Tab 9: Thermal via array minimum count estimator for QFN/DPAK power pad. */
export function calcThermalViaArray(
  powerW: number,
  targetDeltaTC: number,
  viaThermalResistanceCW = 45,
): { minViaCount: number; arrayRthetaCW: number } {
  if (!Number.isFinite(powerW) || powerW <= 0 || !Number.isFinite(targetDeltaTC) || targetDeltaTC <= 0 || viaThermalResistanceCW <= 0) {
    throw new Error('INVALID_SCHEMA: thermal via inputs must be positive');
  }
  const requiredRtheta = targetDeltaTC / powerW;
  const minViaCount = Math.max(1, Math.ceil(viaThermalResistanceCW / requiredRtheta));
  return { minViaCount, arrayRthetaCW: viaThermalResistanceCW / minViaCount };
}

// ---------------------------------------------------------------------------
// 6. `pl_editor` Title Block & `bitmap2component` Deterministic Vectorizer
// ---------------------------------------------------------------------------

export interface TitleBlockSpec {
  project: string;
  revision: string;
  sheetNumber: number;
  sheetCount: number;
  pageSize: 'A4' | 'A3' | 'US_LETTER';
}

export function validateTitleBlock(tb: TitleBlockSpec): boolean {
  return (
    tb.project.trim().length > 0 &&
    tb.revision.trim().length > 0 &&
    Number.isInteger(tb.sheetNumber) &&
    Number.isInteger(tb.sheetCount) &&
    tb.sheetNumber >= 1 &&
    tb.sheetCount >= tb.sheetNumber
  );
}

export interface VectorRectPx {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Deterministic grayscale threshold -> horizontal RLE rectangles for silkscreen logos. */
export function bitmap2ComponentRle(
  grayPixels: Uint8Array,
  widthPx: number,
  heightPx: number,
  threshold = 128,
): VectorRectPx[] {
  if (!Number.isInteger(widthPx) || widthPx <= 0 || !Number.isInteger(heightPx) || heightPx <= 0) {
    throw new Error('INVALID_SCHEMA: bitmap dimensions must be positive integers');
  }
  if (grayPixels.length !== widthPx * heightPx) {
    throw new Error('INVALID_SCHEMA: grayPixels length mismatch');
  }
  const rects: VectorRectPx[] = [];
  for (let y = 0; y < heightPx; y += 1) {
    let runStart = -1;
    for (let x = 0; x <= widthPx; x += 1) {
      const dark = x < widthPx && grayPixels[y * widthPx + x] < threshold;
      if (dark && runStart < 0) {
        runStart = x;
      } else if (!dark && runStart >= 0) {
        rects.push({ x: runStart, y, width: x - runStart, height: 1 });
        runStart = -1;
      }
    }
  }
  return rects;
}
