import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');

const { PluginRegistry } = await import('../src/plugins/PluginRegistry.ts');

test('PluginRegistry enforces requested ∩ policy_granted and supports hot register/unload', () => {
  const reg = new PluginRegistry(['hw.inspect', 'calc.pure', 'ui.panel', 'command.register']);
  const events = [];
  const off = reg.onChange((ev) => events.push(ev));

  const rec = reg.register({
    id: 'trace-impedance-calc',
    version: '1.0.0',
    runtime: 'python-worker',
    capabilities: ['calc.pure', 'hw.inspect', 'fs.write', 'net.egress'],
    contributions: {
      tools: [{ name: 'plugin_trace_impedance_calc', description: 'Compute 50-ohm microstrip width' }],
      commands: [{ id: 'plugin.trace_impedance.open', label: 'Plugin: Trace Impedance Calculator' }],
      panels: [{ id: 'main', title: 'Trace Impedance Calculator' }],
    },
  });

  assert.deepEqual(rec.grantedCapabilities, ['calc.pure', 'hw.inspect']);
  assert.deepEqual(rec.deniedCapabilities, ['fs.write', 'net.egress']);
  assert.equal(reg.list().length, 1);
  assert.equal(reg.getCommands().length, 1);
  assert.equal(reg.getPanels()[0].renderer, 'always');
  assert.equal(events.at(-1)?.type, 'registered');
  assert.equal(events.at(-1)?.notification, 'notifications/tools/list_changed');

  const unloaded = reg.unload('trace-impedance-calc');
  assert.equal(unloaded, true);
  assert.equal(reg.list().length, 0);
  assert.equal(reg.getCommands().length, 0);
  assert.equal(events.at(-1)?.type, 'unloaded');
  assert.equal(events.at(-1)?.notification, 'notifications/tools/list_changed');
  off();
});

test('Two reference plugins ship under plugins/ with valid manifests and zero egress', () => {
  const calcManifest = JSON.parse(
    fs.readFileSync(path.join(REPO_ROOT, 'plugins/trace-impedance-calc/vd-plugin.json'), 'utf8'),
  );
  assert.equal(calcManifest.id, 'trace-impedance-calc');
  assert.equal(calcManifest.runtime, 'python-worker');
  assert.ok(fs.existsSync(path.join(REPO_ROOT, 'plugins/trace-impedance-calc/worker.py')));

  const bomManifest = JSON.parse(
    fs.readFileSync(path.join(REPO_ROOT, 'plugins/bom-cost-auditor/vd-plugin.json'), 'utf8'),
  );
  assert.equal(bomManifest.id, 'bom-cost-auditor');
  assert.equal(bomManifest.runtime, 'ui-app');
  const html = fs.readFileSync(path.join(REPO_ROOT, 'plugins/bom-cost-auditor/app.html'), 'utf8');
  assert.ok(html.includes("connect-src 'none'"));
  assert.ok(!html.includes("default-src 'none'"));

  const paletteSrc = fs.readFileSync(
    path.join(REPO_ROOT, 'apps/workstation/src/commands/paletteRegistry.ts'),
    'utf8',
  );
  assert.ok(paletteSrc.includes('getDynamicPluginPaletteCommands'));
});
