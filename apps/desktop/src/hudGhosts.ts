/**
 * Pure TypeScript 60 FPS Live Engineering HUD Ghosts & 1-Drag = 1-Undo Controller (S6.02.a).
 *
 * Geometry Invariants:
 * - Planar coordinates are exact signed `bigint` nanometers (1 mm = 1_000_000n nm).
 * - Angles are exact signed `number` millidegrees normalized to [0, 360_000).
 * - Zero unsafe DOM sinks, dynamic code execution, or non-crypto PRNG.
 * - Formulas match packages/cad-geom/src/{drc_extended.rs,safety_mfg.rs} bit-for-bit.
 */

import { UndoStack } from './undoStack.ts';

export interface PointNm {
  readonly xNm: bigint;
  readonly yNm: bigint;
}

export interface SegmentNm {
  readonly a: PointNm;
  readonly b: PointNm;
}

export type PollutionDegree = 'Pd1' | 'Pd2' | 'Pd3' | 'Pd4';
export type CtiGroup = 'I' | 'II' | 'IIIa' | 'IIIb';
export type InsulationClass = 'Functional' | 'Basic' | 'Supplementary' | 'Reinforced';
export type HudSeverity = 'ok' | 'warn' | 'fail';

export const NM_PER_MM = 1_000_000n;
export const FRAME_BUDGET_60FPS_US = 16_666;
export const SPEED_OF_LIGHT_M_PER_S = 299_792_458;

/** Normalize signed millidegrees into canonical [0, 360_000). */
export function normalizeMdeg(angleMdeg: number): number {
  if (!Number.isFinite(angleMdeg) || !Number.isInteger(angleMdeg)) {
    throw new Error(`INVALID_SCHEMA: angleMdeg must be a finite integer (got ${angleMdeg})`);
  }
  const mod = angleMdeg % 360_000;
  return mod < 0 ? mod + 360_000 : mod;
}

function orient128(a: PointNm, b: PointNm, c: PointNm): bigint {
  // Exact BigInt cross product — zero overflow even for coordinates beyond 2^53.
  return (b.xNm - a.xNm) * (c.yNm - a.yNm) - (b.yNm - a.yNm) * (c.xNm - a.xNm);
}

function onSegmentInclusive(a: PointNm, b: PointNm, p: PointNm): boolean {
  const minX = a.xNm < b.xNm ? a.xNm : b.xNm;
  const maxX = a.xNm > b.xNm ? a.xNm : b.xNm;
  const minY = a.yNm < b.yNm ? a.yNm : b.yNm;
  const maxY = a.yNm > b.yNm ? a.yNm : b.yNm;
  return p.xNm >= minX && p.xNm <= maxX && p.yNm >= minY && p.yNm <= maxY;
}

/** Exact integer segment-segment intersection matching cad-geom::drc_extended::segments_intersect_i128. */
export function segmentsIntersectExact(s1: SegmentNm, s2: SegmentNm): boolean {
  const { a, b } = s1;
  const { a: c, b: d } = s2;
  const o1 = orient128(a, b, c);
  const o2 = orient128(a, b, d);
  const o3 = orient128(c, d, a);
  const o4 = orient128(c, d, b);

  if (((o1 > 0n && o2 < 0n) || (o1 < 0n && o2 > 0n)) && ((o3 > 0n && o4 < 0n) || (o3 < 0n && o4 > 0n))) {
    return true;
  }
  if (o1 === 0n && onSegmentInclusive(a, b, c)) return true;
  if (o2 === 0n && onSegmentInclusive(a, b, d)) return true;
  if (o3 === 0n && onSegmentInclusive(c, d, a)) return true;
  if (o4 === 0n && onSegmentInclusive(c, d, b)) return true;
  return false;
}

/** Euclidean segment length in exact nanometers (integer sqrt floored) and mm display string. */
export function bigintSqrt(n: bigint): bigint {
  if (n < 0n) {
    throw new Error('INVALID_SCHEMA: bigintSqrt negative input');
  }
  if (n < 2n) return n;
  let x = n;
  let y = (x + 1n) >> 1n;
  while (y < x) {
    x = y;
    y = (x + n / x) >> 1n;
  }
  return x;
}

export function pointDistanceNm(a: PointNm, b: PointNm): bigint {
  const dx = a.xNm - b.xNm;
  const dy = a.yNm - b.yNm;
  return bigintSqrt(dx * dx + dy * dy);
}

// ---------------------------------------------------------------------------
// Ghost 1: Impedance / Length / Delay / Skew (Ohm / mm / ps)
// ---------------------------------------------------------------------------

export interface ImpedanceHudInput {
  traceLengthNm: bigint;
  widthNm: bigint;
  dielectricHeightNm: bigint;
  copperThicknessNm: bigint;
  er: number;
  referenceLengthNm?: bigint;
  maxSkewPs?: number;
}

export interface ImpedanceHudGhost {
  kind: 'impedance_length_delay';
  z0Ohm: number;
  erEff: number;
  lengthMm: number;
  delayPs: number;
  skewPs: number | null;
  severity: HudSeverity;
  label: string;
}

export function computeImpedanceHudGhost(input: ImpedanceHudInput): ImpedanceHudGhost {
  if (input.widthNm <= 0n || input.dielectricHeightNm <= 0n || input.copperThicknessNm <= 0n || input.traceLengthNm < 0n) {
    throw new Error('INVALID_SCHEMA: trace geometry dimensions must be positive (length >= 0)');
  }
  if (!Number.isFinite(input.er) || input.er < 1.0) {
    throw new Error(`INVALID_SCHEMA: dielectric er must be >= 1.0 (got ${input.er})`);
  }

  const w = Number(input.widthNm) / 1e6;
  const h = Number(input.dielectricHeightNm) / 1e6;
  const t = Number(input.copperThicknessNm) / 1e6;
  // IPC-2141 / Hammerstad microstrip effective width and Z0 approximation
  const wEff = w + (t / Math.PI) * (1 + Math.log((2 * h) / Math.max(t, 1e-6)));
  const u = wEff / h;
  const erEff = (input.er + 1) / 2 + ((input.er - 1) / 2) / Math.sqrt(1 + 12 / u);
  const z0Ohm =
    u <= 1
      ? (60 / Math.sqrt(erEff)) * Math.log(8 / u + 0.25 * u)
      : (120 * Math.PI) / (Math.sqrt(erEff) * (u + 1.393 + 0.667 * Math.log(u + 1.444)));

  const lengthMm = Number(input.traceLengthNm) / 1e6;
  // Propagation speed v = c / sqrt(erEff) -> ps/mm = sqrt(erEff) * 1e9 / c
  const psPerMm = (Math.sqrt(erEff) * 1e9) / SPEED_OF_LIGHT_M_PER_S;
  const delayPs = lengthMm * psPerMm;

  let skewPs: number | null = null;
  let severity: HudSeverity = 'ok';
  const maxSkewPs = input.maxSkewPs ?? 2.0;
  if (input.referenceLengthNm !== undefined) {
    if (input.referenceLengthNm < 0n) {
      throw new Error('INVALID_SCHEMA: referenceLengthNm must be >= 0');
    }
    const refDelayPs = (Number(input.referenceLengthNm) / 1e6) * psPerMm;
    skewPs = delayPs - refDelayPs;
    const absSkew = Math.abs(skewPs);
    if (absSkew > maxSkewPs) {
      severity = 'fail';
    } else if (absSkew > maxSkewPs * 0.75) {
      severity = 'warn';
    }
  }

  const skewText = skewPs === null ? '' : ` | Δ${skewPs >= 0 ? '+' : ''}${skewPs.toFixed(2)} ps`;
  return {
    kind: 'impedance_length_delay',
    z0Ohm,
    erEff,
    lengthMm,
    delayPs,
    skewPs,
    severity,
    label: `${z0Ohm.toFixed(1)} Ω | ${lengthMm.toFixed(2)} mm | ${delayPs.toFixed(1)} ps${skewText}`,
  };
}

// ---------------------------------------------------------------------------
// Ghost 2: Split-Plane Halo
// ---------------------------------------------------------------------------

export interface SplitPlaneHaloGhost {
  kind: 'split_plane_halo';
  crossesGap: boolean;
  crossingGapIds: string[];
  severity: HudSeverity;
  haloRadiusNm: bigint;
  label: string;
}

export function computeSplitPlaneHaloGhost(
  traceSeg: SegmentNm,
  planeSplits: ReadonlyArray<{ id: string; segment: SegmentNm }>,
  haloRadiusNm = 1_000_000n,
): SplitPlaneHaloGhost {
  if (haloRadiusNm < 0n) {
    throw new Error('INVALID_SCHEMA: haloRadiusNm must be >= 0');
  }
  const crossingGapIds: string[] = [];
  for (const split of planeSplits) {
    if (segmentsIntersectExact(traceSeg, split.segment)) {
      crossingGapIds.push(split.id);
    }
  }
  const crossesGap = crossingGapIds.length > 0;
  return {
    kind: 'split_plane_halo',
    crossesGap,
    crossingGapIds,
    severity: crossesGap ? 'fail' : 'ok',
    haloRadiusNm,
    label: crossesGap
      ? `SPLIT_PLANE_CROSSING (${crossingGapIds.join(', ')})`
      : 'Return plane continuous',
  };
}

// ---------------------------------------------------------------------------
// Ghost 3: Decoupling Capacitor Tether
// ---------------------------------------------------------------------------

export interface DecouplingTetherGhost {
  kind: 'decoupling_tether';
  euclideanNm: bigint;
  manhattanNm: bigint;
  estInductanceNh: number;
  severity: HudSeverity;
  label: string;
}

export function computeDecouplingTetherGhost(
  capPad: PointNm,
  icSupplyPad: PointNm,
  goodLimitNm = 3_000_000n,
  warnLimitNm = 6_000_000n,
): DecouplingTetherGhost {
  if (goodLimitNm <= 0n || warnLimitNm < goodLimitNm) {
    throw new Error('INVALID_SCHEMA: invalid decoupling tether thresholds');
  }
  const dx = capPad.xNm >= icSupplyPad.xNm ? capPad.xNm - icSupplyPad.xNm : icSupplyPad.xNm - capPad.xNm;
  const dy = capPad.yNm >= icSupplyPad.yNm ? capPad.yNm - icSupplyPad.yNm : icSupplyPad.yNm - capPad.yNm;
  const manhattanNm = dx + dy;
  const euclideanNm = pointDistanceNm(capPad, icSupplyPad);
  const mm = Number(euclideanNm) / 1e6;
  // ~0.5 nH/mm loop inductance estimate for closely spaced microstrip/return pair
  const estInductanceNh = mm * 0.5;
  const severity: HudSeverity =
    euclideanNm <= goodLimitNm ? 'ok' : euclideanNm <= warnLimitNm ? 'warn' : 'fail';
  return {
    kind: 'decoupling_tether',
    euclideanNm,
    manhattanNm,
    estInductanceNh,
    severity,
    label: `Decap tether ${mm.toFixed(2)} mm (~${estInductanceNh.toFixed(2)} nH)`,
  };
}

// ---------------------------------------------------------------------------
// Ghost 4: IEC 60664-1 Altitude Creepage & Clearance Ring
// Exact parity with packages/cad-geom/src/safety_mfg.rs
// ---------------------------------------------------------------------------

export function altitudeMultiplierX100(altitudeM: number): number {
  if (!Number.isInteger(altitudeM) || altitudeM < 0) {
    throw new Error(`INVALID_SCHEMA: altitudeM must be a non-negative integer (got ${altitudeM})`);
  }
  if (altitudeM <= 2000) return 100;
  if (altitudeM <= 3000) return 100 + Math.trunc(((altitudeM - 2000) * 14) / 1000);
  if (altitudeM <= 4000) return 114 + Math.trunc(((altitudeM - 3000) * 15) / 1000);
  if (altitudeM <= 5000) return 129 + Math.trunc(((altitudeM - 4000) * 19) / 1000);
  return 148 + Math.trunc(((altitudeM - 5000) * 20) / 1000);
}

export function minEffectiveSlotWidthNm(pd: PollutionDegree): bigint {
  switch (pd) {
    case 'Pd1': return 250_000n;
    case 'Pd2': return 1_000_000n;
    case 'Pd3': return 1_500_000n;
    case 'Pd4': return 2_500_000n;
  }
}

export interface AltitudeCreepageInput {
  workingVrms: number;
  baseClearanceNm: bigint;
  pollutionDegree: PollutionDegree;
  ctiGroup: CtiGroup;
  insulation: InsulationClass;
  altitudeM: number;
  measuredClearanceNm: bigint;
  measuredDirectCreepageNm: bigint;
  slotWidthNm?: bigint;
  slotDetourCreepageNm?: bigint;
}

export interface AltitudeCreepageGhost {
  kind: 'altitude_creepage_ring';
  altitudeMultiplierX100: number;
  requiredClearanceNm: bigint;
  requiredCreepageNm: bigint;
  effectiveCreepageNm: bigint;
  slotCredited: boolean;
  severity: HudSeverity;
  clause: string;
  label: string;
}

export function computeAltitudeCreepageGhost(input: AltitudeCreepageInput): AltitudeCreepageGhost {
  if (!Number.isInteger(input.workingVrms) || input.workingVrms < 0) {
    throw new Error('INVALID_SCHEMA: workingVrms must be a non-negative integer');
  }
  if (input.baseClearanceNm < 0n || input.measuredClearanceNm < 0n || input.measuredDirectCreepageNm < 0n) {
    throw new Error('INVALID_SCHEMA: isolation distances must be >= 0');
  }
  const multX100 = BigInt(altitudeMultiplierX100(input.altitudeM));
  const insMult = input.insulation === 'Reinforced' ? 2n : 1n;
  const requiredClearanceNm = (input.baseClearanceNm * multX100 + 99n) / 100n;

  const v = BigInt(input.workingVrms);
  let baseCreepNm: bigint;
  if (input.pollutionDegree === 'Pd1') {
    baseCreepNm = v * 3_000n;
  } else if (input.pollutionDegree === 'Pd2') {
    baseCreepNm = input.ctiGroup === 'I' ? v * 5_000n : input.ctiGroup === 'II' ? v * 7_100n : v * 10_000n;
  } else if (input.pollutionDegree === 'Pd3') {
    baseCreepNm = input.ctiGroup === 'I' ? v * 12_800n : input.ctiGroup === 'II' ? v * 14_400n : v * 16_000n;
  } else {
    baseCreepNm = v * 20_000n;
  }

  const requiredCreepageNm = (baseCreepNm > requiredClearanceNm ? baseCreepNm : requiredClearanceNm) * insMult;
  const slotWidthNm = input.slotWidthNm ?? 0n;
  const slotDetourNm = input.slotDetourCreepageNm ?? 0n;
  const slotCredited = slotWidthNm >= minEffectiveSlotWidthNm(input.pollutionDegree) && slotDetourNm > 0n;
  const effectiveCreepageNm =
    slotCredited && slotDetourNm > input.measuredDirectCreepageNm ? slotDetourNm : input.measuredDirectCreepageNm;

  const clearOk = input.measuredClearanceNm >= requiredClearanceNm;
  const creepOk = effectiveCreepageNm >= requiredCreepageNm;
  const severity: HudSeverity = clearOk && creepOk ? 'ok' : 'fail';

  return {
    kind: 'altitude_creepage_ring',
    altitudeMultiplierX100: Number(multX100),
    requiredClearanceNm,
    requiredCreepageNm,
    effectiveCreepageNm,
    slotCredited,
    severity,
    clause: 'IEC 60664-1 Table A.2 / IEC 62368-1 Clause 5.4',
    label: `${(Number(multX100) / 100).toFixed(2)}x @ ${input.altitudeM}m | clr>=${(Number(requiredClearanceNm) / 1e6).toFixed(2)}mm | crp>=${(Number(requiredCreepageNm) / 1e6).toFixed(2)}mm`,
  };
}

// ---------------------------------------------------------------------------
// Ghost 5: Thermal Preview + Arrhenius 10 °C Halving Rule
// ---------------------------------------------------------------------------

export interface ThermalPreviewGhost {
  kind: 'thermal_preview';
  junctionTempC: number;
  effectiveRthetaJaCW: number;
  lifeFactorVsRef: number;
  severity: HudSeverity;
  label: string;
}

export function computeThermalPreviewGhost(
  ambientC: number,
  powerW: number,
  baseRthetaJaCW: number,
  thermalViaCount: number,
  tjMaxC = 125,
  refTempC = 55,
): ThermalPreviewGhost {
  if (!Number.isFinite(ambientC) || !Number.isFinite(powerW) || powerW < 0 || !Number.isFinite(baseRthetaJaCW) || baseRthetaJaCW <= 0) {
    throw new Error('INVALID_SCHEMA: invalid thermal preview inputs');
  }
  if (!Number.isInteger(thermalViaCount) || thermalViaCount < 0) {
    throw new Error('INVALID_SCHEMA: thermalViaCount must be a non-negative integer');
  }
  // Diminishing-return thermal via improvement (capped at 55% reduction vs bare pad)
  const viaReduction = Math.min(0.55, (thermalViaCount * 0.06) / (1 + thermalViaCount * 0.05));
  const effectiveRthetaJaCW = baseRthetaJaCW * (1 - viaReduction);
  const junctionTempC = ambientC + powerW * effectiveRthetaJaCW;
  // Arrhenius 10 C halving rule (matches pdn-solver::reliability_ac)
  const lifeFactorVsRef = 2 ** ((refTempC - junctionTempC) / 10);
  const severity: HudSeverity =
    junctionTempC >= tjMaxC - 10 ? 'fail' : junctionTempC >= tjMaxC - 25 ? 'warn' : 'ok';
  return {
    kind: 'thermal_preview',
    junctionTempC,
    effectiveRthetaJaCW,
    lifeFactorVsRef,
    severity,
    label: `Tj=${junctionTempC.toFixed(1)}°C (Rθ=${effectiveRthetaJaCW.toFixed(1)}°C/W, life ${lifeFactorVsRef.toFixed(2)}x@${refTempC}°C)`,
  };
}

// ---------------------------------------------------------------------------
// Ghost 6: Pin-1 Orientation Guide & Fab CPL Offset Check
// ---------------------------------------------------------------------------

export interface Pin1GuideGhost {
  kind: 'pin1_guide';
  cadRotationMdeg: number;
  fabOffsetMdeg: number;
  exportRotationMdeg: number;
  expectedPin1CardinalDeg: number;
  mismatch: boolean;
  severity: HudSeverity;
  label: string;
}

export function computePin1GuideGhost(
  cadRotationMdeg: number,
  fabOffsetMdeg: number,
  expectedExportMdeg?: number,
): Pin1GuideGhost {
  const cadNorm = normalizeMdeg(cadRotationMdeg);
  const offsetNorm = normalizeMdeg(fabOffsetMdeg);
  const exportRotationMdeg = normalizeMdeg(cadNorm + offsetNorm);
  const expectedNorm = expectedExportMdeg === undefined ? exportRotationMdeg : normalizeMdeg(expectedExportMdeg);
  const mismatch = exportRotationMdeg !== expectedNorm;
  return {
    kind: 'pin1_guide',
    cadRotationMdeg: cadNorm,
    fabOffsetMdeg: offsetNorm,
    exportRotationMdeg,
    expectedPin1CardinalDeg: exportRotationMdeg / 1000,
    mismatch,
    severity: mismatch ? 'fail' : 'ok',
    label: mismatch
      ? `PIN1_CPL_MISMATCH: export=${(exportRotationMdeg / 1000).toFixed(1)}° != expected=${(expectedNorm / 1000).toFixed(1)}°`
      : `Pin-1 CPL ${(exportRotationMdeg / 1000).toFixed(1)}° (CAD ${(cadNorm / 1000).toFixed(1)}° + fab ${(offsetNorm / 1000).toFixed(1)}°)`,
  };
}

// ---------------------------------------------------------------------------
// 1-Drag = 1-Undo Interactive Batch Controller w/ Human Lock Immunity
// ---------------------------------------------------------------------------

export interface DraggableComponent {
  readonly id: string;
  readonly xNm: bigint;
  readonly yNm: bigint;
  readonly rotationMdeg: number;
  readonly locked: boolean;
}

export interface DragFrameMetrics {
  totalMoves: number;
  hudFramesEmitted: number;
  lastFrameUs: number;
}

export class DragBatchController {
  private readonly undo: UndoStack<DraggableComponent>;
  private active: {
    start: DraggableComponent;
    current: DraggableComponent;
    lastEmitUs: number;
    metrics: DragFrameMetrics;
  } | null = null;

  constructor(undo: UndoStack<DraggableComponent>) {
    this.undo = undo;
  }

  pointerDown(component: DraggableComponent, nowUs: number): { ok: true } | { ok: false; errorCode: 'KERNEL_LOCK_VIOLATION'; message: string } {
    if (this.active !== null) {
      throw new Error('DRAG_ALREADY_ACTIVE');
    }
    if (component.locked) {
      return {
        ok: false,
        errorCode: 'KERNEL_LOCK_VIOLATION',
        message: `Component '${component.id}' is human-locked (locked=1)`,
      };
    }
    this.undo.beginBatch(`move ${component.id}`, component);
    this.active = {
      start: { ...component },
      current: { ...component },
      lastEmitUs: nowUs - FRAME_BUDGET_60FPS_US,
      metrics: { totalMoves: 0, hudFramesEmitted: 0, lastFrameUs: nowUs },
    };
    return { ok: true };
  }

  pointerMove(dxNm: bigint, dyNm: bigint, nowUs: number): { current: DraggableComponent; emitHud: boolean } {
    if (this.active === null) {
      throw new Error('NO_ACTIVE_DRAG');
    }
    const next: DraggableComponent = {
      ...this.active.start,
      xNm: this.active.start.xNm + dxNm,
      yNm: this.active.start.yNm + dyNm,
    };
    this.active.current = next;
    this.active.metrics.totalMoves += 1;
    this.undo.recordInBatch(next);
    const emitHud = nowUs - this.active.lastEmitUs >= FRAME_BUDGET_60FPS_US;
    if (emitHud) {
      this.active.lastEmitUs = nowUs;
      this.active.metrics.hudFramesEmitted += 1;
      this.active.metrics.lastFrameUs = nowUs;
    }
    return { current: next, emitHud };
  }

  pointerUp(): { committed: DraggableComponent | null; metrics: DragFrameMetrics } {
    if (this.active === null) {
      throw new Error('NO_ACTIVE_DRAG');
    }
    const metrics = { ...this.active.metrics };
    const entry = this.undo.commitBatch();
    this.active = null;
    return { committed: entry ? entry.after : null, metrics };
  }

  cancel(): DraggableComponent {
    if (this.active === null) {
      throw new Error('NO_ACTIVE_DRAG');
    }
    const restored = this.undo.abortBatch();
    this.active = null;
    return restored;
  }

  isDragging(): boolean {
    return this.active !== null;
  }
}
