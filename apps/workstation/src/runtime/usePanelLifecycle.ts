import { useEffect } from 'react';

export interface PanelLifecycleApi {
  onDidVisibilityChange?: (cb: (ev: { isVisible: boolean }) => void) => { dispose: () => void };
  onDidDimensionsChange?: (cb: (ev: { width: number; height: number }) => void) => { dispose: () => void };
}

export function isValidPanelDimensions(width: number, height: number): boolean {
  return Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0;
}

export function usePanelLifecycle(
  api: PanelLifecycleApi | null | undefined,
  onResize: (width: number, height: number) => void,
  onVisibility?: (isVisible: boolean) => void
): void {
  useEffect(() => {
    if (!api) return;
    let rafId: number | null = null;

    const dimSub = api.onDidDimensionsChange?.((ev) => {
      if (!isValidPanelDimensions(ev.width, ev.height)) return;
      if (rafId !== null && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(rafId);
      }
      if (typeof requestAnimationFrame === 'function') {
        rafId = requestAnimationFrame(() => {
          rafId = null;
          onResize(ev.width, ev.height);
        });
      } else {
        onResize(ev.width, ev.height);
      }
    });

    const visSub = api.onDidVisibilityChange?.((ev) => {
      onVisibility?.(Boolean(ev.isVisible));
    });

    return () => {
      if (rafId !== null && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(rafId);
      }
      dimSub?.dispose();
      visSub?.dispose();
    };
  }, [api, onResize, onVisibility]);
}
