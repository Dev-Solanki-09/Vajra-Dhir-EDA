import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');

test('webglBudget caps active contexts <= 3 across 6 tab switches, 0 on Home, and handles context loss', async () => {
  const {
    MAX_ACTIVE_WEBGL_CONTEXTS,
    acquireWebGLContext,
    releaseWebGLContext,
    onHomeScreenEnter,
    handleWebGLContextLost,
    getActiveWebGLPanelIds,
  } = await import('../src/runtime/webglBudget.ts');

  assert.equal(MAX_ACTIVE_WEBGL_CONTEXTS, 3);
  onHomeScreenEnter();
  assert.equal(getActiveWebGLPanelIds().length, 0);

  const disposed = [];
  for (let i = 1; i <= 6; i += 1) {
    const id = `tab-${i}`;
    acquireWebGLContext(id, {
      onEvict: () => disposed.push(id),
    });
    assert.ok(getActiveWebGLPanelIds().length <= 3, `Active contexts exceeded 3 at ${id}`);
  }
  assert.equal(getActiveWebGLPanelIds().length, 3);
  assert.deepEqual(disposed, ['tab-1', 'tab-2', 'tab-3']);

  let restored = false;
  handleWebGLContextLost('tab-4', null, () => {
    restored = true;
  });
  assert.equal(restored, true);

  releaseWebGLContext('tab-4');
  assert.equal(getActiveWebGLPanelIds().length, 2);

  onHomeScreenEnter();
  assert.equal(getActiveWebGLPanelIds().length, 0);
});

test('usePanelLifecycle dimension guard ignores zero/negative dimensions', async () => {
  const { isValidPanelDimensions } = await import('../src/runtime/usePanelLifecycle.ts');
  assert.equal(isValidPanelDimensions(0, 0), false);
  assert.equal(isValidPanelDimensions(0, 200), false);
  assert.equal(isValidPanelDimensions(320, 0), false);
  assert.equal(isValidPanelDimensions(-10, 200), false);
  assert.equal(isValidPanelDimensions(320, 200), true);
});

test('TerminalPanel uses scrollback: 1000 and Tauri IPC Channel when inside Tauri', () => {
  const termTsx = fs.readFileSync(
    path.join(REPO_ROOT, 'apps/workstation/src/components/TerminalPanel.tsx'),
    'utf8',
  );
  assert.ok(termTsx.includes('scrollback: 1000'), 'TerminalPanel must configure scrollback: 1000');
  assert.ok(termTsx.includes('spawn_pty_channel'), 'TerminalPanel must support Tauri spawn_pty_channel');
});

test('Tauri shell uses portable-pty over tauri::ipc::Channel, drops pair.slave, and sets Windows JobObject', () => {
  const mainRs = fs.readFileSync(
    path.join(REPO_ROOT, 'apps/tauri-shell/src-tauri/src/main.rs'),
    'utf8',
  );
  assert.ok(mainRs.includes('tauri::ipc::Channel') || mainRs.includes('Channel<PtyOutput>'));
  assert.ok(mainRs.includes('drop(pair.slave)'), 'Must explicitly drop(pair.slave) after spawn_command');
  assert.ok(mainRs.includes('JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE'));
  assert.ok(mainRs.includes('chcp 65001'));
  assert.ok(mainRs.includes('#[cfg(windows)]') && mainRs.includes('#[cfg(unix)]'));
  assert.ok(mainRs.includes('launch_external_cad_synced'));
});

test('VS Code extension integrates live 127.0.0.1:41900 TX_COMMIT and /ws/session sync', () => {
  const extTs = fs.readFileSync(
    path.join(REPO_ROOT, 'apps/vscode-extension/src/extension.ts'),
    'utf8',
  );
  assert.ok(extTs.includes('127.0.0.1:41900'));
  assert.ok(extTs.includes('/api/v1/tx/commit'));
  assert.ok(extTs.includes('/ws/session'));
});
