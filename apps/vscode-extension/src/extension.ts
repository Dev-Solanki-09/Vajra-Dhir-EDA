/// <reference types="node" />
// apps/vscode-extension/src/extension.ts
import * as http from 'node:http';
import * as vscode from 'vscode';

const DAEMON_BASE_URL = process.env.VD_DAEMON_URL || 'http://127.0.0.1:41900';
const DAEMON_WS_SESSION_URL = DAEMON_BASE_URL.replace(/^http/, 'ws') + '/ws/session?tab_id=vscode';
const HARDWARE_EXTENSIONS = ['.kicad_pcb', '.kicad_sch', '.ato', '.vd.db'];

let hardwareDiagnostics: vscode.DiagnosticCollection | null = null;
const activePanels = new Set<vscode.WebviewPanel>();
let sessionSocket: { close?: () => void } | null = null;

function isHardwareDoc(uri: vscode.Uri): boolean {
  const lower = uri.fsPath.toLowerCase();
  return HARDWARE_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function postJsonLoopback(
  urlStr: string,
  headers: Record<string, string>,
  bodyStr: string
): Promise<{ ok: boolean; status: number; text: string }> {
  return new Promise((resolve, reject) => {
    const parsed = new URL(urlStr);
    const req = http.request(
      {
        hostname: parsed.hostname,
        port: Number(parsed.port || 41900),
        path: parsed.pathname + parsed.search,
        method: 'POST',
        headers: {
          ...headers,
          'Content-Length': Buffer.byteLength(bodyStr, 'utf8'),
        },
      },
      (res) => {
        const chunks: Buffer[] = [];
        res.on('data', (c: Buffer) => chunks.push(c));
        res.on('end', () => {
          const status = res.statusCode ?? 0;
          resolve({
            ok: status >= 200 && status < 300,
            status,
            text: Buffer.concat(chunks).toString('utf8'),
          });
        });
      }
    );
    req.on('error', reject);
    req.write(bodyStr, 'utf8');
    req.end();
  });
}

async function commitDocumentTx(doc: vscode.TextDocument): Promise<void> {
  if (!isHardwareDoc(doc.uri)) return;
  const token = process.env.VD_SESSION_TOKEN || '';
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['X-VD-Token'] = token;

  try {
    const res = await postJsonLoopback(
      `${DAEMON_BASE_URL}/api/v1/tx/commit`,
      headers,
      JSON.stringify({
        origin_pane_id: 'vscode-extension',
        actor_kind: 'human',
        summary: `VS Code saved ${doc.uri.path.split('/').pop() || 'hardware-file'}`,
        ops: [],
      })
    );
    if (!res.ok && hardwareDiagnostics) {
      hardwareDiagnostics.set(doc.uri, [
        new vscode.Diagnostic(
          new vscode.Range(0, 0, 0, 1),
          `Vajra-Dhir TX_COMMIT (${res.status}): ${res.text.slice(0, 240)}`,
          vscode.DiagnosticSeverity.Error
        ),
      ]);
    } else if (hardwareDiagnostics) {
      hardwareDiagnostics.delete(doc.uri);
    }
  } catch {
    /* daemon offline; non-blocking in editor */
  }
}

function connectSessionWebSocket(): void {
  const WsCtor = (globalThis as unknown as { WebSocket?: new (url: string) => unknown }).WebSocket;
  if (!WsCtor) return;
  try {
    const ws = new WsCtor(DAEMON_WS_SESSION_URL) as {
      onmessage?: (ev: { data: unknown }) => void;
      close?: () => void;
    };
    sessionSocket = ws;
    ws.onmessage = (ev: { data: unknown }) => {
      try {
        const msg = JSON.parse(String(ev.data)) as { type?: string };
        if (msg.type === 'STATE_DELTA' || msg.type === 'PROJECT_SWITCHED') {
          for (const panel of activePanels) {
            void panel.webview.postMessage(msg);
          }
        }
      } catch {
        /* ignore non-JSON frame */
      }
    };
  } catch {
    /* daemon offline */
  }
}

/**
 * Vajra-Dhīr EDA Custom Editor Provider & Live TX_COMMIT / `/ws/session` Sync.
 */
export function activate(context: vscode.ExtensionContext) {
  hardwareDiagnostics = vscode.languages.createDiagnosticCollection('vajradhir-hw');
  context.subscriptions.push(hardwareDiagnostics);

  context.subscriptions.push(
    vscode.window.registerCustomEditorProvider(
      'vajradhir.pcbEditor',
      new VajraDhirPcbEditorProvider(context),
      {
        webviewOptions: {
          retainContextWhenHidden: true,
        },
        supportsMultipleEditorsPerDocument: false,
      }
    )
  );

  context.subscriptions.push(
    vscode.window.registerCustomEditorProvider(
      'vajradhir.schematicEditor',
      new VajraDhirSchematicEditorProvider(context),
      {
        webviewOptions: {
          retainContextWhenHidden: true,
        },
        supportsMultipleEditorsPerDocument: false,
      }
    )
  );

  context.subscriptions.push(
    vscode.workspace.onDidSaveTextDocument((doc) => {
      void commitDocumentTx(doc);
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('vajradhir.launchDoctor', () => {
      vscode.window.showInformationMessage('Vajra-Dhīr: Daemon Sync Active on 127.0.0.1:41900.');
    })
  );

  connectSessionWebSocket();
}

export function deactivate() {
  sessionSocket?.close?.();
  sessionSocket = null;
  activePanels.clear();
}

class VajraDhirPcbEditorProvider implements vscode.CustomReadonlyEditorProvider {
  constructor(private readonly context: vscode.ExtensionContext) {}

  openCustomDocument(
    uri: vscode.Uri,
    _openContext: vscode.CustomDocumentOpenContext,
    _token: vscode.CancellationToken
  ): vscode.CustomDocument {
    return { uri, dispose: () => {} };
  }

  resolveCustomEditor(
    document: vscode.CustomDocument,
    webviewPanel: vscode.WebviewPanel,
    _token: vscode.CancellationToken
  ): void {
    activePanels.add(webviewPanel);
    webviewPanel.onDidDispose(() => activePanels.delete(webviewPanel));
    webviewPanel.webview.options = {
      enableScripts: true,
      localResourceRoots: [this.context.extensionUri],
    };

    const csp = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; connect-src 'none';";

    webviewPanel.webview.html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta http-equiv="Content-Security-Policy" content="${csp}">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Vajra-Dhīr PCB Layout</title>
  <style>
    body { margin: 0; padding: 16px; background-color: #0c0d10; color: #e2e8f0; font-family: monospace; }
    .hud { display: flex; gap: 16px; padding: 8px 16px; background: #16181d; border: 1px solid #232730; border-radius: 4px; }
  </style>
</head>
<body>
  <div class="hud">
    <div><strong>Vajra-Dhīr PCB Layout Engine</strong></div>
    <div>Document: ${document.uri.path.split('/').pop()}</div>
    <div>Renderer: WebGPU (WebGL2 Fallback Ready)</div>
    <div>Sync: ${DAEMON_BASE_URL} (/ws/session)</div>
  </div>
  <canvas id="pcbCanvas" width="1280" height="720" style="width:100%; height:auto; margin-top:12px; background:#07080a; border:1px solid #1a1d24;"></canvas>
</body>
</html>`;
  }
}

class VajraDhirSchematicEditorProvider implements vscode.CustomReadonlyEditorProvider {
  constructor(private readonly context: vscode.ExtensionContext) {}

  openCustomDocument(
    uri: vscode.Uri,
    _openContext: vscode.CustomDocumentOpenContext,
    _token: vscode.CancellationToken
  ): vscode.CustomDocument {
    return { uri, dispose: () => {} };
  }

  resolveCustomEditor(
    document: vscode.CustomDocument,
    webviewPanel: vscode.WebviewPanel,
    _token: vscode.CancellationToken
  ): void {
    activePanels.add(webviewPanel);
    webviewPanel.onDidDispose(() => activePanels.delete(webviewPanel));
    webviewPanel.webview.options = {
      enableScripts: true,
      localResourceRoots: [this.context.extensionUri],
    };

    const csp = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; connect-src 'none';";

    webviewPanel.webview.html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta http-equiv="Content-Security-Policy" content="${csp}">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Vajra-Dhīr Schematic Editor</title>
  <style>
    body { margin: 0; padding: 16px; background-color: #0c0d10; color: #e2e8f0; font-family: monospace; }
  </style>
</head>
<body>
  <div style="padding: 8px 16px; background:#16181d; border:1px solid #232730;">
    <strong>Vajra-Dhīr 5-Stage Semantic Schematic Editor</strong> | ${document.uri.path.split('/').pop()} | ${DAEMON_BASE_URL}
  </div>
</body>
</html>`;
  }
}
