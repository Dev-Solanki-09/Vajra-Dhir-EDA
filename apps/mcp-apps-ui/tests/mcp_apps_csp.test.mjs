import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { z } from 'zod';
import { McpUiResourceCspSchema, RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');

const {
  MCP_UI_APP_REGISTRY,
  buildCompliantMcpAppCsp,
  buildSingleFileAppHtml,
  UI_APP_PAYLOAD_SCHEMAS,
} = await import('../src/mcpAppRegistry.ts');

const EXPECTED_URIS = [
  'ui://vajra/violet-ghost-diff',
  'ui://vajra/bode-and-waveform',
  'ui://vajra/hotspot-inspector',
  'ui://vajra/bom-tradeoff-picker',
  'ui://vajra/tradeoff-matrix',
];

test('All 5 ui:// MCP Apps validate with ext-apps v2 + zod v4 and compliant sandbox CSP', () => {
  assert.equal(RESOURCE_MIME_TYPE, 'text/html;profile=mcp-app');
  assert.equal(MCP_UI_APP_REGISTRY.length, 5);

  for (const uri of EXPECTED_URIS) {
    const entry = MCP_UI_APP_REGISTRY.find((a) => a.uri === uri);
    assert.ok(entry, `Missing registered ui:// app ${uri}`);
    assert.equal(entry.mimeType, 'text/html;profile=mcp-app');
    assert.equal(entry.renderer, 'always');

    const schema = UI_APP_PAYLOAD_SCHEMAS[uri];
    assert.ok(schema instanceof z.ZodObject, `Missing zod v4 payload schema for ${uri}`);

    const parsedCsp = McpUiResourceCspSchema.parse(entry.csp);
    assert.deepEqual(parsedCsp.connectDomains, []);
    assert.deepEqual(parsedCsp.resourceDomains, []);

    const { html, cspHeader, scriptSha256 } = buildSingleFileAppHtml(uri);
    assert.ok(html.includes('<!doctype html>'), `${uri} must emit full single-file HTML`);
    assert.ok(html.includes('<script>'), `${uri} must include inline single-file script`);
    assert.ok(scriptSha256.startsWith("'sha256-"), `${uri} must compute SHA-256 hash for inline script`);

    assert.ok(cspHeader.includes("connect-src 'none'"));
    assert.ok(cspHeader.includes("frame-src 'none'"));
    assert.ok(cspHeader.includes("object-src 'none'"));
    assert.ok(cspHeader.includes("base-uri 'self'"));
    assert.ok(cspHeader.includes(scriptSha256), 'CSP script-src must allow the per-bundle SHA-256 hash');
    assert.ok(
      !cspHeader.includes("default-src 'none'"),
      'Must NOT use literal default-src none which breaks single-file inline scripts/styles',
    );
  }

  // Confirm helper builds strict CSP directly
  const sample = buildCompliantMcpAppCsp("'sha256-abc='");
  assert.ok(sample.includes("script-src 'sha256-abc='"));
  assert.ok(sample.includes("connect-src 'none'"));
});

test('uiControlBridge multiplexes onto /ws/session with zero duplicate WebSockets', () => {
  const bridgeSrc = fs.readFileSync(
    path.join(REPO_ROOT, 'apps/workstation/src/store/uiControlBridge.ts'),
    'utf8',
  );
  assert.ok(bridgeSrc.includes('registerSessionUiRpcHandler'));
  assert.ok(!bridgeSrc.includes('new WebSocket('), 'uiControlBridge must NOT open a second WebSocket');
  assert.ok(!bridgeSrc.includes('/ws/ui-control'), 'Must NOT connect to legacy /ws/ui-control');
  assert.ok(bridgeSrc.includes('ui_capture_viewport'));
  assert.ok(bridgeSrc.includes('1280'));
});

test('WorkstationDockPanels configures renderer: always for ui:// MCP App panels', () => {
  const dockSrc = fs.readFileSync(
    path.join(REPO_ROOT, 'apps/workstation/src/studio/WorkstationDockPanels.tsx'),
    'utf8',
  );
  assert.ok(dockSrc.includes("renderer: 'always'"));
  assert.ok(dockSrc.includes('mcpAppPanel'));
});
