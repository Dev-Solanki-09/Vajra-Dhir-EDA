export const MAX_ACTIVE_WEBGL_CONTEXTS = 3;

export interface WebGLContextHandle {
  onEvict?: () => void;
  onRestore?: () => void;
  renderer?: {
    dispose?: () => void;
    forceContextLoss?: () => void;
  };
}

const activeContexts = new Map<string, WebGLContextHandle>();

function disposeHandle(handle: WebGLContextHandle | undefined): void {
  if (!handle) return;
  try {
    handle.renderer?.dispose?.();
  } catch {
    /* ignore */
  }
  try {
    handle.renderer?.forceContextLoss?.();
  } catch {
    /* ignore */
  }
  try {
    handle.onEvict?.();
  } catch {
    /* ignore */
  }
}

export function acquireWebGLContext(
  panelId: string,
  optionsOrRestore?: WebGLContextHandle | (() => void)
): boolean {
  const handle: WebGLContextHandle =
    typeof optionsOrRestore === 'function'
      ? { onRestore: optionsOrRestore }
      : (optionsOrRestore ?? {});

  if (activeContexts.has(panelId)) {
    activeContexts.delete(panelId);
    activeContexts.set(panelId, handle);
    return true;
  }

  while (activeContexts.size >= MAX_ACTIVE_WEBGL_CONTEXTS) {
    const oldestKey = activeContexts.keys().next().value;
    if (!oldestKey) break;
    const evicted = activeContexts.get(oldestKey);
    activeContexts.delete(oldestKey);
    disposeHandle(evicted);
  }

  activeContexts.set(panelId, handle);
  return true;
}

export function releaseWebGLContext(panelId: string): void {
  const handle = activeContexts.get(panelId);
  if (!handle) return;
  activeContexts.delete(panelId);
  disposeHandle(handle);
}

export function onHomeScreenEnter(): void {
  const entries = Array.from(activeContexts.entries());
  activeContexts.clear();
  for (const [, handle] of entries) {
    disposeHandle(handle);
  }
}

export function handleWebGLContextLost(
  panelId: string,
  canvas?: { addEventListener?: unknown } | null,
  onRestore?: () => void
): boolean {
  void canvas;
  const handle = activeContexts.get(panelId);
  const restore = onRestore ?? handle?.onRestore;
  if (restore) {
    restore();
    return true;
  }
  return false;
}

export function getActiveWebGLPanelIds(): string[] {
  return Array.from(activeContexts.keys());
}
