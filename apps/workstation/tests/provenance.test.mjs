import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {
  EMPTY_PCB_SEXPR,
  EMPTY_SCH_SEXPR,
  getProvenanceBannerMeta,
  resolveDataProvenanceState,
  selectPcbSourceText,
  selectSchSourceText,
  shouldInjectDemoSeeds,
} from '../src/dataProvenance.ts';

test('Resolves all 6 DataProvenanceState variants deterministically', () => {
  assert.equal(
    resolveDataProvenanceState({
      loaded: true,
      loading: false,
      error: null,
      wsConnected: true,
      hasContent: true,
      entityCount: 5,
    }),
    'LIVE_PROJECT'
  );
  assert.equal(
    resolveDataProvenanceState({
      loaded: true,
      loading: false,
      error: null,
      wsConnected: false,
      hasContent: true,
      entityCount: 5,
    }),
    'CACHED_PROJECT'
  );
  assert.equal(
    resolveDataProvenanceState({
      isDemoMode: true,
      loaded: false,
      loading: false,
      error: 'offline',
      wsConnected: false,
      hasContent: false,
      entityCount: 0,
    }),
    'DEMO_FIXTURE'
  );
  assert.equal(
    resolveDataProvenanceState({
      loaded: true,
      loading: false,
      error: null,
      wsConnected: true,
      hasContent: false,
      entityCount: 0,
    }),
    'EMPTY_PROJECT'
  );
  assert.equal(
    resolveDataProvenanceState({
      loaded: true,
      loading: false,
      error: null,
      wsConnected: true,
      hasContent: true,
      entityCount: 3,
      stale: true,
    }),
    'STALE_PROJECT'
  );
  assert.equal(
    resolveDataProvenanceState({
      loaded: false,
      loading: false,
      error: 'ECONNREFUSED',
      wsConnected: false,
      hasContent: false,
      entityCount: 0,
    }),
    'SYNC_ERROR'
  );
});

test('Empty, errored, cached, and live projects never leak synthetic TPS54302/U2/L1 fallback geometry', () => {
  const demoPcb = '(kicad_pcb (footprint "TPS54302" (property "Reference" "U2")))';
  const demoSch = '(kicad_sch (label "SW_NODE"))';

  for (const state of ['EMPTY_PROJECT', 'SYNC_ERROR']) {
    const pcbOut = selectPcbSourceText(state, '', demoPcb);
    const schOut = selectSchSourceText(state, '', demoSch);
    assert.equal(pcbOut, EMPTY_PCB_SEXPR);
    assert.equal(schOut, EMPTY_SCH_SEXPR);
    assert.ok(!pcbOut.includes('TPS54302') && !pcbOut.includes('"U2"') && !pcbOut.includes('"L1"'));
    assert.ok(!schOut.includes('SW_NODE'));
    assert.equal(shouldInjectDemoSeeds(state), false);
    const meta = getProvenanceBannerMeta(state, state === 'SYNC_ERROR' ? '503' : null);
    assert.equal(meta.state, state);
  }

  for (const state of ['LIVE_PROJECT', 'CACHED_PROJECT', 'STALE_PROJECT']) {
    assert.equal(shouldInjectDemoSeeds(state), false);
    assert.equal(selectPcbSourceText(state, '(kicad_pcb live)', demoPcb), '(kicad_pcb live)');
    assert.equal(selectSchSourceText(state, '(kicad_sch live)', demoSch), '(kicad_sch live)');
  }

  assert.equal(shouldInjectDemoSeeds('DEMO_FIXTURE'), true);
  assert.equal(selectPcbSourceText('DEMO_FIXTURE', '', demoPcb), demoPcb);
  assert.equal(selectSchSourceText('DEMO_FIXTURE', '', demoSch), demoSch);
});

test('all provenance states produce distinct banner metadata and deterministic source selection', () => {
  const states = ['LIVE_PROJECT', 'CACHED_PROJECT', 'STALE_PROJECT', 'DEMO_FIXTURE', 'EMPTY_PROJECT', 'SYNC_ERROR'];
  const labels = new Set();
  for (const state of states) {
    const meta = getProvenanceBannerMeta(state, state === 'SYNC_ERROR' ? 'err' : null);
    assert.equal(meta.state, state);
    assert.ok(meta.label.length > 0);
    labels.add(meta.label);
  }
  assert.equal(labels.size, states.length);
  assert.equal(selectPcbSourceText('SYNC_ERROR', '(kicad_pcb stale)', '(kicad_pcb demo)'), EMPTY_PCB_SEXPR);
  assert.equal(selectSchSourceText('SYNC_ERROR', '(kicad_sch stale)', '(kicad_sch demo)'), EMPTY_SCH_SEXPR);
});
