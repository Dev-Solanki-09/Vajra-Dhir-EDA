import { z } from 'zod';
import { McpUiResourceCspSchema, RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps';

export const CORE_UI_APP_URIS = [
  'ui://vajra/violet-ghost-diff',
  'ui://vajra/bode-and-waveform',
  'ui://vajra/hotspot-inspector',
  'ui://vajra/bom-tradeoff-picker',
  'ui://vajra/tradeoff-matrix',
] as const;

export type CoreUiAppUri = (typeof CORE_UI_APP_URIS)[number];

export interface McpUiAppDescriptor {
  uri: CoreUiAppUri;
  name: string;
  title: string;
  description: string;
  mimeType: typeof RESOURCE_MIME_TYPE;
  renderer: 'always';
  csp: z.infer<typeof McpUiResourceCspSchema>;
}

export const UI_APP_PAYLOAD_SCHEMAS: Record<CoreUiAppUri, z.ZodObject<Record<string, z.ZodTypeAny>>> = {
  'ui://vajra/violet-ghost-diff': z.object({
    proposalId: z.string(),
    refdes: z.string(),
    locked: z.boolean().default(true),
    summary: z.string(),
    dxNm: z.number().int().default(0),
    dyNm: z.number().int().default(0),
  }),
  'ui://vajra/bode-and-waveform': z.object({
    signal: z.string().default('VOUT'),
    phaseMarginDeg: z.number().default(54.2),
    gainMarginDb: z.number().default(13.8),
    samples: z.array(z.number()).default([]),
  }),
  'ui://vajra/hotspot-inspector': z.object({
    refdes: z.string(),
    peakTjC: z.number(),
    ambientC: z.number().default(25),
    thermalViaCount: z.number().int().min(0).default(0),
  }),
  'ui://vajra/bom-tradeoff-picker': z.object({
    currency: z.enum(['INR', 'USD', 'EUR']).default('USD'),
    options: z
      .array(
        z.object({
          mpn: z.string(),
          unitPriceUsd: z.number().nonnegative(),
          inStockQty: z.number().int().nonnegative(),
          lifecycle: z.string(),
        }),
      )
      .default([]),
  }),
  'ui://vajra/tradeoff-matrix': z.object({
    objective: z.string().default('cost_vs_thermal'),
    candidates: z
      .array(
        z.object({
          id: z.string(),
          label: z.string(),
          costUsd: z.number().nonnegative(),
          peakTjC: z.number(),
          areaMm2: z.number().positive(),
        }),
      )
      .default([]),
  }),
};

const STRICT_EMPTY_CSP: z.infer<typeof McpUiResourceCspSchema> = McpUiResourceCspSchema.parse({
  connectDomains: [],
  resourceDomains: [],
  frameDomains: [],
  baseUriDomains: [],
});

export const MCP_UI_APP_REGISTRY: McpUiAppDescriptor[] = [
  {
    uri: 'ui://vajra/violet-ghost-diff',
    name: 'violet-ghost-diff',
    title: 'Violet Ghost Diff',
    description: 'Human approval diff for proposed changes touching locked=1 hardware entities.',
    mimeType: RESOURCE_MIME_TYPE,
    renderer: 'always',
    csp: STRICT_EMPTY_CSP,
  },
  {
    uri: 'ui://vajra/bode-and-waveform',
    name: 'bode-and-waveform',
    title: 'Bode & Waveform Viewer',
    description: 'Interactive SMPS Bode phase/gain margin and transient waveform inspection.',
    mimeType: RESOURCE_MIME_TYPE,
    renderer: 'always',
    csp: STRICT_EMPTY_CSP,
  },
  {
    uri: 'ui://vajra/hotspot-inspector',
    name: 'hotspot-inspector',
    title: 'Thermal Hotspot Inspector',
    description: 'Junction temperature and thermal-via array hotspot inspector.',
    mimeType: RESOURCE_MIME_TYPE,
    renderer: 'always',
    csp: STRICT_EMPTY_CSP,
  },
  {
    uri: 'ui://vajra/bom-tradeoff-picker',
    name: 'bom-tradeoff-picker',
    title: 'BOM Tradeoff Picker',
    description: 'Multi-currency distributor stock, lifecycle, and cost tradeoff selector.',
    mimeType: RESOURCE_MIME_TYPE,
    renderer: 'always',
    csp: STRICT_EMPTY_CSP,
  },
  {
    uri: 'ui://vajra/tradeoff-matrix',
    name: 'tradeoff-matrix',
    title: 'Pareto Tradeoff Matrix',
    description: 'Multi-objective cost vs thermal vs area Pareto front comparison matrix.',
    mimeType: RESOURCE_MIME_TYPE,
    renderer: 'always',
    csp: STRICT_EMPTY_CSP,
  },
];

// Minimal pure-TS RFC 6234 SHA-256 -> Base64 for browser + Node CSP hash computation
const SHA256_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function sha256Base64(input: string): string {
  const bytes = new TextEncoder().encode(input);
  const bitLen = bytes.length * 8;
  const padLen = ((bytes.length + 9 + 63) >> 6) << 6;
  const buf = new Uint8Array(padLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(padLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(padLen - 4, bitLen >>> 0, false);

  let h0 = 0x6a09e667;
  let h1 = 0xbb67ae85;
  let h2 = 0x3c6ef372;
  let h3 = 0xa54ff53a;
  let h4 = 0x510e527f;
  let h5 = 0x9b05688c;
  let h6 = 0x1f83d9ab;
  let h7 = 0x5be0cd19;
  const w = new Uint32Array(64);
  const ror = (x: number, n: number) => (x >>> n) | (x << (32 - n));

  for (let i = 0; i < padLen; i += 64) {
    for (let j = 0; j < 16; j += 1) w[j] = view.getUint32(i + j * 4, false);
    for (let j = 16; j < 64; j += 1) {
      const s0 = ror(w[j - 15], 7) ^ ror(w[j - 15], 18) ^ (w[j - 15] >>> 3);
      const s1 = ror(w[j - 2], 17) ^ ror(w[j - 2], 19) ^ (w[j - 2] >>> 10);
      w[j] = (w[j - 16] + s0 + w[j - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, h] = [h0, h1, h2, h3, h4, h5, h6, h7];
    for (let j = 0; j < 64; j += 1) {
      const S1 = ror(e, 6) ^ ror(e, 11) ^ ror(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + SHA256_K[j] + w[j]) >>> 0;
      const S0 = ror(a, 2) ^ ror(a, 13) ^ ror(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + temp1) >>> 0;
      d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }

  const out = new Uint8Array(32);
  const ov = new DataView(out.buffer);
  [h0, h1, h2, h3, h4, h5, h6, h7].forEach((val, idx) => ov.setUint32(idx * 4, val, false));
  let bin = '';
  for (let i = 0; i < out.length; i += 1) bin += String.fromCharCode(out[i]);
  return btoa(bin);
}

/**
 * MCP Apps-compliant sandbox CSP: forbids outbound network/frames/objects while
 * allowing the single-file inline script & style via SHA-256 hash (no literal `default-src 'none'`).
 */
export function buildCompliantMcpAppCsp(scriptSha256Token: string, styleSha256Token?: string): string {
  const styleSrc = styleSha256Token ? `style-src ${styleSha256Token}` : "style-src 'unsafe-inline'";
  return [
    "connect-src 'none'",
    "frame-src 'none'",
    "object-src 'none'",
    "base-uri 'self'",
    `script-src ${scriptSha256Token}`,
    styleSrc,
  ].join('; ');
}

export function buildSingleFileAppHtml(uri: CoreUiAppUri): {
  uri: CoreUiAppUri;
  html: string;
  cspHeader: string;
  scriptSha256: string;
  styleSha256: string;
} {
  const meta = MCP_UI_APP_REGISTRY.find((a) => a.uri === uri);
  if (!meta) throw new Error(`Unknown MCP App URI: ${uri}`);

  const styleBody =
    'body{margin:0;padding:12px;background:#0b0c10;color:#e2e8f0;font:12px/1.4 ui-monospace,Consolas,monospace}' +
    '.card{border:1px solid #1f2430;background:#141b29;border-radius:6px;padding:12px}' +
    '.title{color:#38bdf8;font-weight:600;margin:0 0 6px}';
  const scriptBody =
    `window.__VD_MCP_APP__=${JSON.stringify({ uri: meta.uri, name: meta.name, title: meta.title })};` +
    "const root=document.getElementById('app');" +
    "if(root){root.dataset.ready='true';}";

  const scriptSha256 = `'sha256-${sha256Base64(scriptBody)}'`;
  const styleSha256 = `'sha256-${sha256Base64(styleBody)}'`;
  const cspHeader = buildCompliantMcpAppCsp(scriptSha256, styleSha256);

  const html =
    `<!doctype html><html lang="en"><head><meta charset="utf-8">` +
    `<meta http-equiv="Content-Security-Policy" content="${cspHeader}">` +
    `<title>${meta.title}</title><style>${styleBody}</style></head>` +
    `<body><main id="app" class="card" data-uri="${meta.uri}">` +
    `<h1 class="title">${meta.title}</h1><p>${meta.description}</p></main>` +
    `<script>${scriptBody}</script></body></html>`;

  return { uri, html, cspHeader, scriptSha256, styleSha256 };
}
