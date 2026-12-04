export type DataProvenanceState =
  | 'LIVE_PROJECT'
  | 'CACHED_PROJECT'
  | 'DEMO_FIXTURE'
  | 'EMPTY_PROJECT'
  | 'STALE_PROJECT'
  | 'SYNC_ERROR';

export interface ProvenanceInput {
  isDemoMode?: boolean;
  loaded: boolean;
  loading: boolean;
  error: string | null;
  wsConnected: boolean;
  hasContent: boolean;
  entityCount: number;
  cachedFallback?: boolean;
  stale?: boolean;
}

export interface ProvenanceBannerMeta {
  state: DataProvenanceState;
  label: string;
  detail: string;
  tone: 'ok' | 'warn' | 'error' | 'demo' | 'muted';
}

export const EMPTY_PCB_SEXPR = `(kicad_pcb (version 20260101) (generator "vajra-dhir-empty")
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (net 0 "")
)`;

export const EMPTY_SCH_SEXPR = `(kicad_sch (version 20250114) (generator "vajra-dhir-empty")
)`;

export function resolveDataProvenanceState(input: ProvenanceInput): DataProvenanceState {
  if (input.isDemoMode) {
    return 'DEMO_FIXTURE';
  }
  if (input.error) {
    return 'SYNC_ERROR';
  }
  if (input.stale) {
    return 'STALE_PROJECT';
  }
  if (!input.hasContent) {
    return 'EMPTY_PROJECT';
  }
  if (input.loaded && input.entityCount <= 0) {
    return 'EMPTY_PROJECT';
  }
  if (input.cachedFallback || !input.wsConnected) {
    return 'CACHED_PROJECT';
  }
  return 'LIVE_PROJECT';
}

export function getProvenanceBannerMeta(
  state: DataProvenanceState,
  errorDetail?: string | null
): ProvenanceBannerMeta {
  switch (state) {
    case 'LIVE_PROJECT':
      return {
        state,
        label: 'LIVE PROJECT',
        detail: 'Synced to local daemon HW-IR via live channel',
        tone: 'ok',
      };
    case 'CACHED_PROJECT':
      return {
        state,
        label: 'CACHED PROJECT',
        detail: 'Showing last synced project snapshot (WebSocket offline/reconnecting)',
        tone: 'warn',
      };
    case 'STALE_PROJECT':
      return {
        state,
        label: 'STALE PROJECT',
        detail: 'External edits or pending changes detected; refresh before release',
        tone: 'warn',
      };
    case 'DEMO_FIXTURE':
      return {
        state,
        label: 'DEMO FIXTURE (NON-PRODUCTION)',
        detail: 'Explicit demo preview geometry; not an active project board',
        tone: 'demo',
      };
    case 'EMPTY_PROJECT':
      return {
        state,
        label: 'EMPTY PROJECT',
        detail: 'Active project has 0 entities loaded (no synthetic fallback injected)',
        tone: 'muted',
      };
    case 'SYNC_ERROR':
      return {
        state,
        label: 'SYNC ERROR',
        detail: errorDetail ? `Daemon sync failed: ${errorDetail}` : 'Daemon sync unavailable',
        tone: 'error',
      };
  }
}

export function selectPcbSourceText(
  provenance: DataProvenanceState,
  syncPcbText: string,
  demoFallbackPcb: string
): string {
  if (provenance === 'DEMO_FIXTURE') {
    return demoFallbackPcb;
  }
  if (
    syncPcbText &&
    (provenance === 'LIVE_PROJECT' ||
      provenance === 'CACHED_PROJECT' ||
      provenance === 'STALE_PROJECT')
  ) {
    return syncPcbText;
  }
  return EMPTY_PCB_SEXPR;
}

export function selectSchSourceText(
  provenance: DataProvenanceState,
  syncSchText: string,
  demoFallbackSch: string
): string {
  if (provenance === 'DEMO_FIXTURE') {
    return demoFallbackSch;
  }
  if (
    syncSchText &&
    (provenance === 'LIVE_PROJECT' ||
      provenance === 'CACHED_PROJECT' ||
      provenance === 'STALE_PROJECT')
  ) {
    return syncSchText;
  }
  return EMPTY_SCH_SEXPR;
}

export function shouldInjectDemoSeeds(provenance: DataProvenanceState): boolean {
  return provenance === 'DEMO_FIXTURE';
}
