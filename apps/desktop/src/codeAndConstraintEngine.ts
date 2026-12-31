/**
 * Pure TypeScript Offline Monaco LRU-8 Tab Cache, xterm.js PTY Session Manager,
 * and <16 ms Indexed Constraint Manager (S6.02.c).
 *
 * Zero unsafe DOM sinks, dynamic code execution, or non-crypto PRNG.
 */

// ---------------------------------------------------------------------------
// 1. Offline Monaco Model LRU Cache (maxModels = 8)
// ---------------------------------------------------------------------------

export interface MonacoViewState {
  line: number;
  column: number;
  scrollTopPx: number;
}

export interface MonacoModelEntry {
  uri: string;
  language: string;
  content: string;
  byteLength: number;
  dirty: boolean;
  lastAccessSeq: number;
  viewState: MonacoViewState;
}

export interface EvictionResult {
  evictedUri: string | null;
  blockedDirtyUris: string[];
}

export class MonacoTabLruCache {
  private readonly maxModels: number;
  private readonly models = new Map<string, MonacoModelEntry>();
  private readonly archivedViewStates = new Map<string, MonacoViewState>();
  private seq = 0;

  constructor(maxModels = 8) {
    if (!Number.isInteger(maxModels) || maxModels < 1) {
      throw new Error('INVALID_SCHEMA: maxModels must be a positive integer');
    }
    this.maxModels = maxModels;
  }

  private byteSize(text: string): number {
    return new TextEncoder().encode(text).byteLength;
  }

  open(uri: string, language: string, content: string): { entry: MonacoModelEntry; eviction: EvictionResult } {
    if (!uri.trim()) {
      throw new Error('INVALID_SCHEMA: uri must be non-empty');
    }
    this.seq += 1;
    const existing = this.models.get(uri);
    if (existing) {
      existing.lastAccessSeq = this.seq;
      return { entry: existing, eviction: { evictedUri: null, blockedDirtyUris: [] } };
    }

    const eviction: EvictionResult = { evictedUri: null, blockedDirtyUris: [] };
    if (this.models.size >= this.maxModels) {
      const sorted = [...this.models.values()].sort((a, b) => a.lastAccessSeq - b.lastAccessSeq);
      const victim = sorted.find((m) => !m.dirty);
      if (!victim) {
        eviction.blockedDirtyUris = sorted.map((m) => m.uri);
        throw new Error('DIRTY_BUFFER_EVICTION_BLOCKED: all open Monaco models have unsaved edits');
      }
      this.archivedViewStates.set(victim.uri, { ...victim.viewState });
      this.models.delete(victim.uri);
      eviction.evictedUri = victim.uri;
    }

    const restoredView = this.archivedViewStates.get(uri) ?? { line: 1, column: 1, scrollTopPx: 0 };
    const entry: MonacoModelEntry = {
      uri,
      language,
      content,
      byteLength: this.byteSize(content),
      dirty: false,
      lastAccessSeq: this.seq,
      viewState: { ...restoredView },
    };
    this.models.set(uri, entry);
    return { entry, eviction };
  }

  updateContent(uri: string, nextContent: string): MonacoModelEntry {
    const entry = this.models.get(uri);
    if (!entry) {
      throw new Error(`MODEL_NOT_OPEN: ${uri}`);
    }
    this.seq += 1;
    entry.content = nextContent;
    entry.byteLength = this.byteSize(nextContent);
    entry.dirty = true;
    entry.lastAccessSeq = this.seq;
    return entry;
  }

  markSaved(uri: string): void {
    const entry = this.models.get(uri);
    if (!entry) {
      throw new Error(`MODEL_NOT_OPEN: ${uri}`);
    }
    entry.dirty = false;
  }

  saveViewState(uri: string, viewState: MonacoViewState): void {
    const entry = this.models.get(uri);
    if (!entry) {
      throw new Error(`MODEL_NOT_OPEN: ${uri}`);
    }
    entry.viewState = { ...viewState };
    this.archivedViewStates.set(uri, { ...viewState });
  }

  close(uri: string, force = false): boolean {
    const entry = this.models.get(uri);
    if (!entry) return false;
    if (entry.dirty && !force) {
      throw new Error(`DIRTY_BUFFER_EVICTION_BLOCKED: '${uri}' has unsaved changes`);
    }
    this.archivedViewStates.set(uri, { ...entry.viewState });
    this.models.delete(uri);
    return true;
  }

  has(uri: string): boolean {
    return this.models.has(uri);
  }

  listOpenUris(): string[] {
    return [...this.models.values()]
      .sort((a, b) => b.lastAccessSeq - a.lastAccessSeq)
      .map((m) => m.uri);
  }

  totalBytes(): number {
    let total = 0;
    for (const m of this.models.values()) total += m.byteLength;
    return total;
  }

  size(): number {
    return this.models.size;
  }
}

// ---------------------------------------------------------------------------
// 2. xterm.js + portable-pty Safe Session Manager
// ---------------------------------------------------------------------------

// Matches dangerous OSC (incl. OSC 52 clipboard hijack), DCS, APC, and PM sequences
// while keeping safe SGR color codes (\x1b[...m) intact.
// eslint-disable-next-line no-control-regex
const DANGEROUS_ESCAPE_RE = /\x1b\][\s\S]*?(?:\x07|\x1b\\)|\x1b[P_^][\s\S]*?\x1b\\/g;

export function sanitizeTerminalOutput(raw: string): string {
  return raw.replace(DANGEROUS_ESCAPE_RE, '');
}

export function validateCwdInsideWorkspace(workspaceRoot: string, requestedCwd: string): string {
  const norm = (p: string): string => p.replaceAll('\\', '/').replace(/\/+$/, '');
  const root = norm(workspaceRoot);
  const req = norm(requestedCwd);
  if (!root || !req) {
    throw new Error('SYMLINK_ESCAPE: empty workspace or cwd path');
  }
  const parts = req.split('/');
  if (parts.includes('..')) {
    throw new Error(`SYMLINK_ESCAPE: traversal segment forbidden in cwd '${requestedCwd}'`);
  }
  const isWinRoot = /^[A-Za-z]:/.test(root);
  const cmpRoot = isWinRoot ? root.toLowerCase() : root;
  const cmpReq = isWinRoot ? req.toLowerCase() : req;
  if (cmpReq !== cmpRoot && !cmpReq.startsWith(`${cmpRoot}/`)) {
    throw new Error(`SYMLINK_ESCAPE: cwd '${requestedCwd}' escapes workspace '${workspaceRoot}'`);
  }
  return req;
}

export class PtyTerminalSession {
  readonly id: string;
  readonly cwd: string;
  cols: number;
  rows: number;
  alive = true;
  private readonly maxLines: number;
  private readonly buffer: string[] = [];

  constructor(id: string, workspaceRoot: string, requestedCwd: string, cols = 120, rows = 36, maxLines = 2000) {
    if (!id.trim()) {
      throw new Error('INVALID_SCHEMA: session id required');
    }
    this.id = id;
    this.cwd = validateCwdInsideWorkspace(workspaceRoot, requestedCwd);
    this.cols = Math.max(20, Math.min(500, Math.trunc(cols)));
    this.rows = Math.max(5, Math.min(200, Math.trunc(rows)));
    this.maxLines = Math.max(10, maxLines);
  }

  writeOutput(rawChunk: string): string {
    if (!this.alive) {
      throw new Error('PTY_SESSION_CLOSED');
    }
    const clean = sanitizeTerminalOutput(rawChunk);
    const lines = clean.split(/\r?\n/);
    for (const line of lines) {
      this.buffer.push(line);
    }
    if (this.buffer.length > this.maxLines) {
      this.buffer.splice(0, this.buffer.length - this.maxLines);
    }
    return clean;
  }

  resize(cols: number, rows: number): void {
    if (!Number.isInteger(cols) || !Number.isInteger(rows) || cols < 20 || rows < 5) {
      throw new Error('INVALID_SCHEMA: invalid terminal resize dimensions');
    }
    this.cols = Math.min(500, cols);
    this.rows = Math.min(200, rows);
  }

  getLines(): string[] {
    return [...this.buffer];
  }

  kill(): void {
    this.alive = false;
  }
}

// ---------------------------------------------------------------------------
// 3. Indexed High-Speed Constraint Manager (< 16 ms for 5,000+ nets)
// ---------------------------------------------------------------------------

export interface NetClassRule {
  readonly netClass: string;
  readonly minWidthNm: bigint;
  readonly maxWidthNm: bigint;
  readonly minClearanceNm: bigint;
  readonly maxLengthNm: bigint;
  readonly maxVias: number;
  readonly maxSkewPs: number;
  readonly targetZ0Ohm: number | null;
  readonly z0TolerancePct: number;
  readonly allowedLayers: ReadonlySet<string> | null;
}

export interface NetConstraintSample {
  readonly netName: string;
  readonly netClass: string;
  readonly widthNm: bigint;
  readonly clearanceNm: bigint;
  readonly lengthNm: bigint;
  readonly viaCount: number;
  readonly skewPs: number;
  readonly measuredZ0Ohm: number | null;
  readonly layer: string;
}

export type ConstraintViolationCode =
  | 'WIDTH_BELOW_MIN'
  | 'WIDTH_ABOVE_MAX'
  | 'CLEARANCE_BELOW_MIN'
  | 'LENGTH_ABOVE_MAX'
  | 'VIA_COUNT_EXCEEDED'
  | 'SKEW_EXCEEDED'
  | 'IMPEDANCE_OUT_OF_TOL'
  | 'LAYER_FORBIDDEN';

export interface ConstraintViolation {
  readonly netName: string;
  readonly code: ConstraintViolationCode;
}

export interface ConstraintEvalReport {
  readonly evaluatedCount: number;
  readonly violationCount: number;
  readonly violationsByCode: Record<ConstraintViolationCode, number>;
  readonly elapsedMs: number;
  readonly within16msBudget: boolean;
  readonly sampleViolations: ConstraintViolation[];
}

export class ConstraintManager {
  private readonly rulesByClass = new Map<string, NetClassRule>();
  private readonly ruleOverrideByNet = new Map<string, NetClassRule>();

  registerNetClass(rule: NetClassRule): void {
    if (rule.minWidthNm <= 0n || rule.maxWidthNm < rule.minWidthNm) {
      throw new Error(`INVALID_SCHEMA: bad width bounds for class '${rule.netClass}'`);
    }
    this.rulesByClass.set(rule.netClass, rule);
  }

  registerNetOverride(netName: string, rule: NetClassRule): void {
    if (rule.minWidthNm <= 0n || rule.maxWidthNm < rule.minWidthNm) {
      throw new Error(`INVALID_SCHEMA: bad width bounds for net '${netName}'`);
    }
    this.ruleOverrideByNet.set(netName, rule);
  }

  resolveRule(netName: string, netClass: string): NetClassRule | undefined {
    return this.ruleOverrideByNet.get(netName) ?? this.rulesByClass.get(netClass);
  }

  evaluateAll(nets: ReadonlyArray<NetConstraintSample>, maxSampleViolations = 64): ConstraintEvalReport {
    const start = performance.now();
    const counts: Record<ConstraintViolationCode, number> = {
      WIDTH_BELOW_MIN: 0,
      WIDTH_ABOVE_MAX: 0,
      CLEARANCE_BELOW_MIN: 0,
      LENGTH_ABOVE_MAX: 0,
      VIA_COUNT_EXCEEDED: 0,
      SKEW_EXCEEDED: 0,
      IMPEDANCE_OUT_OF_TOL: 0,
      LAYER_FORBIDDEN: 0,
    };
    const sampleViolations: ConstraintViolation[] = [];
    let violationCount = 0;

    const record = (netName: string, code: ConstraintViolationCode): void => {
      counts[code] += 1;
      violationCount += 1;
      if (sampleViolations.length < maxSampleViolations) {
        sampleViolations.push({ netName, code });
      }
    };

    for (let i = 0; i < nets.length; i += 1) {
      const n = nets[i];
      const rule = this.ruleOverrideByNet.get(n.netName) ?? this.rulesByClass.get(n.netClass);
      if (!rule) continue;

      if (n.widthNm < rule.minWidthNm) record(n.netName, 'WIDTH_BELOW_MIN');
      if (n.widthNm > rule.maxWidthNm) record(n.netName, 'WIDTH_ABOVE_MAX');
      if (n.clearanceNm < rule.minClearanceNm) record(n.netName, 'CLEARANCE_BELOW_MIN');
      if (n.lengthNm > rule.maxLengthNm) record(n.netName, 'LENGTH_ABOVE_MAX');
      if (n.viaCount > rule.maxVias) record(n.netName, 'VIA_COUNT_EXCEEDED');
      if (Math.abs(n.skewPs) > rule.maxSkewPs) record(n.netName, 'SKEW_EXCEEDED');
      if (rule.allowedLayers !== null && !rule.allowedLayers.has(n.layer)) {
        record(n.netName, 'LAYER_FORBIDDEN');
      }
      if (rule.targetZ0Ohm !== null && n.measuredZ0Ohm !== null) {
        const tol = (rule.targetZ0Ohm * rule.z0TolerancePct) / 100;
        if (Math.abs(n.measuredZ0Ohm - rule.targetZ0Ohm) > tol) {
          record(n.netName, 'IMPEDANCE_OUT_OF_TOL');
        }
      }
    }

    const elapsedMs = performance.now() - start;
    return {
      evaluatedCount: nets.length,
      violationCount,
      violationsByCode: counts,
      elapsedMs,
      within16msBudget: elapsedMs < 16.0,
      sampleViolations,
    };
  }
}
