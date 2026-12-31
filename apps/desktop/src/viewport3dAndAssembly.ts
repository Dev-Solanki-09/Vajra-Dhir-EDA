/**
 * Pure TypeScript Viewport3D Lifecycle, 2D<->3D<->Gerber Parity, Rigid-Flex Fold,
 * 4-Domain PR Diff, SystemAssembly DAG Layout, Variants/Geo-Reannotate & Pinmap Swap (S6.03).
 *
 * Geometry Invariants:
 * - Planar coordinates are exact signed `bigint` nanometers (1 mm = 1_000_000n nm).
 * - Angles are signed integer millidegrees normalized to [0, 360_000) (or fold [0, 180_000]).
 * - Zero unsafe DOM sinks, dynamic code execution, or non-crypto PRNG.
 */

import { type PointNm, normalizeMdeg } from './hudGhosts.ts';

// ---------------------------------------------------------------------------
// 1. Viewport3D Single-Renderer Cap & Unmodified occt-import-js 60 s Idle Kill
// ---------------------------------------------------------------------------

export const OCCT_IDLE_TIMEOUT_MS = 60_000;

export interface Viewport3DState {
  tier: 'ULTRA_LIGHT' | 'LIGHT' | 'STANDARD' | 'HEAVY_LAB';
  webglRendererActive: boolean;
  webglContextCount: number;
  maxAllowedWebglContexts: 0 | 1;
  occtWorkerAlive: boolean;
  occtLastUsedMs: number | null;
  occtDisposals: number;
  stepModelsLoaded: number;
}

export function validateStepHeader(bytes: Uint8Array): boolean {
  const headLen = Math.min(bytes.byteLength, 64);
  const head = new TextDecoder('ascii', { fatal: false }).decode(bytes.subarray(0, headLen)).trimStart();
  return head.startsWith('ISO-10303-21;');
}

export class Viewport3DController {
  private readonly state: Viewport3DState;
  private readonly maxAllowed: 0 | 1;

  constructor(tier: Viewport3DState['tier']) {
    this.maxAllowed = tier === 'ULTRA_LIGHT' ? 0 : 1;
    this.state = {
      tier,
      webglRendererActive: false,
      webglContextCount: 0,
      maxAllowedWebglContexts: this.maxAllowed,
      occtWorkerAlive: false,
      occtLastUsedMs: null,
      occtDisposals: 0,
      stepModelsLoaded: 0,
    };
  }

  acquireWebglRenderer(): { ok: true } | { ok: false; errorCode: 'ULTRA_LIGHT_WEBGL_DISABLED' | 'WEBGL_CONTEXT_CAP_REACHED' } {
    if (this.maxAllowed === 0) {
      return { ok: false, errorCode: 'ULTRA_LIGHT_WEBGL_DISABLED' };
    }
    if (this.state.webglContextCount >= this.maxAllowed) {
      return { ok: false, errorCode: 'WEBGL_CONTEXT_CAP_REACHED' };
    }
    this.state.webglRendererActive = true;
    this.state.webglContextCount = 1;
    return { ok: true };
  }

  releaseWebglRenderer(): void {
    this.state.webglRendererActive = false;
    this.state.webglContextCount = 0;
  }

  /** Load STEP via lazy dynamic occt-import-js worker (strict header validation). */
  loadStepBytes(bytes: Uint8Array, nowMs: number): { ok: true; workerSpawned: boolean } | { ok: false; errorCode: 'ULTRA_LIGHT_WEBGL_DISABLED' | 'INVALID_SCHEMA' } {
    if (this.maxAllowed === 0) {
      return { ok: false, errorCode: 'ULTRA_LIGHT_WEBGL_DISABLED' };
    }
    if (!validateStepHeader(bytes)) {
      return { ok: false, errorCode: 'INVALID_SCHEMA' };
    }
    const workerSpawned = !this.state.occtWorkerAlive;
    this.state.occtWorkerAlive = true;
    this.state.occtLastUsedMs = nowMs;
    this.state.stepModelsLoaded += 1;
    return { ok: true, workerSpawned };
  }

  /** Enforce 60 s idle worker termination to reclaim WASM heap RAM. */
  tickIdle(nowMs: number): boolean {
    if (!this.state.occtWorkerAlive || this.state.occtLastUsedMs === null) {
      return false;
    }
    if (nowMs - this.state.occtLastUsedMs >= OCCT_IDLE_TIMEOUT_MS) {
      this.state.occtWorkerAlive = false;
      this.state.occtLastUsedMs = null;
      this.state.occtDisposals += 1;
      return true;
    }
    return false;
  }

  getState(): Readonly<Viewport3DState> {
    return { ...this.state };
  }
}

// ---------------------------------------------------------------------------
// 2. Exact Integer-nm 2D <-> 3D <-> Gerber Coordinate Parity (0.000 mm)
// ---------------------------------------------------------------------------

export interface Point3dNm {
  readonly xNm: bigint;
  readonly yNm: bigint;
  readonly zNm: bigint;
}

/** KiCad 2D (X right, Y down) -> right-handed 3D (X right, Y up, Z layer height). */
export function projectBoard2dTo3dNm(pt: PointNm, layerZNm: bigint): Point3dNm {
  return { xNm: pt.xNm, yNm: -pt.yNm, zNm: layerZNm };
}

/** Invert 3D point back to 2D board coordinate frame (exact integer negation). */
export function unprojectBoard3dTo2dNm(pt: Point3dNm): PointNm {
  return { xNm: pt.xNm, yNm: -pt.yNm };
}

export interface NamedCoord2d {
  readonly id: string;
  readonly xNm: bigint;
  readonly yNm: bigint;
}

export interface CoordParityReport {
  readonly ok: boolean;
  readonly checkedCount: number;
  readonly maxErrorNm: bigint;
  readonly mismatches: Array<{ id: string; deltaXNm: bigint; deltaYNm: bigint; domain: '2d_3d' | '2d_gerber' }>;
}

function absBig(v: bigint): bigint {
  return v < 0n ? -v : v;
}

/** Verify exact 2D <-> 3D <-> Gerber coordinate parity (default tolerance = 0 nm). */
export function verifyCoordParity2d3dGerber(
  cad2d: ReadonlyArray<NamedCoord2d>,
  mesh3d: ReadonlyArray<{ id: string; point: Point3dNm }>,
  gerber2d: ReadonlyArray<NamedCoord2d>,
  toleranceNm = 0n,
): CoordParityReport {
  if (toleranceNm < 0n) {
    throw new Error('INVALID_SCHEMA: toleranceNm must be >= 0');
  }
  const map3d = new Map(mesh3d.map((m) => [m.id, unprojectBoard3dTo2dNm(m.point)]));
  const mapGbr = new Map(gerber2d.map((g) => [g.id, { xNm: g.xNm, yNm: g.yNm }]));
  const mismatches: CoordParityReport['mismatches'] = [];
  let maxErrorNm = 0n;

  for (const c of cad2d) {
    const p3 = map3d.get(c.id);
    if (!p3) {
      mismatches.push({ id: c.id, deltaXNm: -1n, deltaYNm: -1n, domain: '2d_3d' });
      continue;
    }
    const dx3 = absBig(c.xNm - p3.xNm);
    const dy3 = absBig(c.yNm - p3.yNm);
    const err3 = dx3 > dy3 ? dx3 : dy3;
    if (err3 > maxErrorNm) maxErrorNm = err3;
    if (dx3 > toleranceNm || dy3 > toleranceNm) {
      mismatches.push({ id: c.id, deltaXNm: dx3, deltaYNm: dy3, domain: '2d_3d' });
    }

    const pg = mapGbr.get(c.id);
    if (!pg) {
      mismatches.push({ id: c.id, deltaXNm: -1n, deltaYNm: -1n, domain: '2d_gerber' });
      continue;
    }
    const dxg = absBig(c.xNm - pg.xNm);
    const dyg = absBig(c.yNm - pg.yNm);
    const errg = dxg > dyg ? dxg : dyg;
    if (errg > maxErrorNm) maxErrorNm = errg;
    if (dxg > toleranceNm || dyg > toleranceNm) {
      mismatches.push({ id: c.id, deltaXNm: dxg, deltaYNm: dyg, domain: '2d_gerber' });
    }
  }

  return {
    ok: mismatches.length === 0 && cad2d.length > 0,
    checkedCount: cad2d.length,
    maxErrorNm,
    mismatches,
  };
}

// ---------------------------------------------------------------------------
// 3. Rigid-Flex 3D Fold Kinematics + IPC-2223 Bend Radius Check
// ---------------------------------------------------------------------------

export type FlexMode = 'StaticSingleLayer' | 'StaticMultiLayer' | 'Dynamic';

export interface RigidFlexFoldResult {
  foldAngleMdeg: number;
  tipXNm: bigint;
  tipZNm: bigint;
  minAllowedRadiusNm: bigint;
  ipc2223Ok: boolean;
  violation: string | null;
}

export function evaluateRigidFlexFold(
  hingeXNm: bigint,
  flexArmLengthNm: bigint,
  flexThicknessNm: bigint,
  bendRadiusNm: bigint,
  foldAngleMdeg: number,
  mode: FlexMode,
): RigidFlexFoldResult {
  if (flexArmLengthNm <= 0n || flexThicknessNm <= 0n || bendRadiusNm <= 0n) {
    throw new Error('INVALID_SCHEMA: flex dimensions must be positive');
  }
  if (!Number.isInteger(foldAngleMdeg) || foldAngleMdeg < 0 || foldAngleMdeg > 180_000) {
    throw new Error(`INVALID_SCHEMA: foldAngleMdeg must be in [0, 180000] (got ${foldAngleMdeg})`);
  }
  const mult = mode === 'StaticSingleLayer' ? 10n : mode === 'StaticMultiLayer' ? 12n : 20n;
  const minAllowedRadiusNm = flexThicknessNm * mult;
  const ipc2223Ok = foldAngleMdeg === 0 || bendRadiusNm >= minAllowedRadiusNm;

  const rad = (foldAngleMdeg / 1000) * (Math.PI / 180);
  const arm = Number(flexArmLengthNm);
  const dx = BigInt(Math.round(arm * Math.cos(rad)));
  const dz = BigInt(Math.round(arm * Math.sin(rad)));

  return {
    foldAngleMdeg,
    tipXNm: hingeXNm + dx,
    tipZNm: dz,
    minAllowedRadiusNm,
    ipc2223Ok,
    violation: ipc2223Ok
      ? null
      : `FLEX_BEND_VIOLATION: radius ${bendRadiusNm} nm < IPC-2223 minimum ${minAllowedRadiusNm} nm (${mult}x)`,
  };
}

// ---------------------------------------------------------------------------
// 4. 4-Domain Visual PR Diff (Schematic, PCB, BOM, Gerber)
// ---------------------------------------------------------------------------

export interface BoardSnapshot4D {
  schematicNets: ReadonlyMap<string, ReadonlyArray<string>>;
  pcbParts: ReadonlyMap<string, { xNm: bigint; yNm: bigint; side: 'F' | 'B'; locked: boolean; tombstoned?: boolean }>;
  pcbTrackLengthByNetNm: ReadonlyMap<string, bigint>;
  bomByRefdes: ReadonlyMap<string, { mpn: string; qty: number; unitCostMicroUsd: number; dni?: boolean }>;
  gerberLayers: ReadonlyMap<string, { primitives: number; bboxWidthNm: bigint; bboxHeightNm: bigint }>;
}

export interface FourDomainDiffReport {
  schematicChangedNets: string[];
  pcbMovedOrFlipped: Array<{ refdes: string; kind: 'added' | 'removed' | 'moved' | 'side_changed'; lockedViolation: boolean }>;
  pcbTrackDeltaNmByNet: Array<{ net: string; deltaNm: bigint }>;
  bomChanges: Array<{ refdes: string; kind: 'added' | 'removed' | 'modified' }>;
  bomTotalDeltaMicroUsd: number;
  gerberChanges: Array<{ layer: string; primitiveDelta: number; widthDeltaNm: bigint; heightDeltaNm: bigint }>;
  hasAnyChange: boolean;
  hasLockedViolation: boolean;
}

export function computeFourDomainPrDiff(base: BoardSnapshot4D, head: BoardSnapshot4D): FourDomainDiffReport {
  // 1. Schematic
  const schNets = new Set([...base.schematicNets.keys(), ...head.schematicNets.keys()]);
  const schematicChangedNets: string[] = [];
  for (const net of [...schNets].sort()) {
    const a = [...(base.schematicNets.get(net) ?? [])].sort().join(',');
    const b = [...(head.schematicNets.get(net) ?? [])].sort().join(',');
    if (a !== b) schematicChangedNets.push(net);
  }

  // 2. PCB parts (skipping tombstoned entities) & exact BigInt track length delta
  const allRefs = new Set([...base.pcbParts.keys(), ...head.pcbParts.keys()]);
  const pcbMovedOrFlipped: FourDomainDiffReport['pcbMovedOrFlipped'] = [];
  let hasLockedViolation = false;
  for (const ref of [...allRefs].sort()) {
    const a = base.pcbParts.get(ref);
    const b = head.pcbParts.get(ref);
    const aAlive = a && !a.tombstoned;
    const bAlive = b && !b.tombstoned;
    if (!aAlive && bAlive) {
      pcbMovedOrFlipped.push({ refdes: ref, kind: 'added', lockedViolation: false });
    } else if (aAlive && !bAlive) {
      const lv = a.locked;
      if (lv) hasLockedViolation = true;
      pcbMovedOrFlipped.push({ refdes: ref, kind: 'removed', lockedViolation: lv });
    } else if (aAlive && bAlive) {
      const moved = a.xNm !== b.xNm || a.yNm !== b.yNm;
      const sideChanged = a.side !== b.side;
      if (moved || sideChanged) {
        const lv = a.locked;
        if (lv) hasLockedViolation = true;
        pcbMovedOrFlipped.push({
          refdes: ref,
          kind: sideChanged ? 'side_changed' : 'moved',
          lockedViolation: lv,
        });
      }
    }
  }

  const allTrackNets = new Set([...base.pcbTrackLengthByNetNm.keys(), ...head.pcbTrackLengthByNetNm.keys()]);
  const pcbTrackDeltaNmByNet: FourDomainDiffReport['pcbTrackDeltaNmByNet'] = [];
  for (const net of [...allTrackNets].sort()) {
    const delta = (head.pcbTrackLengthByNetNm.get(net) ?? 0n) - (base.pcbTrackLengthByNetNm.get(net) ?? 0n);
    if (delta !== 0n) pcbTrackDeltaNmByNet.push({ net, deltaNm: delta });
  }

  // 3. BOM
  const allBom = new Set([...base.bomByRefdes.keys(), ...head.bomByRefdes.keys()]);
  const bomChanges: FourDomainDiffReport['bomChanges'] = [];
  let bomBaseCost = 0;
  let bomHeadCost = 0;
  for (const ref of [...allBom].sort()) {
    const a = base.bomByRefdes.get(ref);
    const b = head.bomByRefdes.get(ref);
    if (a && !a.dni) bomBaseCost += a.qty * a.unitCostMicroUsd;
    if (b && !b.dni) bomHeadCost += b.qty * b.unitCostMicroUsd;
    if (!a && b) bomChanges.push({ refdes: ref, kind: 'added' });
    else if (a && !b) bomChanges.push({ refdes: ref, kind: 'removed' });
    else if (a && b && (a.mpn !== b.mpn || a.qty !== b.qty || a.unitCostMicroUsd !== b.unitCostMicroUsd || Boolean(a.dni) !== Boolean(b.dni))) {
      bomChanges.push({ refdes: ref, kind: 'modified' });
    }
  }

  // 4. Gerber
  const allLayers = new Set([...base.gerberLayers.keys(), ...head.gerberLayers.keys()]);
  const gerberChanges: FourDomainDiffReport['gerberChanges'] = [];
  for (const layer of [...allLayers].sort()) {
    const a = base.gerberLayers.get(layer) ?? { primitives: 0, bboxWidthNm: 0n, bboxHeightNm: 0n };
    const b = head.gerberLayers.get(layer) ?? { primitives: 0, bboxWidthNm: 0n, bboxHeightNm: 0n };
    const pDelta = b.primitives - a.primitives;
    const wDelta = b.bboxWidthNm - a.bboxWidthNm;
    const hDelta = b.bboxHeightNm - a.bboxHeightNm;
    if (pDelta !== 0 || wDelta !== 0n || hDelta !== 0n) {
      gerberChanges.push({ layer, primitiveDelta: pDelta, widthDeltaNm: wDelta, heightDeltaNm: hDelta });
    }
  }

  const hasAnyChange =
    schematicChangedNets.length > 0 ||
    pcbMovedOrFlipped.length > 0 ||
    pcbTrackDeltaNmByNet.length > 0 ||
    bomChanges.length > 0 ||
    gerberChanges.length > 0;

  return {
    schematicChangedNets,
    pcbMovedOrFlipped,
    pcbTrackDeltaNmByNet,
    bomChanges,
    bomTotalDeltaMicroUsd: bomHeadCost - bomBaseCost,
    gerberChanges,
    hasAnyChange,
    hasLockedViolation,
  };
}

// ---------------------------------------------------------------------------
// 5. SystemAssembly DAG Layered Layout (Sugiyama-style) & Rail Checks
// ---------------------------------------------------------------------------

export interface AssemblyNode {
  id: string;
  label: string;
  railOutMv?: number;
  railInMv?: number;
}

export interface AssemblyEdge {
  from: string;
  to: string;
  kind: 'power' | 'signal' | 'bus' | 'thermal';
}

export interface LayoutNodePos {
  id: string;
  layer: number;
  order: number;
  xPx: number;
  yPx: number;
}

export function layoutSystemAssemblyDag(
  nodes: ReadonlyArray<AssemblyNode>,
  edges: ReadonlyArray<AssemblyEdge>,
  xGapPx = 200,
  yGapPx = 96,
): { positions: LayoutNodePos[]; railMismatches: string[] } {
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const indeg = new Map<string, number>();
  const adj = new Map<string, string[]>();
  const rev = new Map<string, string[]>();

  for (const n of nodes) {
    indeg.set(n.id, 0);
    adj.set(n.id, []);
    rev.set(n.id, []);
  }
  for (const e of edges) {
    if (!nodeMap.has(e.from) || !nodeMap.has(e.to)) {
      throw new Error(`INVALID_SCHEMA: edge references unknown node (${e.from} -> ${e.to})`);
    }
    adj.get(e.from)?.push(e.to);
    rev.get(e.to)?.push(e.from);
    indeg.set(e.to, (indeg.get(e.to) ?? 0) + 1);
  }

  // Kahn topological sort (detects cycles strictly — zero infinite loops)
  const queue: string[] = [...nodes.map((n) => n.id).filter((id) => (indeg.get(id) ?? 0) === 0)].sort();
  const topo: string[] = [];
  const layerByNode = new Map<string, number>();
  for (const id of queue) layerByNode.set(id, 0);

  while (queue.length > 0) {
    const cur = queue.shift() as string;
    topo.push(cur);
    const curLayer = layerByNode.get(cur) ?? 0;
    for (const nxt of adj.get(cur) ?? []) {
      const cand = curLayer + 1;
      if (cand > (layerByNode.get(nxt) ?? 0)) layerByNode.set(nxt, cand);
      const d = (indeg.get(nxt) ?? 0) - 1;
      indeg.set(nxt, d);
      if (d === 0) queue.push(nxt);
    }
  }
  if (topo.length !== nodes.length) {
    throw new Error('CYCLE_DETECTED: SystemAssembly graph contains a cycle');
  }

  // Group into layers & sort by predecessor barycenter
  const maxLayer = Math.max(0, ...layerByNode.values());
  const layers: string[][] = Array.from({ length: maxLayer + 1 }, () => []);
  for (const id of topo) layers[layerByNode.get(id) ?? 0].push(id);

  const orderIndex = new Map<string, number>();
  for (let l = 0; l <= maxLayer; l += 1) {
    if (l > 0) {
      layers[l].sort((a, b) => {
        const avg = (nid: string): number => {
          const preds = rev.get(nid) ?? [];
          if (preds.length === 0) return 0;
          return preds.reduce((s, p) => s + (orderIndex.get(p) ?? 0), 0) / preds.length;
        };
        const diff = avg(a) - avg(b);
        return diff !== 0 ? diff : a.localeCompare(b);
      });
    } else {
      layers[l].sort();
    }
    layers[l].forEach((id, idx) => orderIndex.set(id, idx));
  }

  const positions: LayoutNodePos[] = [];
  for (let l = 0; l <= maxLayer; l += 1) {
    layers[l].forEach((id, idx) => {
      positions.push({ id, layer: l, order: idx, xPx: l * xGapPx, yPx: idx * yGapPx });
    });
  }

  const railMismatches: string[] = [];
  for (const e of edges) {
    if (e.kind !== 'power') continue;
    const src = nodeMap.get(e.from);
    const dst = nodeMap.get(e.to);
    if (src?.railOutMv !== undefined && dst?.railInMv !== undefined && src.railOutMv !== dst.railInMv) {
      railMismatches.push(`RAIL_MISMATCH: ${e.from}(${src.railOutMv}mV) -> ${e.to}(${dst.railInMv}mV)`);
    }
  }

  return { positions, railMismatches };
}

// ---------------------------------------------------------------------------
// 6. Variants, Jumpers & Geographic Re-Annotation (Human Lock Safe)
// ---------------------------------------------------------------------------

export interface VariantPart {
  refdes: string;
  prefix: string;
  mpn: string;
  xNm: bigint;
  yNm: bigint;
  rotationMdeg: number;
  locked: boolean;
  overrides?: Record<string, { mpn?: string; dni?: boolean }>;
  isJumper?: boolean;
  jumperClosed?: boolean;
}

export function resolveVariantBom(
  parts: ReadonlyArray<VariantPart>,
  variantName: string,
): Array<{ refdes: string; mpn: string; dni: boolean; rotationMdeg: number }> {
  return parts.map((p) => {
    const ov = p.overrides?.[variantName];
    const dni = p.isJumper ? !p.jumperClosed : Boolean(ov?.dni);
    return {
      refdes: p.refdes,
      mpn: ov?.mpn ?? p.mpn,
      dni,
      rotationMdeg: normalizeMdeg(p.rotationMdeg),
    };
  });
}

/** Deterministic top-to-bottom, left-to-right re-annotation preserving human-locked refdes. */
export function geographicReannotate(parts: ReadonlyArray<VariantPart>): Map<string, string> {
  const mapping = new Map<string, string>();
  const used = new Set<string>();
  const unlockedByPrefix = new Map<string, VariantPart[]>();

  for (const p of parts) {
    if (p.locked) {
      mapping.set(p.refdes, p.refdes);
      used.add(p.refdes);
    } else {
      const list = unlockedByPrefix.get(p.prefix) ?? [];
      list.push(p);
      unlockedByPrefix.set(p.prefix, list);
    }
  }

  for (const [prefix, list] of [...unlockedByPrefix.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
    list.sort((a, b) => {
      if (a.yNm !== b.yNm) return a.yNm < b.yNm ? -1 : 1;
      if (a.xNm !== b.xNm) return a.xNm < b.xNm ? -1 : 1;
      return a.refdes.localeCompare(b.refdes);
    });
    let num = 1;
    for (const p of list) {
      let cand = `${prefix}${num}`;
      while (used.has(cand)) {
        num += 1;
        cand = `${prefix}${num}`;
      }
      mapping.set(p.refdes, cand);
      used.add(cand);
      num += 1;
    }
  }
  return mapping;
}

// ---------------------------------------------------------------------------
// 7. Unidirectional `pinmap.json` Swap Validator
// ---------------------------------------------------------------------------

export interface PinmapEntry {
  pin: string;
  signal: string;
  bank: string;
  isPower: boolean;
  locked: boolean;
}

export function proposePinSwap(
  entries: ReadonlyArray<PinmapEntry>,
  pinA: string,
  pinB: string,
): { ok: true; updated: PinmapEntry[] } | { ok: false; errorCode: 'PIN_SWAP_FORBIDDEN' | 'KERNEL_LOCK_VIOLATION'; reason: string } {
  const a = entries.find((e) => e.pin === pinA);
  const b = entries.find((e) => e.pin === pinB);
  if (!a || !b) {
    return { ok: false, errorCode: 'PIN_SWAP_FORBIDDEN', reason: 'Unknown pin identifier' };
  }
  if (a.locked || b.locked) {
    return { ok: false, errorCode: 'KERNEL_LOCK_VIOLATION', reason: 'Cannot swap human-locked pin' };
  }
  if (a.isPower || b.isPower) {
    return { ok: false, errorCode: 'PIN_SWAP_FORBIDDEN', reason: 'Cannot swap power/ground pin' };
  }
  if (a.bank !== b.bank) {
    return { ok: false, errorCode: 'PIN_SWAP_FORBIDDEN', reason: `Cross-bank swap forbidden (${a.bank} vs ${b.bank})` };
  }
  const updated = entries.map((e) => {
    if (e.pin === pinA) return { ...e, signal: b.signal };
    if (e.pin === pinB) return { ...e, signal: a.signal };
    return { ...e };
  });
  return { ok: true, updated };
}
