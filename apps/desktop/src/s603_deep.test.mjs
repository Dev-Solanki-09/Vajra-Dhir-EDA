import assert from 'node:assert/strict';
import test from 'node:test';

import {
  OCCT_IDLE_TIMEOUT_MS,
  Viewport3DController,
  computeFourDomainPrDiff,
  evaluateRigidFlexFold,
  geographicReannotate,
  layoutSystemAssemblyDag,
  projectBoard2dTo3dNm,
  proposePinSwap,
  resolveVariantBom,
  unprojectBoard3dTo2dNm,
  validateStepHeader,
  verifyCoordParity2d3dGerber,
} from './viewport3dAndAssembly.ts';

test('S6.03: Viewport3D single-renderer cap, ULTRA_LIGHT disable & 60s occt-import-js idle kill', () => {
  // ULTRA_LIGHT forbids WebGL & STEP worker completely
  const ul = new Viewport3DController('ULTRA_LIGHT');
  assert.equal(ul.getState().maxAllowedWebglContexts, 0);
  assert.deepEqual(ul.acquireWebglRenderer(), { ok: false, errorCode: 'ULTRA_LIGHT_WEBGL_DISABLED' });
  const stepOk = new TextEncoder().encode('ISO-10303-21;\nHEADER;\nENDSEC;\n');
  assert.deepEqual(ul.loadStepBytes(stepOk, 0), { ok: false, errorCode: 'ULTRA_LIGHT_WEBGL_DISABLED' });

  // STANDARD allows strictly 1 WebGL context
  const std = new Viewport3DController('STANDARD');
  assert.deepEqual(std.acquireWebglRenderer(), { ok: true });
  assert.deepEqual(std.acquireWebglRenderer(), { ok: false, errorCode: 'WEBGL_CONTEXT_CAP_REACHED' });

  // Invalid STEP payload rejected fail-closed
  assert.equal(validateStepHeader(new TextEncoder().encode('NOT A STEP FILE')), false);
  assert.deepEqual(std.loadStepBytes(new TextEncoder().encode('fake'), 1000), { ok: false, errorCode: 'INVALID_SCHEMA' });

  // Valid STEP spawns worker; stays alive at 59_999 ms; terminates at exactly 60_000 ms
  assert.deepEqual(std.loadStepBytes(stepOk, 10_000), { ok: true, workerSpawned: true });
  assert.deepEqual(std.loadStepBytes(stepOk, 15_000), { ok: true, workerSpawned: false });
  assert.equal(std.tickIdle(15_000 + OCCT_IDLE_TIMEOUT_MS - 1), false);
  assert.equal(std.getState().occtWorkerAlive, true);
  assert.equal(std.tickIdle(15_000 + OCCT_IDLE_TIMEOUT_MS), true);
  assert.equal(std.getState().occtWorkerAlive, false);
  assert.equal(std.getState().occtDisposals, 1);

  std.releaseWebglRenderer();
  assert.equal(std.getState().webglContextCount, 0);
});

test('S6.03: exact 0 nm 2D<->3D<->Gerber parity catches planted 1 nm drift', () => {
  const cad = [
    { id: 'U1.1', xNm: 12_345_678n, yNm: 23_456_789n },
    { id: 'C1.2', xNm: -5_000_000n, yNm: 8_123_456n },
  ];
  const mesh3d = cad.map((c) => ({ id: c.id, point: projectBoard2dTo3dNm(c, 1_600_000n) }));
  for (const [i, m] of mesh3d.entries()) {
    assert.deepEqual(unprojectBoard3dTo2dNm(m.point), { xNm: cad[i].xNm, yNm: cad[i].yNm });
    assert.equal(m.point.yNm, -cad[i].yNm);
  }
  const ok = verifyCoordParity2d3dGerber(cad, mesh3d, cad, 0n);
  assert.equal(ok.ok, true);
  assert.equal(ok.maxErrorNm, 0n);

  // Planted 1 nm drift in Gerber MUST fail closed!
  const badGbr = [cad[0], { ...cad[1], xNm: cad[1].xNm + 1n }];
  const failGbr = verifyCoordParity2d3dGerber(cad, mesh3d, badGbr, 0n);
  assert.equal(failGbr.ok, false);
  assert.equal(failGbr.maxErrorNm, 1n);
  assert.equal(failGbr.mismatches[0].domain, '2d_gerber');

  // Planted 1 nm drift in 3D MUST fail closed!
  const bad3d = [{ id: 'U1.1', point: { ...mesh3d[0].point, yNm: mesh3d[0].point.yNm + 1n } }, mesh3d[1]];
  const fail3d = verifyCoordParity2d3dGerber(cad, bad3d, cad, 0n);
  assert.equal(fail3d.ok, false);
  assert.equal(fail3d.mismatches[0].domain, '2d_3d');
});

test('S6.03: rigid-flex fold kinematics & IPC-2223 bend radius limits', () => {
  const f90 = evaluateRigidFlexFold(10_000_000n, 20_000_000n, 200_000n, 2_400_000n, 90_000, 'StaticMultiLayer');
  assert.equal(f90.ipc2223Ok, true);
  assert.equal(f90.minAllowedRadiusNm, 2_400_000n);
  assert.equal(f90.tipXNm, 10_000_000n);
  assert.equal(f90.tipZNm, 20_000_000n);

  const fBad = evaluateRigidFlexFold(10_000_000n, 20_000_000n, 200_000n, 3_999_999n, 90_000, 'Dynamic');
  assert.equal(fBad.ipc2223Ok, false);
  assert.match(fBad.violation ?? '', /FLEX_BEND_VIOLATION/);
  assert.throws(() => evaluateRigidFlexFold(0n, 10n, 10n, 10n, 181_000, 'Dynamic'), /INVALID_SCHEMA/);
});

test('S6.03: 4-domain PR diff catches changes in all 4 domains & human-locked mutation', () => {
  const base = {
    schematicNets: new Map([['+3V3', ['U1.1', 'C1.1']]]),
    pcbParts: new Map([
      ['U1', { xNm: 0n, yNm: 0n, side: 'F', locked: true }],
      ['R1', { xNm: 1_000_000n, yNm: 0n, side: 'F', locked: false }],
      ['OLD', { xNm: 0n, yNm: 0n, side: 'F', locked: false, tombstoned: true }],
    ]),
    pcbTrackLengthByNetNm: new Map([['+3V3', 10_000_000n]]),
    bomByRefdes: new Map([['R1', { mpn: 'RC0402-10K', qty: 1, unitCostMicroUsd: 5000 }]]),
    gerberLayers: new Map([['F.Cu', { primitives: 100, bboxWidthNm: 40_000_000n, bboxHeightNm: 30_000_000n }]]),
  };
  assert.equal(computeFourDomainPrDiff(base, base).hasAnyChange, false);

  const head = {
    schematicNets: new Map([['+3V3', ['U1.1', 'C1.1', 'R1.1']]]),
    pcbParts: new Map([
      ['U1', { xNm: 500_000n, yNm: 0n, side: 'F', locked: true }], // Locked move!
      ['R1', { xNm: 1_000_000n, yNm: 0n, side: 'B', locked: false }], // Side changed!
      ['C2', { xNm: 2_000_000n, yNm: 0n, side: 'F', locked: false }],
    ]),
    pcbTrackLengthByNetNm: new Map([['+3V3', 12_500_000n]]),
    bomByRefdes: new Map([
      ['R1', { mpn: 'RC0402-4K7', qty: 1, unitCostMicroUsd: 6000 }],
      ['C2', { mpn: 'GRM155-100N', qty: 2, unitCostMicroUsd: 3000 }],
    ]),
    gerberLayers: new Map([['F.Cu', { primitives: 112, bboxWidthNm: 40_000_000n, bboxHeightNm: 30_000_000n }]]),
  };
  const diff = computeFourDomainPrDiff(base, head);
  assert.equal(diff.hasAnyChange, true);
  assert.equal(diff.hasLockedViolation, true);
  assert.deepEqual(diff.schematicChangedNets, ['+3V3']);
  assert.deepEqual(diff.pcbTrackDeltaNmByNet, [{ net: '+3V3', deltaNm: 2_500_000n }]);
  assert.equal(diff.bomTotalDeltaMicroUsd, 7000);
  assert.equal(diff.gerberChanges[0].primitiveDelta, 12);
  assert.ok(diff.pcbMovedOrFlipped.some((p) => p.refdes === 'U1' && p.lockedViolation));
  assert.ok(diff.pcbMovedOrFlipped.some((p) => p.refdes === 'R1' && p.kind === 'side_changed'));
});

test('S6.03: SystemAssembly DAG layout, cycle detection, variants, geo-reannotate & pinmap swap', () => {
  const { positions, railMismatches } = layoutSystemAssemblyDag(
    [
      { id: 'PSU', label: 'Buck 3.3V', railOutMv: 3300 },
      { id: 'MCU', label: 'ESP32-S3', railInMv: 3300 },
      { id: 'BAD', label: '1.8V Sensor', railInMv: 1800 },
    ],
    [
      { from: 'PSU', to: 'MCU', kind: 'power' },
      { from: 'PSU', to: 'BAD', kind: 'power' },
    ],
  );
  assert.equal(positions.length, 3);
  assert.equal(railMismatches.length, 1);
  assert.match(railMismatches[0], /3300mV.*1800mV/);

  // Cycle rejected strictly
  assert.throws(
    () => layoutSystemAssemblyDag([{ id: 'A', label: 'A' }, { id: 'B', label: 'B' }], [
      { from: 'A', to: 'B', kind: 'signal' },
      { from: 'B', to: 'A', kind: 'signal' },
    ]),
    /CYCLE_DETECTED/,
  );

  // Variants + jumpers + geographic re-annotation preserving human-locked U1
  const parts = [
    { refdes: 'R9', prefix: 'R', mpn: '10K', xNm: 10_000_000n, yNm: 1_000_000n, rotationMdeg: 0, locked: false },
    { refdes: 'R2', prefix: 'R', mpn: '1K', xNm: 2_000_000n, yNm: 1_000_000n, rotationMdeg: 90_000, locked: false, overrides: { IND: { mpn: '1K-AECQ' } } },
    { refdes: 'JP1', prefix: 'JP', mpn: '0R', xNm: 0n, yNm: 0n, rotationMdeg: -90_000, locked: false, isJumper: true, jumperClosed: false },
    { refdes: 'U1', prefix: 'U', mpn: 'ESP32', xNm: 50_000_000n, yNm: 50_000_000n, rotationMdeg: 0, locked: true },
    { refdes: 'U5', prefix: 'U', mpn: 'LDO', xNm: 1_000_000n, yNm: 1_000_000n, rotationMdeg: 0, locked: false },
  ];
  const indBom = resolveVariantBom(parts, 'IND');
  assert.equal(indBom.find((p) => p.refdes === 'R2')?.mpn, '1K-AECQ');
  assert.equal(indBom.find((p) => p.refdes === 'JP1')?.dni, true);
  assert.equal(indBom.find((p) => p.refdes === 'JP1')?.rotationMdeg, 270_000);

  const map = geographicReannotate(parts);
  assert.equal(map.get('R2'), 'R1'); // left-most top
  assert.equal(map.get('R9'), 'R2'); // right-most top
  assert.equal(map.get('U1'), 'U1'); // human-locked preserved!
  assert.equal(map.get('U5'), 'U2'); // skips reserved U1!

  // Pinmap swap
  const pins = [
    { pin: 'PA0', signal: 'SIG_A', bank: 'BANK_A', isPower: false, locked: false },
    { pin: 'PA1', signal: 'SIG_B', bank: 'BANK_A', isPower: false, locked: false },
    { pin: 'PB0', signal: 'SIG_C', bank: 'BANK_B', isPower: false, locked: false },
    { pin: 'VDD', signal: '+3V3', bank: 'BANK_A', isPower: true, locked: false },
    { pin: 'PA2', signal: 'LOCKED', bank: 'BANK_A', isPower: false, locked: true },
  ];
  const okSwap = proposePinSwap(pins, 'PA0', 'PA1');
  assert.equal(okSwap.ok, true);
  if (okSwap.ok) {
    assert.equal(okSwap.updated.find((p) => p.pin === 'PA0')?.signal, 'SIG_B');
    assert.equal(okSwap.updated.find((p) => p.pin === 'PA1')?.signal, 'SIG_A');
  }
  assert.equal(proposePinSwap(pins, 'PA0', 'PB0').ok, false);
  assert.equal(proposePinSwap(pins, 'PA0', 'VDD').ok, false);
  assert.equal(proposePinSwap(pins, 'PA0', 'PA2').ok, false);
});
