/**
 * packages/mcp-gateway/src/server.ts
 *
 * Narrowed MCP v2 Edge Router forwarding stdio/HTTP JSON-RPC strictly to
 * Python `vd-daemon` `/mcp` (`mcp_protocol_2026.py`, protocol 2026-07-28).
 * Zero duplicate protocol parser, zero hand-rolled initialize override.
 */

import * as readline from 'node:readline';
import { createMcpHandler } from '@modelcontextprotocol/server';
import { toNodeHandler } from '@modelcontextprotocol/node';

export interface JsonRpcRequest {
  jsonrpc: string;
  id?: string | number | null;
  method: string;
  params?: Record<string, unknown>;
}

export interface JsonRpcResponse {
  jsonrpc: '2.0';
  id?: string | number | null;
  result?: unknown;
  error?: {
    code: number;
    message: string;
    data?: unknown;
  };
}

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);

function validateLoopbackDaemonUrl(rawUrl: string): string {
  const normalized = rawUrl.replace(/\/+$/, '');
  const parsed = new URL(normalized);
  if (parsed.protocol !== 'http:' || parsed.username || parsed.password || !LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
    throw new Error(`NDA_AIRGAP_VIOLATION: Non-loopback daemon URL rejected: ${rawUrl}`);
  }
  return normalized;
}

export { createMcpHandler, toNodeHandler };

export class EdaMcpServer {
  private rl: readline.Interface | null = null;
  private daemonUrl: string;
  private daemonToken: string;

  constructor(daemonUrl?: string, daemonToken?: string) {
    this.daemonUrl = validateLoopbackDaemonUrl(daemonUrl || process.env.VD_DAEMON_URL || 'http://127.0.0.1:41900');
    this.daemonToken = daemonToken || process.env.VD_DAEMON_TOKEN || '';
  }

  public start(): void {
    this.rl = readline.createInterface({
      input: process.stdin,
      output: process.stdout,
      terminal: false,
    });
    this.rl.on('line', async (line: string) => {
      const trimmed = line.trim();
      if (!trimmed) return;

      try {
        const req: JsonRpcRequest = JSON.parse(trimmed);
        const resp = await this.handleRequest(req);
        if (resp && req.id !== undefined && req.id !== null) {
          process.stdout.write(JSON.stringify(resp) + '\n');
        }
      } catch (err: unknown) {
        const errResp: JsonRpcResponse = {
          jsonrpc: '2.0',
          id: null,
          error: {
            code: -32700,
            message: `Parse error: ${err instanceof Error ? err.message : String(err)}`,
          },
        };
        process.stdout.write(JSON.stringify(errResp) + '\n');
      }
    });

    process.stderr.write(`Vajra-Dhīr EDA MCP v2 edge router ready (${this.daemonUrl}/mcp).\n`);
  }

  public async handleRequest(req: JsonRpcRequest): Promise<JsonRpcResponse | null> {
    if (req.method === 'notifications/initialized') {
      return null;
    }

    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      Accept: 'application/json, text/event-stream',
      'Mcp-Method': req.method,
    };
    const toolName = req.params && typeof req.params.name === 'string' ? req.params.name : '';
    if (toolName) {
      headers['Mcp-Name'] = toolName;
    }
    if (this.daemonToken) {
      headers.Authorization = `Bearer ${this.daemonToken}`;
    }

    try {
      const res = await fetch(`${this.daemonUrl}/mcp`, {
        method: 'POST',
        headers,
        body: JSON.stringify(req),
      });
      if (!res.ok) {
        const errText = await res.text();
        return {
          jsonrpc: '2.0',
          id: req.id,
          error: {
            code: -32000,
            message: `Daemon HTTP ${res.status}: ${errText.slice(0, 512)}`,
          },
        };
      }
      const data = (await res.json()) as JsonRpcResponse;
      if (data.id === undefined) {
        data.id = req.id;
      }
      return data;
    } catch (err: unknown) {
      return {
        jsonrpc: '2.0',
        id: req.id,
        error: {
          code: -32000,
          message: `Failed to reach vd-daemon at ${this.daemonUrl}/mcp: ${err instanceof Error ? err.message : String(err)}`,
        },
      };
    }
  }
}

if (process.argv[1]?.endsWith('server.js') || process.argv[1]?.endsWith('server.ts')) {
  const server = new EdaMcpServer();
  server.start();
}
