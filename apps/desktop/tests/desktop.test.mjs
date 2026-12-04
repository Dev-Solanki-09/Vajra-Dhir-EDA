import test from 'node:test';
import assert from 'node:assert/strict';
import { THEME } from '../src/theme.ts';

function hexToRgb(hex) {
  const clean = hex.replace('#', '');
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

function relativeLuminance([r, g, b]) {
  const [rs, gs, bs] = [r, g, b].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * rs + 0.7152 * gs + 0.0722 * bs;
}

function contrastRatio(fgHex, bgHex) {
  const l1 = relativeLuminance(hexToRgb(fgHex));
  const l2 = relativeLuminance(hexToRgb(bgHex));
  const hi = Math.max(l1, l2);
  const lo = Math.min(l1, l2);
  return (hi + 0.05) / (lo + 0.05);
}

test('Shipped THEME in apps/desktop/src/theme.ts meets WCAG AA contrast and layer distinctness', () => {
  assert.ok(THEME?.colors?.bg, 'Missing THEME.colors.bg');
  assert.ok(THEME?.typography?.fontMono.includes('monospace'), 'Monospace typography must be configured');

  // Primary readable text and semantic indicators on dark background must pass WCAG AA (>= 4.5:1)
  for (const [token, hex] of [
    ['text', THEME.colors.text],
    ['textMuted', THEME.colors.textMuted],
    ['cyan', THEME.colors.cyan],
    ['emerald', THEME.colors.emerald],
    ['amber', THEME.colors.amber],
  ]) {
    const cr = contrastRatio(hex, THEME.colors.bg);
    assert.ok(
      cr >= 4.5,
      `THEME.colors.${token} (${hex}) vs bg (${THEME.colors.bg}) contrast=${cr.toFixed(2)} < 4.5`
    );
  }

  // Layer palette entries must be mutually distinct colors
  const layerColors = Object.values(THEME.colors.layers);
  assert.equal(new Set(layerColors).size, layerColors.length, 'PCB layer colors must be distinct');
});
