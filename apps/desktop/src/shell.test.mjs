import assert from 'node:assert/strict';
import test from 'node:test';

import {
  CONTEXT_BAR_HEIGHT_PX,
  KEYMAPS,
  MENUS_14,
  NonDestructiveReconciler,
  PERSONAS_8,
  PIE_MENUS_6,
  PopoutEmitThrottler,
  THEMES,
  resolvePieSlice,
  wcagContrastRatio,
} from './shellModel.ts';

test('S6.01 defines 14 menus, 8 Alt+1..8 personas (34px context bar), 6 pie menus & dual keymaps', () => {
  assert.equal(MENUS_14.length, 14);
  assert.equal(new Set(MENUS_14.map((m) => m.id)).size, 14);
  assert.equal(PERSONAS_8.length, 8);
  assert.equal(CONTEXT_BAR_HEIGHT_PX, 34);
  PERSONAS_8.forEach((p, idx) => {
    assert.equal(p.index, idx + 1);
    assert.equal(p.shortcut, `Alt+${idx + 1}`);
    assert.equal(p.contextBarHeightPx, 34);
    assert.ok(p.panels.includes(p.activePanel), `Persona ${p.id} activePanel missing from panels`);
  });

  assert.equal(PIE_MENUS_6.length, 6);
  assert.deepEqual(
    PIE_MENUS_6.map((p) => p.trigger),
    ['Q', 'Z', '~', '.', 'Shift+S', 'Shift+A'],
  );

  // Dual keymaps differ on real KiCad vs Altium hotkeys
  assert.equal(KEYMAPS.kicad.route_track, 'X');
  assert.equal(KEYMAPS.altium.route_track, 'Ctrl+W');
  assert.equal(KEYMAPS.kicad.command_palette, 'Ctrl+Shift+P');
  assert.equal(KEYMAPS.altium.quick_open, 'Ctrl+P');
});

test('NonDestructiveReconciler keeps all panel instances alive across 80 persona switches (0 remounts)', () => {
  const rec = new NonDestructiveReconciler();
  const initialSeqByPanel = new Map();

  for (let cycle = 0; cycle < 10; cycle += 1) {
    for (const persona of PERSONAS_8) {
      const st = rec.applyPersona(persona);
      assert.equal(st.activePersonaId, persona.id);
      assert.equal(st.remountCount, 0);
      for (const [pid, panel] of st.mountedPanels.entries()) {
        assert.equal(panel.alwaysRender, true);
        if (!initialSeqByPanel.has(pid)) {
          initialSeqByPanel.set(pid, panel.instanceSeq);
        } else {
          assert.equal(panel.instanceSeq, initialSeqByPanel.get(pid), `Panel ${pid} remounted!`);
        }
      }
    }
  }
  assert.ok(rec.getState().moveToCalls > 0, 'Expected real moveTo group relocations across personas');
});

test('PieMenu resolver handles deadzone cancel & all radial sectors; Popout throttler coalesces to 30 FPS', () => {
  const pie = PIE_MENUS_6[0];
  assert.equal(resolvePieSlice(pie, 0, 0, 18), null);
  assert.equal(resolvePieSlice(pie, 10, 10, 18), null);
  assert.equal(resolvePieSlice(pie, 40, 40, 18)?.id, pie.slices[0].id);
  assert.equal(resolvePieSlice(pie, -40, 40, 18)?.id, pie.slices[1].id);
  assert.equal(resolvePieSlice(pie, -40, -40, 18)?.id, pie.slices[2].id);
  assert.equal(resolvePieSlice(pie, 40, -40, 18)?.id, pie.slices[3].id);

  const th = new PopoutEmitThrottler(30);
  const first = th.offer('popout_1:cursor', { x: 1 }, 0);
  assert.equal(first.emit, true);
  // 20 rapid updates inside 1 frame (33_333 us) coalesce cleanly
  let emittedInside = 0;
  for (let i = 2; i <= 21; i += 1) {
    if (th.offer('popout_1:cursor', { x: i }, i * 1000).emit) {
      emittedInside += 1;
    }
  }
  assert.equal(emittedInside, 0);
  const flushed = th.flushDue('popout_1:cursor', 34_000);
  assert.equal(flushed.emit, true);
  assert.deepEqual(flushed.payload, { x: 21 });
});

test('Okabe-Ito Darkroom & Daylight themes satisfy WCAG 2.1 AA/AAA contrast', () => {
  for (const mode of ['darkroom', 'daylight']) {
    const t = THEMES[mode];
    assert.ok(wcagContrastRatio(t.inkPrimary, t.surface) >= 7.0, `${mode} inkPrimary/surface below AAA`);
    assert.ok(wcagContrastRatio(t.inkMuted, t.surface) >= 4.5, `${mode} inkMuted/surface below AA`);
    assert.ok(wcagContrastRatio(t.inkPrimary, t.surfaceElevated) >= 7.0, `${mode} inkPrimary/elevated below AAA`);
    // Every Okabe-Ito accent must maintain non-trivial distinguishability (>= 3.0 UI graphic ratio)
    for (const key of ['accentBlue', 'accentOrange', 'accentVermilion', 'accentBluishGreen', 'accentSky', 'accentPurple']) {
      assert.ok(
        wcagContrastRatio(t[key], t.surface) >= 3.0,
        `${mode} ${key}=${t[key]} below WCAG 2.1 3.0:1 UI graphic contrast against ${t.surface}`,
      );
    }
  }
});

test('S6.01 strict invariants: unique menu commandIds, persona shortcuts, pie angles & throttler isolation', () => {
  const allCmds = MENUS_14.flatMap((m) => m.items.map((it) => it.commandId));
  assert.equal(new Set(allCmds).size, allCmds.length, 'Duplicate menu commandId found');
  assert.equal(new Set(PERSONAS_8.map((p) => p.shortcut)).size, 8, 'Duplicate persona shortcut found');
  assert.equal(new Set(PIE_MENUS_6.map((p) => p.trigger)).size, 6, 'Duplicate pie trigger found');

  // Exact cardinal boundaries & negative invalid inputs
  const pie = PIE_MENUS_6[0];
  assert.equal(resolvePieSlice(pie, 50, 0, 18)?.id, pie.slices[0].id);
  assert.equal(resolvePieSlice(pie, 0, 50, 18)?.id, pie.slices[1].id);
  assert.equal(resolvePieSlice(pie, -50, 0, 18)?.id, pie.slices[2].id);
  assert.equal(resolvePieSlice(pie, 0, -50, 18)?.id, pie.slices[3].id);

  assert.throws(() => new PopoutEmitThrottler(0), /INVALID_SCHEMA/);
  assert.throws(() => new PopoutEmitThrottler(-30), /INVALID_SCHEMA/);

  // Multi-channel isolation in PopoutEmitThrottler
  const th = new PopoutEmitThrottler(30);
  assert.equal(th.offer('ch_a', { v: 1 }, 0).emit, true);
  assert.equal(th.offer('ch_b', { v: 10 }, 5_000).emit, true);
  assert.equal(th.offer('ch_a', { v: 2 }, 10_000).emit, false);
  assert.equal(th.offer('ch_b', { v: 20 }, 15_000).emit, false);
  assert.equal(th.flushDue('ch_a', 34_000).emit, true);
  assert.equal(th.flushDue('ch_b', 34_000).emit, false); // only 29ms since ch_b emit!
  assert.deepEqual(th.flushDue('ch_b', 39_000), { emit: true, payload: { v: 20 } });
  // Flushing empty pending returns false
  assert.deepEqual(th.flushDue('ch_a', 100_000), { emit: false, payload: null });
});
