import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { CommandClient, assertStrictLoopbackUrl } from './commandClient.ts';
import { fitGerberViewport, parseRs274xSubset } from './gerberModel.ts';
import { UndoStack } from './undoStack.ts';
import { normalizeWaveformSeries } from './waveformModel.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../../..');

test('UndoStack enforces 1-drag = 1-undo batching, abort, redo clear, and depth cap', () => {
  const stack = new UndoStack(3);

  // 500 intermediate drag moves collapse into exactly ONE undo entry
  stack.beginBatch('drag U1', { xNm: 0 });
  for (let i = 1; i <= 500; i += 1) {
    stack.recordInBatch({ xNm: i * 1000 });
  }
  const committed = stack.commitBatch();
  assert.ok(committed !== null);
  assert.deepEqual(committed.before, { xNm: 0 });
  assert.deepEqual(committed.after, { xNm: 500_000 });
  assert.deepEqual(stack.counts(), { undo: 1, redo: 0, inBatch: false });

  // Single Ctrl+Z returns straight to pre-drag coordinate
  assert.deepEqual(stack.undo(), { xNm: 0 });
  assert.deepEqual(stack.redo(), { xNm: 500_000 });

  // Abort restores exact snapshot without adding history
  stack.beginBatch('drag cancelled', { xNm: 500_000 });
  stack.recordInBatch({ xNm: 999_999 });
  assert.deepEqual(stack.abortBatch(), { xNm: 500_000 });
  assert.equal(stack.counts().undo, 1);

  // Empty batch produces no undo entry
  stack.beginBatch('noop', { xNm: 500_000 });
  assert.equal(stack.commitBatch(), null);
  assert.equal(stack.counts().undo, 1);

  // New push clears redo stack and honors maxDepth=3
  stack.undo();
  assert.equal(stack.counts().redo, 1);
  stack.push('e1', { xNm: 0 }, { xNm: 1 });
  assert.equal(stack.counts().redo, 0);
  stack.push('e2', { xNm: 1 }, { xNm: 2 });
  stack.push('e3', { xNm: 2 }, { xNm: 3 });
  stack.push('e4', { xNm: 3 }, { xNm: 4 });
  assert.equal(stack.counts().undo, 3);
  assert.deepEqual(stack.undo(), { xNm: 3 });
  assert.deepEqual(stack.undo(), { xNm: 2 });
  assert.deepEqual(stack.undo(), { xNm: 1 });
  assert.equal(stack.undo(), null);

  // Nested batch fails closed
  stack.beginBatch('outer', { xNm: 0 });
  assert.throws(() => stack.beginBatch('inner', { xNm: 0 }), /UNDO_BATCH_ALREADY_ACTIVE/);
  assert.throws(() => stack.undo(), /CANNOT_UNDO_DURING_ACTIVE_BATCH/);
  stack.abortBatch();
});

test('CommandClient enforces strict loopback URLs and fails closed on bad responses', async () => {
  assert.equal(assertStrictLoopbackUrl('http://127.0.0.1:41900'), 'http://127.0.0.1:41900');
  assert.equal(assertStrictLoopbackUrl('http://localhost:41900/extra'), 'http://localhost:41900');

  for (const bad of [
    'https://127.0.0.1:41900',
    'http://evil.com:41900',
    'http://127.0.0.1.evil.com:41900',
    'http://127.0.0.1@evil.com:41900',
    'http://127.0.0.1',
    'not-a-url',
  ]) {
    assert.throws(() => assertStrictLoopbackUrl(bad), /ORIGIN_REJECTED/);
  }

  let capturedUrl = '';
  const okClient = new CommandClient('http://127.0.0.1:41900', async (url, init) => {
    capturedUrl = String(url);
    const body = JSON.parse(String(init?.body));
    assert.equal(body.command_id, 'hw_place_move');
    assert.ok(body.idempotency_key.startsWith('idem-'));
    return new Response(
      JSON.stringify({ ok: true, command_id: 'hw_place_move', new_rev: 7, artifacts: ['a.gbr'], warnings: [] }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    );
  });
  const ok = await okClient.dispatch('hw_place_move', 'proj-1', 6, { dx_nm: 1000 });
  assert.equal(capturedUrl, 'http://127.0.0.1:41900/api/v1/command');
  assert.equal(ok.ok, true);
  if (ok.ok) {
    assert.equal(ok.new_rev, 7);
    assert.deepEqual(ok.artifacts, ['a.gbr']);
  }

  // Non-JSON daemon reply fails closed with INVALID_JSON
  const badJsonClient = new CommandClient('http://127.0.0.1:41900', async () => new Response('<html>oops', { status: 502 }));
  const badRes = await badJsonClient.dispatch('hw_drc', 'proj-1', 7);
  assert.equal(badRes.ok, false);
  if (!badRes.ok) {
    assert.equal(badRes.error_code, 'INVALID_JSON');
    assert.equal(badRes.http_status, 502);
  }

  // Structured kernel error preserved cleanly
  const lockClient = new CommandClient('http://127.0.0.1:41900', async () =>
    new Response(
      JSON.stringify({ ok: false, error_code: 'KERNEL_LOCK_VIOLATION', message: 'row locked' }),
      { status: 423 },
    ),
  );
  const lockRes = await lockClient.dispatch('hw_place_move', 'proj-1', 7);
  assert.equal(lockRes.ok, false);
  if (!lockRes.ok) {
    assert.equal(lockRes.error_code, 'KERNEL_LOCK_VIOLATION');
    assert.equal(lockRes.http_status, 423);
  }
});

test('GerberModel parses real RS-274X fixture into exact bigint nm and rejects malformed headers', () => {
  const fixturePath = path.join(REPO_ROOT, 'tests', 'fixtures', 'rs274x', 'sample_pad_flash.gbr');
  const raw = fs.readFileSync(fixturePath, 'utf-8');
  const parsed = parseRs274xSubset(raw);
  assert.equal(parsed.units, 'MM');
  assert.equal(parsed.primitives.length, 3, 'expected 1 trace + 2 rectangular pad flashes');
  assert.ok(parsed.bounds !== null);
  assert.deepEqual(parsed.primitives[0], {
    kind: 'trace',
    x1Nm: 1_000_000n,
    y1Nm: 1_000_000n,
    x2Nm: 15_000_000n,
    y2Nm: 1_000_000n,
    widthNm: 250_000n,
    aperture: 10,
  });
  assert.deepEqual(parsed.primitives[1], {
    kind: 'flash',
    shape: 'rect',
    xNm: 1_000_000n,
    yNm: 3_000_000n,
    widthNm: 1_200_000n,
    heightNm: 800_000n,
    aperture: 11,
  });
  assert.deepEqual(parsed.primitives[2], {
    kind: 'flash',
    shape: 'rect',
    xNm: 15_000_000n,
    yNm: 3_000_000n,
    widthNm: 1_200_000n,
    heightNm: 800_000n,
    aperture: 11,
  });

  const xf = fitGerberViewport(parsed.bounds, 800, 600, 20);
  assert.ok(Number.isFinite(xf.scalePxPerNm) && xf.scalePxPerNm > 0);
  assert.ok(Number.isFinite(xf.offsetXPx) && Number.isFinite(xf.offsetYPx));

  // Malformed FSLA header must fail closed
  assert.throws(() => parseRs274xSubset('%FSLAX99Y99*%\n'), /INVALID_SCHEMA/);
  assert.throws(() => parseRs274xSubset('%FSLAXBAD*%\n'), /INVALID_SCHEMA/);
  // Coordinates before FSLA must fail closed
  assert.throws(() => parseRs274xSubset('X1000Y2000D03*\n'), /INVALID_SCHEMA/);
  // Undefined aperture flash must fail closed
  assert.throws(() => parseRs274xSubset('%FSLAX46Y46*%\nD10*\nX0Y0D03*\n'), /INVALID_SCHEMA/);
});

test('WaveformModel computes exact metrics, rejects NaN/non-monotonic time, and preserves spikes during decimation', () => {
  // 1000-sample 3.3V rail with 1.0V transient spike at sample 500
  const n = 1000;
  const timeS = [];
  const voltageV = [];
  for (let i = 0; i < n; i += 1) {
    timeS.push(i * 1e-6);
    if (i < 100) {
      voltageV.push(3.3 * (i / 100));
    } else if (i === 500) {
      voltageV.push(4.3); // sharp transient spike!
    } else {
      voltageV.push(3.3 + (i % 2 === 0 ? 0.01 : -0.01));
    }
  }
  const norm = normalizeWaveformSeries(timeS, voltageV, 3.3, 100);
  assert.ok(norm.timeS.length <= 102);
  assert.equal(norm.metrics.sampleCount, 1000);
  assert.ok(Math.abs(norm.metrics.maxV - 4.3) < 1e-9);
  assert.ok(Math.max(...norm.voltageV) >= 4.299, 'decimation MUST preserve the transient spike');
  assert.ok(norm.metrics.overshootPct > 30.0);

  // Reject NaN, mismatched lengths, and non-monotonic time
  assert.throws(() => normalizeWaveformSeries([0, 1], [1], 1), /lengths must match/);
  assert.throws(() => normalizeWaveformSeries([0, 1], [0, Number.NaN], 1), /non-finite/);
  assert.throws(() => normalizeWaveformSeries([0, 2, 1], [0, 1, 1], 1), /strictly increasing/);
  assert.throws(() => normalizeWaveformSeries([], [], 1), /non-empty/);
});

test('apps/desktop/src contains zero unsafe DOM sinks, Math.random, or eval', () => {
  const files = fs
    .readdirSync(__dirname)
    .filter((f) => /\.(ts|tsx|js|mjs)$/.test(f) && f !== 'vertical_slice.test.mjs');
  assert.ok(files.length >= 4);
  for (const file of files) {
    const src = fs.readFileSync(path.join(__dirname, file), 'utf-8');
    assert.ok(!src.includes('dangerouslySetInnerHTML'), `dangerouslySetInnerHTML in ${file}`);
    assert.ok(!src.includes('.innerHTML'), `.innerHTML in ${file}`);
    assert.ok(!/\bMath\.random\s*\(/.test(src), `Math.random() in ${file}`);
    assert.ok(!/\beval\s*\(/.test(src), `eval() in ${file}`);
  }
});
