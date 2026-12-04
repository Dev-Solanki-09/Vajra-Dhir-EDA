export interface DaemonEndpointConfig {
  url: string;
  port?: number;
  token?: string;
}

interface TauriInternalsLike {
  invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
}

let cachedEndpoint: DaemonEndpointConfig | null = null;

export function resetDaemonEndpointCache(): void {
  cachedEndpoint = null;
}

export async function getDaemonEndpoint(): Promise<DaemonEndpointConfig> {
  if (cachedEndpoint) {
    return cachedEndpoint;
  }
  if (typeof window !== 'undefined') {
    const win = window as unknown as {
      __TAURI_INTERNALS__?: TauriInternalsLike;
      __TAURI__?: { core?: TauriInternalsLike };
    };
    const invoker = win.__TAURI_INTERNALS__?.invoke ?? win.__TAURI__?.core?.invoke;
    if (typeof invoker === 'function') {
      const res = (await invoker('get_daemon_endpoint')) as Partial<DaemonEndpointConfig> | null;
      if (res && typeof res.url === 'string' && res.url.length > 0) {
        cachedEndpoint = {
          url: res.url.replace(/\/+$/, ''),
          port: typeof res.port === 'number' ? res.port : undefined,
          token: typeof res.token === 'string' ? res.token : undefined,
        };
        return cachedEndpoint;
      }
    }
  }
  cachedEndpoint = { url: '' };
  return cachedEndpoint;
}

export function buildDaemonAuthHeaders(cfg?: DaemonEndpointConfig | null): Record<string, string> {
  if (cfg?.token) {
    return { 'X-VD-Token': cfg.token };
  }
  return {};
}
