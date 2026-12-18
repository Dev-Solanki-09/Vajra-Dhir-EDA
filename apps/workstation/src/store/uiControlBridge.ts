import { registerSessionUiRpcHandler, useDesignStore } from './useDesignStore';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { CLIENT_EDA_COMMANDS, WorkspaceId } from '../commandBus';

export interface UiControlCallbacks {
  getWorkspace: () => WorkspaceId;
  setWorkspace: (w: WorkspaceId) => void;
  focusPanel: (panelId: string) => boolean;
  listPanels: () => string[];
}

let bridgeStarted = false;
let uiCallbacks: UiControlCallbacks | null = null;

export function registerUiControlCallbacks(cbs: UiControlCallbacks): void {
  uiCallbacks = cbs;
}

export function startUiControlBridge(): void {
  if (bridgeStarted || typeof window === 'undefined') return;
  bridgeStarted = true;

  registerSessionUiRpcHandler(async (req) => {
    if (!req.id || !req.method) return null;
    const params = req.params ?? {};
    let result: Record<string, unknown> = { ok: false };

    if (req.method === 'ui_get_state') {
      const st = useDesignStore.getState();
      const probe = globalCrossProbeBus.getSnapshot();
      result = {
        ok: true,
        workspace: uiCallbacks?.getWorkspace() ?? 'pcb_layout',
        panels: uiCallbacks?.listPanels() ?? [],
        revId: st.revId,
        selectedRefdes: probe.selection.entityIds,
        entityCount: Object.keys(st.entitiesByRefdes).length,
      };
    } else if (req.method === 'ui_navigate') {
      const panelId = params.panelId ? String(params.panelId) : '';
      const wsTarget = params.workspace ? (String(params.workspace) as WorkspaceId) : null;
      let focused = false;
      if (wsTarget && uiCallbacks) uiCallbacks.setWorkspace(wsTarget);
      if (panelId && uiCallbacks) focused = uiCallbacks.focusPanel(panelId);
      result = {
        ok: true,
        workspace: uiCallbacks?.getWorkspace() ?? wsTarget,
        panelId,
        focused,
      };
    } else if (req.method === 'ui_capture_viewport') {
      const st = useDesignStore.getState();
      const maxWidthPx = Math.min(1280, Math.max(64, Number(params.maxWidthPx ?? 1280)));
      const scale = window.innerWidth > maxWidthPx ? maxWidthPx / window.innerWidth : 1;
      const vw = Math.min(1280, Math.round(window.innerWidth * scale));
      const vh = Math.round(window.innerHeight * scale);
      let pngDataUrl: string | null = null;
      const canvasEl = document.querySelector('canvas');
      if (canvasEl instanceof HTMLCanvasElement) {
        try {
          pngDataUrl = canvasEl.toDataURL('image/png');
        } catch {
          pngDataUrl = null;
        }
      }
      result = {
        ok: true,
        workspace: uiCallbacks?.getWorkspace() ?? 'pcb_layout',
        revId: st.revId,
        viewportWidth: vw,
        viewportHeight: vh,
        maxWidthPx,
        mimeType: 'image/png',
        pngDataUrl,
      };
    } else if (req.method === 'ui_execute_command') {
      const cmdId = String(params.commandId ?? '');
      const cmd = CLIENT_EDA_COMMANDS.find((c) => c.id === cmdId);
      if (cmd) {
        await cmd.run(params.args ?? {}, 'human');
        result = { ok: true, commandId: cmdId };
      } else {
        result = { ok: false, error: `Unknown command '${cmdId}'` };
      }
    }
    return result;
  });

  useDesignStore.getState().connectSyncChannels();
}
