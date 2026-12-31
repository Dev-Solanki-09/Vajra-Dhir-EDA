import assert from 'node:assert/strict';
import test from 'node:test';

import {
  ConstraintManager,
  MonacoTabLruCache,
  PtyTerminalSession,
  sanitizeTerminalOutput,
  validateCwdInsideWorkspace,
} from './codeAndConstraintEngine.ts';
import {
  bitmap2ComponentRle,
  calcDiffPairZdiffOhm,
  calcIpc2152TrackWidthMm,
  calcMicrostripZ0Ohm,
  calcRfStubLengthMm,
  calcSpacingTab,
  calcThermalViaArray,
  calcViaMetrics,
  calcVoltageDivider,
  checkPcbTrackCrossings,
  decodeSmdResistorCode,
  generateQfnFootprintWizard,
  ipc7351CourtyardNm,
  mutatePcbTrackWidth,
  runSchematicErc,
  validateTitleBlock,
  verifySymbolFootprintParity,
} from './editorsAndWizards.ts';
import {
  DragBatchController,
  altitudeMultiplierX100,
  computeAltitudeCreepageGhost,
  computeDecouplingTetherGhost,
  computeImpedanceHudGhost,
  computePin1GuideGhost,
  computeSplitPlaneHaloGhost,
  computeThermalPreviewGhost,
  minEffectiveSlotWidthNm,
  normalizeMdeg,
  segmentsIntersectExact,
} from './hudGhosts.ts';
import { UndoStack } from './undoStack.ts';

test('S6.02.a: exact BigInt segment crossing beyond 2^53 (1 nm precision, collinear, distant midpoints)', () => {
  // Coordinates far beyond Number.MAX_SAFE_INTEGER (2^53 ≈ 9e15)
  const base = 10_000_000_000_000_000n;
  // Diagonal X crossing with distant midpoints
  assert.equal(
    segmentsIntersectExact(
      { a: { xNm: base, yNm: base }, b: { xNm: base + 100_000n, yNm: base + 100_000n } },
      { a: { xNm: base, yNm: base + 100_000n }, b: { xNm: base + 100_000n, yNm: base } },
    ),
    true,
  );
  // Parallel diagonals separated by strictly 1 nm (would silently collide in float64!)
  assert.equal(
    segmentsIntersectExact(
      { a: { xNm: base, yNm: base }, b: { xNm: base + 1_000_000n, yNm: base + 1_000_000n } },
      { a: { xNm: base, yNm: base + 1n }, b: { xNm: base + 1_000_000n, yNm: base + 1_000_001n } },
    ),
    false,
  );
  // Endpoint touching
  assert.equal(
    segmentsIntersectExact(
      { a: { xNm: 0n, yNm: 0n }, b: { xNm: 10n, yNm: 0n } },
      { a: { xNm: 10n, yNm: 0n }, b: { xNm: 20n, yNm: 0n } },
    ),
    true,
  );
  // Collinear disjoint
  assert.equal(
    segmentsIntersectExact(
      { a: { xNm: 0n, yNm: 0n }, b: { xNm: 10n, yNm: 0n } },
      { a: { xNm: 11n, yNm: 0n }, b: { xNm: 20n, yNm: 0n } },
    ),
    false,
  );
  // Collinear overlapping
  assert.equal(
    segmentsIntersectExact(
      { a: { xNm: 0n, yNm: 0n }, b: { xNm: 15n, yNm: 0n } },
      { a: { xNm: 10n, yNm: 0n }, b: { xNm: 25n, yNm: 0n } },
    ),
    true,
  );
});

test('S6.02.a: all 6 live HUD ghosts match physics & IEC 60664-1 parity (incl. slot & Pin-1 wraparound)', () => {
  // 1. Impedance / length / delay / skew
  const z50 = computeImpedanceHudGhost({
    traceLengthNm: 50_000_000n,
    widthNm: 280_000n,
    dielectricHeightNm: 180_000n,
    copperThicknessNm: 35_000n,
    er: 4.4,
    referenceLengthNm: 50_000_000n,
  });
  assert.ok(z50.z0Ohm >= 45 && z50.z0Ohm <= 60, `Expected ~50 Ohm, got ${z50.z0Ohm}`);
  assert.equal(z50.skewPs, 0);
  assert.equal(z50.severity, 'ok');

  // Skew > 2.0 ps fails; wider trace lowers Z0
  const skewed = computeImpedanceHudGhost({
    traceLengthNm: 50_600_000n,
    widthNm: 400_000n,
    dielectricHeightNm: 180_000n,
    copperThicknessNm: 35_000n,
    er: 4.4,
    referenceLengthNm: 50_000_000n,
  });
  assert.ok(skewed.z0Ohm < z50.z0Ohm);
  assert.ok(Math.abs(skewed.skewPs ?? 0) > 2.0);
  assert.equal(skewed.severity, 'fail');
  assert.throws(() => computeImpedanceHudGhost({
    traceLengthNm: 10n, widthNm: 0n, dielectricHeightNm: 100n, copperThicknessNm: 35n, er: 4.4,
  }), /INVALID_SCHEMA/);
  assert.throws(() => computeImpedanceHudGhost({
    traceLengthNm: 10n, widthNm: 100n, dielectricHeightNm: 100n, copperThicknessNm: 35n, er: 0.9,
  }), /INVALID_SCHEMA/);

  // 2. Split-plane halo
  const split = { id: 'AGND_DGND_GAP', segment: { a: { xNm: 5_000_000n, yNm: 0n }, b: { xNm: 5_000_000n, yNm: 10_000_000n } } };
  const badHalo = computeSplitPlaneHaloGhost(
    { a: { xNm: 0n, yNm: 5_000_000n }, b: { xNm: 10_000_000n, yNm: 5_000_000n } },
    [split],
  );
  assert.equal(badHalo.crossesGap, true);
  assert.deepEqual(badHalo.crossingGapIds, ['AGND_DGND_GAP']);
  assert.equal(badHalo.severity, 'fail');

  const okHalo = computeSplitPlaneHaloGhost(
    { a: { xNm: 0n, yNm: 5_000_000n }, b: { xNm: 4_999_999n, yNm: 5_000_000n } },
    [split],
  );
  assert.equal(okHalo.crossesGap, false);
  assert.equal(okHalo.severity, 'ok');

  // 3. Decoupling tether boundary precision (1 nm transitions!)
  assert.equal(computeDecouplingTetherGhost({ xNm: 0n, yNm: 0n }, { xNm: 3_000_000n, yNm: 0n }).severity, 'ok');
  assert.equal(computeDecouplingTetherGhost({ xNm: 0n, yNm: 0n }, { xNm: 3_000_001n, yNm: 0n }).severity, 'warn');
  assert.equal(computeDecouplingTetherGhost({ xNm: 0n, yNm: 0n }, { xNm: 6_000_000n, yNm: 0n }).severity, 'warn');
  assert.equal(computeDecouplingTetherGhost({ xNm: 0n, yNm: 0n }, { xNm: 6_000_001n, yNm: 0n }).severity, 'fail');

  // 4. Altitude creepage ring (exact safety_mfg.rs parity)
  assert.equal(altitudeMultiplierX100(0), 100);
  assert.equal(altitudeMultiplierX100(2000), 100);
  assert.equal(altitudeMultiplierX100(3000), 114);
  assert.equal(altitudeMultiplierX100(4000), 129);
  assert.equal(altitudeMultiplierX100(5000), 148);
  assert.equal(altitudeMultiplierX100(6000), 168);
  assert.equal(minEffectiveSlotWidthNm('Pd2'), 1_000_000n);
  // 3.00 mm base * 1.48 @ 5000m = 4.44 mm (matches MASTER_PLAN.md R-11/S2.03!)
  const alt5k = computeAltitudeCreepageGhost({
    workingVrms: 264,
    baseClearanceNm: 3_000_000n,
    pollutionDegree: 'Pd2',
    ctiGroup: 'IIIb',
    insulation: 'Reinforced',
    altitudeM: 5000,
    measuredClearanceNm: 4_440_000n,
    measuredDirectCreepageNm: 4_000_000n,
    slotWidthNm: 999_999n, // 1 nm below PD2 minimum 1.00 mm -> MUST NOT CREDIT!
    slotDetourCreepageNm: 9_000_000n,
  });
  assert.equal(alt5k.requiredClearanceNm, 4_440_000n);
  assert.equal(alt5k.requiredCreepageNm, 8_880_000n); // max(2.64mm, 4.44mm) * 2
  assert.equal(alt5k.slotCredited, false);
  assert.equal(alt5k.severity, 'fail');

  const alt5kSlotOk = computeAltitudeCreepageGhost({
    workingVrms: 264,
    baseClearanceNm: 3_000_000n,
    pollutionDegree: 'Pd2',
    ctiGroup: 'IIIb',
    insulation: 'Reinforced',
    altitudeM: 5000,
    measuredClearanceNm: 4_440_000n,
    measuredDirectCreepageNm: 4_000_000n,
    slotWidthNm: 1_000_000n,
    slotDetourCreepageNm: 9_000_000n,
  });
  assert.equal(alt5kSlotOk.slotCredited, true);
  assert.equal(alt5kSlotOk.effectiveCreepageNm, 9_000_000n);
  assert.equal(alt5kSlotOk.severity, 'ok');

  // 5. Thermal preview + exact Arrhenius 10 C halving rule
  const thRef = computeThermalPreviewGhost(55, 0, 40, 0, 125, 55);
  assert.equal(thRef.lifeFactorVsRef, 1);
  const thHot = computeThermalPreviewGhost(65, 0, 40, 0, 125, 55);
  assert.ok(Math.abs(thHot.lifeFactorVsRef - 0.5) < 1e-12);
  const thCold = computeThermalPreviewGhost(45, 0, 40, 0, 125, 55);
  assert.ok(Math.abs(thCold.lifeFactorVsRef - 2.0) < 1e-12);
  const thVias = computeThermalPreviewGhost(40, 1.5, 50, 9, 125, 55);
  const thBare = computeThermalPreviewGhost(40, 1.5, 50, 0, 125, 55);
  assert.ok(thVias.junctionTempC < thBare.junctionTempC);

  // 6. Pin-1 wraparound & CPL mismatch
  assert.equal(normalizeMdeg(-90_000), 270_000);
  assert.equal(normalizeMdeg(450_000), 90_000);
  assert.equal(normalizeMdeg(720_000), 0);
  const pOk = computePin1GuideGhost(-90_000, 180_000, 90_000);
  assert.equal(pOk.mismatch, false);
  assert.equal(pOk.exportRotationMdeg, 90_000);
  const pBad = computePin1GuideGhost(0, 90_000, 270_000);
  assert.equal(pBad.mismatch, true);
  assert.equal(pBad.severity, 'fail');
});

test('S6.02.a: DragBatchController enforces 1-drag=1-undo, Escape rollback, lock immunity & 60 FPS', () => {
  const undo = new UndoStack(50);
  const ctrl = new DragBatchController(undo);
  const u1 = { id: 'U1', xNm: 10_000_000n, yNm: 20_000_000n, rotationMdeg: 0, locked: false };
  const j1 = { id: 'J1', xNm: 0n, yNm: 0n, rotationMdeg: 0, locked: true };

  // Locked component fails closed with 0 history added
  const lockAttempt = ctrl.pointerDown(j1, 0);
  assert.equal(lockAttempt.ok, false);
  if (!lockAttempt.ok) {
    assert.equal(lockAttempt.errorCode, 'KERNEL_LOCK_VIOLATION');
  }
  assert.equal(ctrl.isDragging(), false);
  assert.equal(undo.counts().undo, 0);

  // 1000 high-frequency moves inside 100ms coalesce HUD emits cleanly to <= 7 frames (60 FPS)
  assert.equal(ctrl.pointerDown(u1, 0).ok, true);
  for (let i = 1; i <= 1000; i += 1) {
    ctrl.pointerMove(BigInt(i) * 1000n, BigInt(i) * 2000n, i * 100);
  }
  const up = ctrl.pointerUp();
  assert.equal(up.committed?.xNm, 11_000_000n);
  assert.equal(up.committed?.yNm, 22_000_000n);
  assert.equal(up.metrics.totalMoves, 1000);
  assert.ok(up.metrics.hudFramesEmitted <= 7, `Expected <=7 60fps emits in 100ms, got ${up.metrics.hudFramesEmitted}`);
  assert.equal(undo.counts().undo, 1);

  // Single undo returns straight to pre-drag exact bigint nm
  const undone = undo.undo();
  assert.deepEqual(undone, u1);

  // Mid-drag Escape cancel restores exact start with 0 history added
  ctrl.pointerDown(u1, 200_000);
  ctrl.pointerMove(5_000_000n, -5_000_000n, 220_000);
  const cancelled = ctrl.cancel();
  assert.deepEqual(cancelled, u1);
  assert.equal(undo.counts().undo, 0);
});

test('S6.02.b: IPC-7351/7525 wizard, pin parity, ERC, is_net_tie & all 9 PCB calc tabs', () => {
  // Exact 50 um rounding matching cad-geom::safety_mfg::ipc7351_courtyard_nm
  assert.deepEqual(ipc7351CourtyardNm(4_000_000n, 4_000_000n, 'Least'), { widthNm: 4_200_000n, heightNm: 4_200_000n });
  assert.deepEqual(ipc7351CourtyardNm(4_000_000n, 4_000_000n, 'Nominal'), { widthNm: 4_500_000n, heightNm: 4_500_000n });
  assert.deepEqual(ipc7351CourtyardNm(4_010_000n, 4_010_000n, 'Most'), { widthNm: 5_050_000n, heightNm: 5_050_000n });
  assert.throws(() => ipc7351CourtyardNm(0n, 1_000_000n, 'Nominal'), /INVALID_SCHEMA/);

  // QFN-32 with 3.45 x 3.45 mm exposed thermal pad -> IPC-7525 segmented stencil in [50, 65]%
  const qfn = generateQfnFootprintWizard({
    bodyWidthNm: 5_000_000n,
    bodyHeightNm: 5_000_000n,
    pitchNm: 500_000n,
    pinCount: 32,
    exposedPadWidthNm: 3_450_000n,
    exposedPadHeightNm: 3_450_000n,
    level: 'Nominal',
    stencilTargetCoveragePct: 60,
  });
  assert.equal(qfn.courtyardWidthNm, 5_500_000n);
  assert.ok(qfn.pasteWindows.length === qfn.gridRows * qfn.gridCols && qfn.pasteWindows.length >= 4);
  assert.ok(qfn.pasteCoveragePct >= 50 && qfn.pasteCoveragePct <= 65, `Coverage ${qfn.pasteCoveragePct}% outside [50,65]`);
  // Non-overlapping paste windows
  for (let i = 0; i < qfn.pasteWindows.length; i += 1) {
    const a = qfn.pasteWindows[i];
    for (let j = i + 1; j < qfn.pasteWindows.length; j += 1) {
      const b = qfn.pasteWindows[j];
      const overlapX = a.xNm < b.xNm + b.widthNm && a.xNm + a.widthNm > b.xNm;
      const overlapY = a.yNm < b.yNm + b.heightNm && a.yNm + a.heightNm > b.yNm;
      assert.equal(overlapX && overlapY, false, 'Paste windows overlapped!');
    }
  }
  assert.throws(() => generateQfnFootprintWizard({
    bodyWidthNm: 5_000_000n, bodyHeightNm: 5_000_000n, pitchNm: 500_000n, pinCount: 32,
    exposedPadWidthNm: 3_450_000n, exposedPadHeightNm: 3_450_000n, level: 'Nominal', stencilTargetCoveragePct: 90,
  }), /INVALID_SCHEMA/);

  // Symbol-to-footprint pin parity
  assert.equal(verifySymbolFootprintParity(['1', '2', '3'], ['3', '1', '2']).ok, true);
  const mism = verifySymbolFootprintParity(['1', '2', '2', '3'], ['1', '4', '4']);
  assert.equal(mism.ok, false);
  assert.equal(mism.errorCode, 'PIN_PARITY_MISMATCH');
  assert.deepEqual(mism.missingInFootprint, ['2', '3']);
  assert.deepEqual(mism.extraInFootprint, ['4']);
  assert.deepEqual(mism.duplicateSymbolPins, ['2']);
  assert.deepEqual(mism.duplicateFootprintPins, ['4']);

  // Schematic ERC
  const erc = runSchematicErc([
    { refdes: 'U1', pin: '1', net: '+3V3', elecType: 'PWR_OUT' },
    { refdes: 'U2', pin: '1', net: '+3V3', elecType: 'PWR_OUT' },
    { refdes: 'U3', pin: '2', net: 'SIG_A', elecType: 'OUTPUT' },
    { refdes: 'U4', pin: '2', net: 'SIG_A', elecType: 'OUTPUT' },
    { refdes: 'U5', pin: '3', net: 'FLOAT_IN', elecType: 'INPUT' },
    { refdes: 'U6', pin: '4', net: 'UNDRV_5V', elecType: 'PWR_IN' },
    { refdes: 'U7', pin: '4', net: 'OK_1V8', elecType: 'PWR_IN' },
    { refdes: 'FLG1', pin: '1', net: 'OK_1V8', elecType: 'PWR_FLAG' },
  ]);
  const codes = new Set(erc.map((v) => `${v.code}:${v.net}`));
  assert.ok(codes.has('PWR_OUT_SHORT:+3V3'));
  assert.ok(codes.has('OUTPUT_CONFLICT:SIG_A'));
  assert.ok(codes.has('UNCONNECTED_INPUT:FLOAT_IN'));
  assert.ok(codes.has('UNDRIVEN_POWER_NET:UNDRV_5V'));
  assert.ok(!codes.has('UNDRIVEN_POWER_NET:OK_1V8'));

  // PCB is_net_tie exemption applies ONLY to matching layer & pair
  const tracks = [
    { id: 't1', net: 'AGND', layer: 'F.Cu', widthNm: 250_000n, segment: { a: { xNm: 0n, yNm: 5_000_000n }, b: { xNm: 10_000_000n, yNm: 5_000_000n } } },
    { id: 't2', net: 'DGND', layer: 'F.Cu', widthNm: 250_000n, segment: { a: { xNm: 5_000_000n, yNm: 0n }, b: { xNm: 5_000_000n, yNm: 10_000_000n } } },
    { id: 't3', net: 'AGND', layer: 'B.Cu', widthNm: 250_000n, segment: { a: { xNm: 0n, yNm: 5_000_000n }, b: { xNm: 10_000_000n, yNm: 5_000_000n } } },
    { id: 't4', net: 'DGND', layer: 'B.Cu', widthNm: 250_000n, segment: { a: { xNm: 5_000_000n, yNm: 0n }, b: { xNm: 5_000_000n, yNm: 10_000_000n } } },
    { id: 't5', net: '+12V', layer: 'F.Cu', widthNm: 250_000n, segment: { a: { xNm: 5_000_000n, yNm: 0n }, b: { xNm: 5_000_000n, yNm: 10_000_000n } }, locked: true },
  ];
  const crossings = checkPcbTrackCrossings(tracks, [{ refdes: 'NT1', isNetTie: true, nets: ['AGND', 'DGND'], layer: 'F.Cu' }]);
  // F.Cu AGND/DGND (t1,t2) is exempted by NT1; all 3 real collisions are caught:
  // (t1,t5) AGND/+12V cross, (t2,t5) DGND/+12V collinear overlap, (t3,t4) B.Cu AGND/DGND cross
  assert.deepEqual(
    crossings.map((c) => `${c.trackA}:${c.trackB}:${c.layer}`).sort(),
    ['t1:t5:F.Cu', 't2:t5:F.Cu', 't3:t4:B.Cu'],
  );
  assert.equal(mutatePcbTrackWidth(tracks[4], 500_000n).ok, false);

  // All 9 PCB calculator tabs
  const wExt = calcIpc2152TrackWidthMm(1.0, 10, 1, false);
  const wInt = calcIpc2152TrackWidthMm(1.0, 10, 1, true);
  assert.ok(wInt > wExt && wExt > 0.1 && wExt < 1.5);
  const z0 = calcMicrostripZ0Ohm(280_000n, 180_000n, 35_000n, 4.4);
  assert.ok(z0 > 45 && z0 < 60);
  const zDiff = calcDiffPairZdiffOhm(50, 200_000n, 200_000n);
  assert.ok(zDiff > 70 && zDiff < 100);
  const via = calcViaMetrics(0.3, 0.025, 1.6);
  assert.ok(via.inductanceNh > 0.8 && via.inductanceNh < 1.8 && via.resistanceMohm > 0.5 && via.resistanceMohm < 3.0);
  const stub = calcRfStubLengthMm(2.45e9, 3.3);
  assert.ok(stub.quarterWaveMm > 14 && stub.quarterWaveMm < 19);
  const div = calcVoltageDivider(10, 10_000, 10_000);
  assert.equal(div.voutV, 5);
  assert.equal(div.dividerCurrentMa, 0.5);
  const sp = calcSpacingTab(264, 3_000_000n, 'Pd2', 'IIIb', 'Reinforced', 5000);
  assert.equal(sp.multiplierX100, 148);
  assert.equal(sp.requiredClearanceNm, 4_440_000n);
  assert.equal(decodeSmdResistorCode('472'), 4700);
  assert.equal(decodeSmdResistorCode('1002'), 10_000);
  assert.equal(decodeSmdResistorCode('4R7'), 4.7);
  assert.throws(() => decodeSmdResistorCode('ABC'), /INVALID_SCHEMA/);
  const thArr = calcThermalViaArray(2.0, 10, 45);
  assert.equal(thArr.minViaCount, 9);

  // pl_editor + bitmap2component
  assert.equal(validateTitleBlock({ project: 'BuckMCU', revision: 'A', sheetNumber: 1, sheetCount: 3, pageSize: 'A4' }), true);
  assert.equal(validateTitleBlock({ project: 'BuckMCU', revision: 'A', sheetNumber: 4, sheetCount: 3, pageSize: 'A4' }), false);
  const img = new Uint8Array([
    0, 0, 0, 255,
    255, 0, 0, 255,
    255, 255, 255, 0,
  ]);
  const rects = bitmap2ComponentRle(img, 4, 3, 128);
  assert.deepEqual(rects, [
    { x: 0, y: 0, width: 3, height: 1 },
    { x: 1, y: 1, width: 2, height: 1 },
    { x: 3, y: 2, width: 1, height: 1 },
  ]);
});

test('S6.02.c: Monaco LRU-8 dirty protection, ANSI sanitizer & 5,000-net Constraint Manager <16ms', () => {
  // Monaco LRU-8
  const cache = new MonacoTabLruCache(8);
  for (let i = 1; i <= 8; i += 1) {
    cache.open(`file:///src/f${i}.c`, 'c', `int x${i} = ${i}; // Ω`);
  }
  cache.updateContent('file:///src/f1.c', 'int x1 = 999;'); // Dirty #1 (oldest!)
  cache.saveViewState('file:///src/f2.c', { line: 42, column: 7, scrollTopPx: 512 });

  // Opening #9 must skip dirty #1 and evict clean #2!
  const ev9 = cache.open('file:///src/f9.c', 'c', 'int x9 = 9;');
  assert.equal(ev9.eviction.evictedUri, 'file:///src/f2.c');
  assert.equal(cache.has('file:///src/f1.c'), true);
  assert.equal(cache.has('file:///src/f2.c'), false);
  assert.equal(cache.size(), 8);

  // Reopening #2 restores saved view state
  const reopened = cache.open('file:///src/f2.c', 'c', 'int x2 = 2;');
  assert.deepEqual(reopened.entry.viewState, { line: 42, column: 7, scrollTopPx: 512 });

  // Dirty close without force fails closed; all-dirty eviction fails closed
  assert.throws(() => cache.close('file:///src/f1.c'), /DIRTY_BUFFER_EVICTION_BLOCKED/);
  for (const uri of cache.listOpenUris()) cache.updateContent(uri, 'dirty');
  assert.throws(() => cache.open('file:///src/overflow.c', 'c', 'x'), /DIRTY_BUFFER_EVICTION_BLOCKED/);
  assert.equal(cache.close('file:///src/f1.c', true), true);

  // UTF-8 byte accounting check
  const utf8Cache = new MonacoTabLruCache(2);
  utf8Cache.open('a.txt', 'text', 'Ω');
  assert.equal(utf8Cache.totalBytes(), 2);

  // PTY ANSI sanitizer & cwd jail
  const dirtyAnsi = '\x1b[32mPASS\x1b[0m \x1b]52;c;ZXZpbA==\x07\x1b]0;spoof\x1b\\\x1bP1$rbad\x1b\\done';
  assert.equal(sanitizeTerminalOutput(dirtyAnsi), '\x1b[32mPASS\x1b[0m done');
  assert.throws(() => validateCwdInsideWorkspace('D:/ws/proj', 'D:/ws/proj/../secret'), /SYMLINK_ESCAPE/);
  assert.throws(() => validateCwdInsideWorkspace('D:/ws/proj', 'C:/Windows/System32'), /SYMLINK_ESCAPE/);
  const term = new PtyTerminalSession('pty-1', 'D:/ws/proj', 'D:/ws/proj/fw', 120, 36, 10);
  for (let i = 0; i < 15; i += 1) term.writeOutput(`line-${i}`);
  assert.equal(term.getLines().length, 10);
  assert.equal(term.getLines()[0], 'line-5');
  term.kill();
  assert.throws(() => term.writeOutput('after-kill'), /PTY_SESSION_CLOSED/);

  // Real 5,000-net Constraint Manager benchmark with exact planted violations
  const cm = new ConstraintManager();
  cm.registerNetClass({
    netClass: 'DEFAULT',
    minWidthNm: 150_000n,
    maxWidthNm: 1_000_000n,
    minClearanceNm: 150_000n,
    maxLengthNm: 120_000_000n,
    maxVias: 4,
    maxSkewPs: 50,
    targetZ0Ohm: null,
    z0TolerancePct: 10,
    allowedLayers: null,
  });
  cm.registerNetClass({
    netClass: 'HS_DIFF',
    minWidthNm: 120_000n,
    maxWidthNm: 260_000n,
    minClearanceNm: 180_000n,
    maxLengthNm: 80_000_000n,
    maxVias: 2,
    maxSkewPs: 2.0,
    targetZ0Ohm: 50,
    z0TolerancePct: 10,
    allowedLayers: new Set(['F.Cu', 'B.Cu']),
  });
  cm.registerNetOverride('NET_0', {
    netClass: 'HS_DIFF',
    minWidthNm: 100_000n,
    maxWidthNm: 260_000n,
    minClearanceNm: 100_000n,
    maxLengthNm: 80_000_000n,
    maxVias: 1, // Plant 1 override violation on NET_0!
    maxSkewPs: 2.0,
    targetZ0Ohm: 50,
    z0TolerancePct: 10,
    allowedLayers: new Set(['F.Cu', 'B.Cu']),
  });

  const nets = [];
  for (let i = 0; i < 5000; i += 1) {
    nets.push({
      netName: `NET_${i}`,
      netClass: i % 10 === 0 ? 'HS_DIFF' : 'DEFAULT',
      widthNm: i === 100 ? 80_000n : i === 101 ? 1_200_000n : 200_000n,
      clearanceNm: i === 102 ? 90_000n : 200_000n,
      lengthNm: i === 103 ? 150_000_000n : 40_000_000n,
      viaCount: i === 0 ? 2 : i === 104 ? 6 : 1,
      skewPs: i === 110 ? 3.5 : 0.4,
      measuredZ0Ohm: i === 120 ? 60.0 : 50.0,
      layer: i === 130 ? 'In1.Cu' : 'F.Cu',
    });
  }

  // Warm once + measure strictly
  cm.evaluateAll(nets);
  const report = cm.evaluateAll(nets);
  assert.equal(report.evaluatedCount, 5000);
  assert.equal(report.violationsByCode.WIDTH_BELOW_MIN, 1);
  assert.equal(report.violationsByCode.WIDTH_ABOVE_MAX, 1);
  assert.equal(report.violationsByCode.CLEARANCE_BELOW_MIN, 1);
  assert.equal(report.violationsByCode.LENGTH_ABOVE_MAX, 1);
  assert.equal(report.violationsByCode.VIA_COUNT_EXCEEDED, 2); // NET_0 override + NET_104
  assert.equal(report.violationsByCode.SKEW_EXCEEDED, 1);
  assert.equal(report.violationsByCode.IMPEDANCE_OUT_OF_TOL, 1);
  assert.equal(report.violationsByCode.LAYER_FORBIDDEN, 1);
  assert.equal(report.violationCount, 9);
  assert.ok(report.elapsedMs < 16.0, `Constraint Manager took ${report.elapsedMs.toFixed(2)} ms (>= 16 ms budget)`);
  assert.equal(report.within16msBudget, true);
});
