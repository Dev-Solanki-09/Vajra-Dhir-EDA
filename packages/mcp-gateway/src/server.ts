import * as readline from 'node:readline';

interface JsonRpcRequest {
  jsonrpc: string;
  id?: string | number | null;
  method: string;
  params?: Record<string, unknown>;
}

interface JsonRpcResponse {
  jsonrpc: '2.0';
  id?: string | number | null;
  result?: unknown;
  error?: {
    code: number;
    message: string;
    data?: unknown;
  };
}

export class EdaMcpServer {
  private rl: readline.Interface;
  private daemonUrl: string;
  private daemonToken: string;

  constructor(daemonUrl?: string, daemonToken?: string) {
    this.daemonUrl = (daemonUrl || process.env.VD_DAEMON_URL || 'http://127.0.0.1:41900').replace(/\/+$/, '');
    this.daemonToken = daemonToken || process.env.VD_DAEMON_TOKEN || '';
    this.rl = readline.createInterface({
      input: process.stdin,
      output: process.stdout,
      terminal: false,
    });
  }

  public start(): void {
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

    process.stderr.write(`Vajra-Dhīr EDA MCP v2 stdio->HTTP proxy ready (${this.daemonUrl}/api/v1/mcp/rpc).\n`);
  }

  public async handleRequest(req: JsonRpcRequest): Promise<JsonRpcResponse | null> {
    if (req.method === 'notifications/initialized') {
      return null;
    }

    if (req.method === 'initialize') {
      return {
        jsonrpc: '2.0',
        id: req.id,
        result: {
          protocolVersion: '2024-11-05',
          capabilities: {
            tools: { listChanged: true },
          },
          serverInfo: {
            name: 'vajra-dhir-mcp-gateway',
            version: '0.1.0',
          },
        },
      };
    }

    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    };
    if (this.daemonToken) {
      headers['Authorization'] = `Bearer ${this.daemonToken}`;
    }

    try {
      const res = await fetch(`${this.daemonUrl}/api/v1/mcp/rpc`, {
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
          message: `Failed to reach vd-daemon at ${this.daemonUrl}: ${err instanceof Error ? err.message : String(err)}`,
        },
      };
    }
  }
}

if (process.argv[1]?.endsWith('server.js') || process.argv[1]?.endsWith('server.ts')) {
  const server = new EdaMcpServer();
  server.start();
}
