/**
 * Pure-Sugiyama Layered Orthogonal Schematic Layout (mirrors Rust `vd-cad-geom::sugiyama`).
 * Zero `elkjs` / EPL-2.0 dependency.
 */

export interface SchematicInputPin {
  id: string;
  label: string;
  side: 'WEST' | 'EAST' | 'NORTH' | 'SOUTH';
}

export interface SchematicInputNode {
  id: string;
  refdes: string;
  value: string;
  width: number;
  height: number;
  tier: 'power_up' | 'signal' | 'ground_down';
  pins: SchematicInputPin[];
}

export interface SchematicInputEdge {
  id: string;
  netName: string;
  sourceNode: string;
  sourcePin: string;
  targetNode: string;
  targetPin: string;
  colorToken: string;
}

export interface SchematicInputGraph {
  id: string;
  sheet: string;
  nodes: SchematicInputNode[];
  edges: SchematicInputEdge[];
}

export interface LaidOutNode {
  id: string;
  refdes: string;
  value: string;
  tier: SchematicInputNode['tier'];
  x: number;
  y: number;
  width: number;
  height: number;
  pins: Array<SchematicInputPin & { x: number; y: number }>;
}

export interface LaidOutEdge {
  id: string;
  netName: string;
  colorToken: string;
  points: Array<[number, number]>;
}

export interface LaidOutSchematic {
  width: number;
  height: number;
  nodes: LaidOutNode[];
  edges: LaidOutEdge[];
  algorithm: string;
}

export const BUCK_PD_SCHEMATIC_INPUT: SchematicInputGraph = {
  id: 'buck-pd-root',
  sheet: 'root',
  nodes: [
    {
      id: 'U1',
      refdes: 'U1',
      value: 'CH224K USB-PD Sink',
      width: 160,
      height: 88,
      tier: 'signal',
      pins: [
        { id: 'U1.CC1', label: 'CC1', side: 'WEST' },
        { id: 'U1.VBUS', label: 'VBUS', side: 'EAST' },
        { id: 'U1.GND', label: 'GND', side: 'SOUTH' },
      ],
    },
    {
      id: 'U2',
      refdes: 'U2',
      value: 'TPS54302 Buck 3A',
      width: 176,
      height: 104,
      tier: 'signal',
      pins: [
        { id: 'U2.VIN', label: 'VIN', side: 'WEST' },
        { id: 'U2.SW', label: 'SW', side: 'EAST' },
        { id: 'U2.GND', label: 'GND', side: 'SOUTH' },
      ],
    },
    {
      id: 'L1',
      refdes: 'L1',
      value: '4.7uH SWPA4020',
      width: 120,
      height: 64,
      tier: 'power_up',
      pins: [
        { id: 'L1.1', label: '1', side: 'WEST' },
        { id: 'L1.2', label: '2', side: 'EAST' },
      ],
    },
    {
      id: 'C1',
      refdes: 'C1',
      value: '22uF X7R Output',
      width: 128,
      height: 64,
      tier: 'ground_down',
      pins: [
        { id: 'C1.1', label: '+3V3', side: 'WEST' },
        { id: 'C1.2', label: 'GND', side: 'SOUTH' },
      ],
    },
  ],
  edges: [
    {
      id: 'e-vbus',
      netName: 'VBUS_12V',
      sourceNode: 'U1',
      sourcePin: 'U1.VBUS',
      targetNode: 'U2',
      targetPin: 'U2.VIN',
      colorToken: 'var(--vd-layer-f-cu)',
    },
    {
      id: 'e-sw',
      netName: 'SW_NODE',
      sourceNode: 'U2',
      sourcePin: 'U2.SW',
      targetNode: 'L1',
      targetPin: 'L1.1',
      colorToken: 'var(--vd-human-lock)',
    },
    {
      id: 'e-3v3',
      netName: '+3V3_OUT',
      sourceNode: 'L1',
      sourcePin: 'L1.2',
      targetNode: 'C1',
      targetPin: 'C1.1',
      colorToken: 'var(--vd-pass)',
    },
  ],
};

export interface SugiyamaNodeInput {
  id: string;
  width: number;
  height: number;
  tier?: 'power_up' | 'signal' | 'ground_down';
}

export interface SugiyamaEdgeInput {
  id: string;
  source: string;
  target: string;
}

/** Deterministic pure-Sugiyama layered layout matching `vd-cad-geom::sugiyama`. */
export function computeSugiyamaPositions(
  nodes: SugiyamaNodeInput[],
  edges: SugiyamaEdgeInput[],
  colGap = 80,
  rowGap = 48
): { width: number; height: number; positions: Record<string, { x: number; y: number; layer: number }> } {
  if (nodes.length === 0) {
    return { width: 640, height: 340, positions: {} };
  }
  const idxMap = new Map(nodes.map((n, i) => [n.id, i]));
  const n = nodes.length;
  const adj: number[][] = Array.from({ length: n }, () => []);
  const revAdj: number[][] = Array.from({ length: n }, () => []);
  const inDeg = new Array<number>(n).fill(0);
  for (const e of edges) {
    const u = idxMap.get(e.source);
    const v = idxMap.get(e.target);
    if (u !== undefined && v !== undefined && u !== v) {
      adj[u].push(v);
      revAdj[v].push(u);
      inDeg[v] += 1;
    }
  }
  const rank = new Array<number>(n).fill(0);
  const visited = new Array<boolean>(n).fill(false);
  const queue: number[] = [];
  for (let i = 0; i < n; i++) if (inDeg[i] === 0) queue.push(i);
  let cursor = 0;
  let processed = 0;
  while (processed < n) {
    if (cursor >= queue.length) {
      const next = visited.findIndex((v) => !v);
      if (next < 0) break;
      queue.push(next);
    }
    const u = queue[cursor++];
    if (visited[u]) continue;
    visited[u] = true;
    processed += 1;
    for (const v of adj[u]) {
      if (!visited[v]) {
        rank[v] = Math.max(rank[v], rank[u] + 1);
        inDeg[v] = Math.max(0, inDeg[v] - 1);
        if (inDeg[v] === 0) queue.push(v);
      }
    }
  }
  const layers = new Map<number, number[]>();
  for (let i = 0; i < n; i++) {
    const arr = layers.get(rank[i]) ?? [];
    arr.push(i);
    layers.set(rank[i], arr);
  }
  const sortedRanks = Array.from(layers.keys()).sort((a, b) => a - b);
  for (let pass = 0; pass < 4; pass++) {
    for (let rIdx = 1; rIdx < sortedRanks.length; rIdx++) {
      const prevLayer = layers.get(sortedRanks[rIdx - 1]) ?? [];
      const prevPos = new Map(prevLayer.map((id, pos) => [id, pos]));
      const cur = layers.get(sortedRanks[rIdx]) ?? [];
      cur.sort((a, b) => {
        const ba = avgPos(revAdj[a], prevPos);
        const bb = avgPos(revAdj[b], prevPos);
        return ba !== bb ? ba - bb : a - b;
      });
    }
  }
  const tierOrd = { power_up: 0, signal: 1, ground_down: 2 };
  const positions: Record<string, { x: number; y: number; layer: number }> = {};
  let curX = 32;
  let maxH = 340;
  for (const r of sortedRanks) {
    const order = [...(layers.get(r) ?? [])].sort(
      (a, b) => tierOrd[nodes[a].tier ?? 'signal'] - tierOrd[nodes[b].tier ?? 'signal']
    );
    let maxW = 120;
    let curY = 32;
    for (const idx of order) {
      const node = nodes[idx];
      maxW = Math.max(maxW, node.width);
      positions[node.id] = { x: curX, y: curY, layer: r };
      curY += node.height + rowGap;
    }
    maxH = Math.max(maxH, curY + 32);
    curX += maxW + colGap;
  }
  return { width: Math.max(640, curX), height: maxH, positions };
}

function avgPos(neighbors: number[], pos: Map<number, number>): number {
  let sum = 0;
  let cnt = 0;
  for (const n of neighbors) {
    const p = pos.get(n);
    if (p !== undefined) {
      sum += p;
      cnt += 1;
    }
  }
  return cnt === 0 ? 0 : sum / cnt;
}

export async function runElkSchematicLayout(input: SchematicInputGraph): Promise<LaidOutSchematic> {
  const { width, height, positions } = computeSugiyamaPositions(
    input.nodes.map((n) => ({ id: n.id, width: n.width, height: n.height, tier: n.tier })),
    input.edges.map((e) => ({ id: e.id, source: e.sourceNode, target: e.targetNode })),
    64,
    48
  );

  const nodes: LaidOutNode[] = input.nodes.map((meta) => {
    const pos = positions[meta.id] ?? { x: 32, y: 32, layer: 0 };
    const x = Math.round(pos.x);
    const y = Math.round(pos.y);
    const sideOffsets = { WEST: 0, EAST: 0, NORTH: 0, SOUTH: 0 };
    const pins = meta.pins.map((pin) => {
      const idx = sideOffsets[pin.side]++;
      if (pin.side === 'WEST') return { ...pin, x, y: Math.round(y + 24 + idx * 18) };
      if (pin.side === 'EAST') return { ...pin, x: Math.round(x + meta.width), y: Math.round(y + 24 + idx * 18) };
      if (pin.side === 'NORTH') return { ...pin, x: Math.round(x + 28 + idx * 24), y };
      return { ...pin, x: Math.round(x + 28 + idx * 24), y: Math.round(y + meta.height) };
    });
    return {
      id: meta.id,
      refdes: meta.refdes,
      value: meta.value,
      tier: meta.tier,
      x,
      y,
      width: meta.width,
      height: meta.height,
      pins,
    };
  });

  const pinPos = new Map<string, { x: number; y: number }>();
  for (const n of nodes) for (const p of n.pins) pinPos.set(p.id, { x: p.x, y: p.y });

  const edges: LaidOutEdge[] = input.edges.map((meta, ei) => {
    const s = pinPos.get(meta.sourcePin) ?? { x: 0, y: 0 };
    const t = pinPos.get(meta.targetPin) ?? { x: 100, y: 100 };
    const midX = Math.round((s.x + t.x) / 2 + ((ei % 5) - 2) * 6);
    const points: Array<[number, number]> =
      s.y === t.y
        ? [[s.x, s.y], [t.x, t.y]]
        : [[s.x, s.y], [midX, s.y], [midX, t.y], [t.x, t.y]];
    return {
      id: meta.id,
      netName: meta.netName,
      colorToken: meta.colorToken,
      points,
    };
  });

  return {
    width,
    height,
    nodes,
    edges,
    algorithm: 'vd-rust-sugiyama-v1',
  };
}
