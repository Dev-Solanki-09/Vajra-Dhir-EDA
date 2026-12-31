/**
 * Typed loopback-only CommandSpec client for Vajra-Dhir EDA (S4.02).
 * No non-crypto PRNG, strict 127.0.0.1/localhost URL enforcement, fail-closed errors.
 */

export interface CommandEnvelope {
  command_id: string;
  project_id: string;
  base_rev: number;
  idempotency_key: string;
  params: Record<string, unknown>;
}

export interface CommandSuccess {
  ok: true;
  command_id: string;
  new_rev: number;
  undo_tx_id?: string;
  canonical_sha256?: string;
  artifacts: string[];
  warnings: string[];
}

export interface CommandFailure {
  ok: false;
  error_code: string;
  http_status: number;
  message: string;
}

export type CommandResult = CommandSuccess | CommandFailure;

export function assertStrictLoopbackUrl(rawUrl: string): string {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    throw new Error(`ORIGIN_REJECTED: invalid URL '${rawUrl}'`);
  }
  if (parsed.protocol !== 'http:') {
    throw new Error(`ORIGIN_REJECTED: only loopback http: allowed (got ${parsed.protocol})`);
  }
  if (parsed.username !== '' || parsed.password !== '') {
    throw new Error('ORIGIN_REJECTED: userinfo forbidden in loopback daemon URL');
  }
  if (parsed.hostname !== '127.0.0.1' && parsed.hostname !== 'localhost') {
    throw new Error(`ORIGIN_REJECTED: non-loopback hostname '${parsed.hostname}'`);
  }
  if (!parsed.port) {
    throw new Error('ORIGIN_REJECTED: explicit port required for loopback daemon URL');
  }
  return `${parsed.protocol}//${parsed.hostname}:${parsed.port}`;
}

export class CommandClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private seq = 0;

  constructor(baseUrl: string, fetchImpl: typeof fetch = globalThis.fetch) {
    this.baseUrl = assertStrictLoopbackUrl(baseUrl);
    this.fetchImpl = fetchImpl;
  }

  private nextId(prefix: string): string {
    this.seq += 1;
    if (typeof globalThis.crypto !== 'undefined' && typeof globalThis.crypto.randomUUID === 'function') {
      return `${prefix}-${globalThis.crypto.randomUUID()}`;
    }
    return `${prefix}-${Date.now()}-${this.seq}`;
  }

  buildEnvelope(
    commandId: string,
    projectId: string,
    baseRev: number,
    params: Record<string, unknown> = {},
  ): CommandEnvelope {
    if (!commandId.trim() || !projectId.trim()) {
      throw new Error('INVALID_SCHEMA: commandId and projectId must be non-empty');
    }
    if (!Number.isInteger(baseRev) || baseRev < 0) {
      throw new Error('INVALID_SCHEMA: baseRev must be a non-negative integer');
    }
    return {
      command_id: commandId.trim(),
      project_id: projectId.trim(),
      base_rev: baseRev,
      idempotency_key: this.nextId('idem'),
      params,
    };
  }

  async dispatch(
    commandId: string,
    projectId: string,
    baseRev: number,
    params: Record<string, unknown> = {},
  ): Promise<CommandResult> {
    const env = this.buildEnvelope(commandId, projectId, baseRev, params);
    const resp = await this.fetchImpl(`${this.baseUrl}/api/v1/command`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(env),
    });

    let body: Record<string, unknown>;
    try {
      const parsed: unknown = await resp.json();
      if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return {
          ok: false,
          error_code: 'INVALID_JSON',
          http_status: resp.status,
          message: 'Daemon response was not a JSON object',
        };
      }
      body = parsed as Record<string, unknown>;
    } catch {
      return {
        ok: false,
        error_code: 'INVALID_JSON',
        http_status: resp.status,
        message: 'Failed to parse daemon JSON response',
      };
    }

    if (!resp.ok || body.ok !== true) {
      return {
        ok: false,
        error_code: typeof body.error_code === 'string' ? body.error_code : 'ENGINE_CRASHED',
        http_status: resp.status,
        message: typeof body.message === 'string' ? body.message : `Command failed with HTTP ${resp.status}`,
      };
    }

    return {
      ok: true,
      command_id: typeof body.command_id === 'string' ? body.command_id : env.command_id,
      new_rev: typeof body.new_rev === 'number' ? body.new_rev : baseRev,
      undo_tx_id: typeof body.undo_tx_id === 'string' ? body.undo_tx_id : undefined,
      canonical_sha256: typeof body.canonical_sha256 === 'string' ? body.canonical_sha256 : undefined,
      artifacts: Array.isArray(body.artifacts) ? body.artifacts.map(String) : [],
      warnings: Array.isArray(body.warnings) ? body.warnings.map(String) : [],
    };
  }
}
