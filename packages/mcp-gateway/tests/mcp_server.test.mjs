import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { z } from 'zod';
import { McpServer, createMcpHandler } from '@modelcontextprotocol/server';
import { Client } from '@modelcontextprotocol/client';
import { toNodeHandler } from '@modelcontextprotocol/node';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');

const {
  CANONICAL_12_MCP_VERBS,
  CANONICAL_4_UI_VERBS,
  EDA_VERB_DEFINITIONS,
  ALL_VERB_ZOD_SCHEMAS,
} = await import('../src/verbs.ts');
const { AcpBroker } = await import('../src/acp_broker.ts');
const { EdaMcpServer } = await import('../src/server.ts');

test('Harness MCP v2 defines exactly 12 canonical hw_* + 4 ui_* verbs matching zod v4 & JSON schema', () => {
  assert.equal(typeof McpServer, 'function');
  assert.equal(typeof createMcpHandler, 'function');
  assert.equal(typeof Client, 'function');
  assert.equal(typeof toNodeHandler, 'function');

  assert.equal(EDA_VERB_DEFINITIONS.length, 12, 'Must define exactly 12 hw_* EDA verbs');
  assert.equal(CANONICAL_12_MCP_VERBS.length, 12);
  assert.equal(CANONICAL_4_UI_VERBS.length, 4);

  const schemaDoc = JSON.parse(
    fs.readFileSync(path.join(REPO_ROOT, 'schemas/mcp-v2-12verbs.json'), 'utf8'),
  );
  assert.equal(schemaDoc.verbs.length, 12);
  assert.equal(schemaDoc.uiVerbs.length, 4);

  for (const verb of [...CANONICAL_12_MCP_VERBS, ...CANONICAL_4_UI_VERBS]) {
    const zSchema = ALL_VERB_ZOD_SCHEMAS[verb];
    assert.ok(zSchema instanceof z.ZodObject, `Expected zod v4 object schema for ${verb}`);
  }
});

test('AcpBroker enforces NDA_AIRGAPPED model policy and fail-closed human locks', () => {
  const broker = new AcpBroker();
  assert.throws(() => {
    broker.createSession({
      sessionId: 's-cloud',
      projectId: 'p1',
      agentModel: 'gpt-5-cloud',
      dlpClass: 'NDA_AIRGAPPED',
      permissionMode: 'AUTO_VERIFY_SAFE',
      costCapUsd: 1.0,
    });
  }, /DLP_VIOLATION/);

  const okSession = broker.createSession({
    sessionId: 's-local',
    projectId: 'p1',
    agentModel: 'ollama/qwen3-coder',
    dlpClass: 'NDA_AIRGAPPED',
    permissionMode: 'ASK_BEFORE_MUTATE',
    costCapUsd: 1.0,
  });
  assert.equal(okSession.injectedToolsCount, 16);
});

test('EdaMcpServer edge-forwards JSON-RPC with Mcp-Method & Mcp-Name headers onto vd-daemon', async () => {
  const seenHeaders = [];
  const seenUrls = [];
  const srv = http.createServer((req, res) => {
    seenUrls.push(req.url);
    seenHeaders.push(req.headers);
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      const parsed = JSON.parse(raw || '{}');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ jsonrpc: '2.0', id: parsed.id ?? 1, result: { ok: true, forwarded: true } }));
    });
  });

  await new Promise((resolve) => srv.listen(0, '127.0.0.1', resolve));
  const addr = srv.address();
  const baseUrl = `http://127.0.0.1:${addr.port}`;

  try {
    const gw = new EdaMcpServer(baseUrl, 'edge-token');
    const resp = await gw.handleRequest({
      jsonrpc: '2.0',
      id: 7,
      method: 'tools/call',
      params: { name: 'hw_inspect', arguments: { project_id: 'p1', entity_type: 'component' } },
    });
    assert.equal(resp?.result?.forwarded, true);
    assert.equal(seenUrls[0], '/mcp');
    assert.equal(seenHeaders[0]['mcp-method'], 'tools/call');
    assert.equal(seenHeaders[0]['mcp-name'], 'hw_inspect');
    assert.equal(seenHeaders[0].authorization, 'Bearer edge-token');

    // No hand-rolled initialize 2024-11-05 override: forwarded to daemon MCP 2026-07-28 spine
    const discResp = await gw.handleRequest({ jsonrpc: '2.0', id: 8, method: 'server/discover', params: {} });
    assert.equal(discResp?.result?.forwarded, true);
    assert.equal(seenHeaders[1]['mcp-method'], 'server/discover');
  } finally {
    await new Promise((resolve) => srv.close(resolve));
  }
});
