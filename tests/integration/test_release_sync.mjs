import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { verifyReleaseSync } from '../../scripts/check-release-sync.mjs';

test('verifyReleaseSync succeeds on repository root', () => {
  const res = verifyReleaseSync();
  assert.equal(res.ok, true, `Unexpected release sync errors: ${res.errs.join('; ')}`);
});

test('verifyReleaseSync fails loudly when only VERSION is changed', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'vd-ver-sync-'));
  try {
    const copyList = [
      'VERSION',
      'package.json',
      'pyproject.toml',
      'Cargo.toml',
      'capabilities.json',
      'README.md',
      'apps/tauri-shell/package.json',
      'apps/tauri-shell/src-tauri/tauri.conf.json',
      'apps/tauri-shell/src-tauri/Cargo.toml',
      'registry/ecosystem.lock.json',
      'docs/ARCHITECTURE.md',
      'docs/CLAIMS_REGISTER.md',
      'docs/THREAT_MODEL.md',
      'docs/VERIFICATION.md',
      'docs/RELEASE_NOTES.md',
    ];
    const repoRoot = path.resolve('.');
    for (const rel of copyList) {
      const src = path.join(repoRoot, rel);
      const dst = path.join(tmp, rel);
      fs.mkdirSync(path.dirname(dst), { recursive: true });
      fs.copyFileSync(src, dst);
    }
    fs.writeFileSync(path.join(tmp, 'VERSION'), '9.9.9\n', 'utf8');
    const res = verifyReleaseSync(tmp);
    assert.equal(res.ok, false, 'Changing only VERSION must fail release sync');
    assert.ok(res.errs.some((e) => e.includes('package.json')), 'Expected package.json mismatch error');
    assert.ok(res.errs.some((e) => e.includes('Cargo.toml')), 'Expected Cargo.toml mismatch error');
    assert.ok(res.errs.some((e) => e.includes('README.md')), 'Expected README.md mismatch error');
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
