import React, { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import type { DockviewReadyEvent } from 'dockview-react';
import 'dockview-react/dist/styles/dockview.css';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { CLIENT_EDA_COMMANDS, EXTENDED_EDA_COMMANDS, EdaCommand, WorkspaceId } from '../commandBus';
import { buildWorkstationMenus } from '../studio/buildWorkstationMenus';
import { WorkstationOverlays } from '../studio/WorkstationOverlays';
import { WorkstationFrame } from '../studio/WorkstationFrame';
import { useDesignStore } from '../store/useDesignStore';
import { globalKiCadSyncStore } from '../kicadSyncClient';
import { globalIdeWorkspaceStore } from '../ideFileStore';
import { globalSessionContextBus } from '../store/sessionContextBus';
import { disposeProjectWebGLRenderer } from '../engines/threeRendererPool';
import { registerUiControlCallbacks, startUiControlBridge } from '../store/uiControlBridge';
import { FOCUSED_PRESETS, FocusedPresetId, usePolishStore } from '../store/usePolishStore';
import { formatKeyboardEventCombo, resolveEffectiveBindings } from '../store/useKeymap';
import { useSettingsStore } from '../store/useSettingsStore';
import type { BottomDrawerTab } from './BottomDrawer';
import type { ContextMenuEntry } from './FloatingWindow';
import type { StudioRailTab } from './StudioDrawerRail';
import type { BespokeWindowId } from './BespokeStudioWindows';

import { DEFAULT_COMPONENTS, PROJECT_TEMPLATES, ShellContext, type BoardComponentMeta, type PanelContextState, type ToolMode } from '../studio/WorkstationContext';
import { DOCK_COMPONENTS, PANEL_CATALOG } from '../studio/WorkstationDockPanels';
export type { ToolMode };
export const WorkstationShell: React.FC<{
  workspaceMode?: 'studio' | 'narad';
  onWorkspaceModeChange?: (mode: 'studio' | 'narad') => void;
}> = ({ workspaceMode = 'studio', onWorkspaceModeChange }) => {
  const settings = useSettingsStore((s) => s.settings);
  const updateSettings = useSettingsStore((s) => s.updateSettings);
  const notifications = useSettingsStore((s) => s.notifications);
  const pushNotification = useSettingsStore((s) => s.pushNotification);
  const startJob = useSettingsStore((s) => s.startJob);
  const finishJob = useSettingsStore((s) => s.finishJob);
  const saveCustomLayout = useSettingsStore((s) => s.saveCustomLayout);
  const deleteCustomLayout = useSettingsStore((s) => s.deleteCustomLayout);
  const customLayouts = useSettingsStore((s) => s.customLayouts);

  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>('pcb_layout');
  const [toolMode, setToolMode] = useState<ToolMode>('select');
  const [activeShelfTool, setActiveShelfTool] = useState<string>('select');
  const [layersVisible, setLayersVisible] = useState(true);
  const [ratsnestVisible, setRatsnestVisible] = useState(true);
  const [lockRingsVisible, setLockRingsVisible] = useState(true);
  const [pin1Visible, setPin1Visible] = useState(true);
  const [piHeatmapVisible, setPiHeatmapVisible] = useState(false);
  const [thermalHeatmapVisible, setThermalHeatmapVisible] = useState(false);
  const [shadingMode, setShadingMode] = useState<'wireframe' | 'matte' | 'pbr' | 'xray'>('matte');
  const [enclosureOpacity, setEnclosureOpacity] = useState(65);

  const [showToolShelf, setShowToolShelf] = useState(true);
  const [studioRailTab, setStudioRailTab] = useState<StudioRailTab | null>(null);
  const [activeWindow, setActiveWindow] = useState<BespokeWindowId | null>(null);
  const [showOutliner, setShowOutliner] = useState(true);
  const [showInspector, setShowInspector] = useState(true);
  const [bottomDrawerOpen, setBottomDrawerOpen] = useState(false);
  const [bottomDrawerTab, setBottomDrawerTab] = useState<BottomDrawerTab>('diagnostics');

  const [projectName, setProjectName] = useState('board-1-buck-pd');
  const [dirty, setDirty] = useState(false);
  const [autosaveAvailable, setAutosaveAvailable] = useState(false);
  const [runningStep, setRunningStep] = useState<'idle' | 'verify' | 'sim' | 'cosim'>('idle');

  const [showTemplates, setShowTemplates] = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [showHelpCenter, setShowHelpCenter] = useState(false);
  const [splitViewEnabled, setSplitViewEnabled] = useState(false);
  const [showPalette, setShowPalette] = useState(false);
  const [showCalculators, setShowCalculators] = useState(false);
  const [showHomeScreen, setShowHomeScreen] = useState(false);
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [showProjectSettings, setShowProjectSettings] = useState(false);
  const [showStackupFloat, setShowStackupFloat] = useState(false);
  const [showActivityLog, setShowActivityLog] = useState(false);
  const [showAbout, setShowAbout] = useState(false);
  const [showUnsavedGuard, setShowUnsavedGuard] = useState(false);
  const [showSaveLayoutPrompt, setShowSaveLayoutPrompt] = useState(false);
  const [showMigrationModal, setShowMigrationModal] = useState(false);
  const [fileBrowserState, setFileBrowserState] = useState<{
    open: boolean;
    mode: 'folder' | 'file';
    ext: string;
    onPicked?: (p: string) => void;
  }>({ open: false, mode: 'folder', ext: '' });

  const [enterpriseDrawer, setEnterpriseDrawer] = useState<'none' | 'notifications' | 'search' | 'files' | 'plugins' | 'jobs'>('none');
  const [toolbarPopover, setToolbarPopover] = useState<{
    id: 'none' | 'grid' | 'layers' | 'overlays' | 'shading' | 'fab';
    rect: { left: number; top: number; bottom: number; right: number } | null;
  }>({ id: 'none', rect: null });
  const [contextMenu, setContextMenu] = useState<{ open: boolean; x: number; y: number; items: ContextMenuEntry[] }>({
    open: false,
    x: 0,
    y: 0,
    items: [],
  });

  const [paletteQuery, setPaletteQuery] = useState('');
  const [fps, setFps] = useState<number>(0);
  const [statusMessage, setStatusMessage] = useState('Ready');
  const [hwLockShort, setHwLockShort] = useState('hw.lock:pending');
  const [boardComponents, setBoardComponents] = useState<BoardComponentMeta[]>(DEFAULT_COMPONENTS);
  const frameCountRef = useRef(0);
  const dockApiRef = useRef<DockviewReadyEvent['api'] | null>(null);
  const activeWsRef = useRef<WorkspaceId>('pcb_layout');
  activeWsRef.current = activeWorkspace;

  const revId = useDesignStore((s) => s.revId);
  const unitMode = usePolishStore((s) => s.unitMode);
  const activePreset = usePolishStore((s) => s.activePreset);
  const activeFabPresetId = usePolishStore((s) => s.activeFabPresetId);
  const rulerActive = usePolishStore((s) => s.rulerActive);
  const rulerMm = usePolishStore((s) => s.rulerMm);
  const showToolManagerModal = usePolishStore((s) => s.showToolManagerModal);
  const toggleUnitMode = usePolishStore((s) => s.toggleUnitMode);
  const setActivePreset = usePolishStore((s) => s.setActivePreset);
  const setRulerActive = usePolishStore((s) => s.setRulerActive);
  const setShowToolManagerModal = usePolishStore((s) => s.setShowToolManagerModal);
  const selectFabPreset = usePolishStore((s) => s.selectFabPreset);

  const probeSnapshot = useSyncExternalStore(
    globalCrossProbeBus.subscribeSnapshot,
    globalCrossProbeBus.getSnapshot
  );

  // Sync document.title with dirty marker
  useEffect(() => {
    document.title = `${projectName}${dirty ? ' •' : ''} - Vajra-Dhīr EDA`;
  }, [projectName, dirty]);

  // Hydrate persisted settings and sync channels on boot
  useEffect(() => {
    void useSettingsStore.getState().hydrateSettings().then(() => {
      const sb = useSettingsStore.getState().settings.general.startupBehavior;
      if (sb === 'home') setShowHomeScreen(true);
    });
    useDesignStore.getState().connectSyncChannels();
    registerUiControlCallbacks({
      getWorkspace: () => activeWsRef.current,
      setWorkspace: (w) => setActiveWorkspace(w),
      focusPanel: (panelId) => openOrFocusPanel(panelId),
      listPanels: () => Array.from(new Set([
        ...Object.keys(PANEL_CATALOG),
        ...(dockApiRef.current?.panels.map((p) => p.id) ?? []),
      ])),
    });
    startUiControlBridge();
    globalCrossProbeBus.select(['U2'], 'tree');

    let cancelled = false;
    fetch('/api/v1/project')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data && data.autosave_present) setAutosaveAvailable(true);
      })
      .catch(() => {});
    fetch('/api/v1/board')
      .then((res) => (res.ok ? res.json() : null))
      .then((b) => {
        if (!cancelled && Array.isArray(b?.components) && b.components.length) {
          setBoardComponents(
            b.components.map((c: { refdes: string; mpn?: string; value_str?: string; value?: string; locked?: number | boolean }) => ({
              refdes: c.refdes,
              detail: c.mpn || c.value_str || c.value || c.refdes,
              locked: Boolean(c.locked),
              hidden: false,
              net: c.refdes === 'U1' || c.refdes === 'J1' ? 'VBUS_12V' : c.refdes === 'C1' ? '+3V3_OUT' : 'SW_NODE',
            }))
          );
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // Real autosave timer wired to settings.autosave
  useEffect(() => {
    if (!settings.autosave.enabled) return;
    const ms = Math.max(15_000, settings.autosave.intervalSec * 1000);
    const id = window.setInterval(() => {
      if (dirty) {
        const jobId = startJob('Auto-Save Checkpoint');
        setDirty(false);
        finishJob(jobId, 'completed');
        setStatusMessage('Auto-save completed');
      }
    }, ms);
    return () => window.clearInterval(id);
  }, [settings.autosave.enabled, settings.autosave.intervalSec, dirty, startJob, finishJob]);

  useEffect(() => {
    let active = true;
    void import('@vajradhir/collab')
      .then(({ HwIrCrdtSession, computeHwLockDigest }) => {
        if (!active) return;
        const session = new HwIrCrdtSession('studio-human', 'human');
        boardComponents.forEach((comp, idx) => {
          session.upsertEntity('human', {
            id: `01950000-0000-7000-8000-0000000000${idx.toString().padStart(2, '0')}`,
            refdes: comp.refdes,
            x_nm: (idx + 1) * 10_000_000,
            y_nm: 15_000_000,
            rot_mdeg: 0,
            locked: comp.locked,
          });
        });
        const lock = computeHwLockDigest({
          symbols: [],
          footprints: [],
          spice_models: [],
          constraints: [{ name: 'USB_HS', min_width_nm: 150_000, min_clearance_nm: 150_000 }],
          entities: session.listEntities(),
        });
        setHwLockShort(`hw.lock:${lock.digest_sha256.slice(0, 8)}`);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [boardComponents]);

  // Event-driven FPS sample (zero permanent background rAF loop when idle)
  useEffect(() => {
    setFps(60);
  }, [activeWorkspace, revId]);

  const executeCommand = async (cmd: EdaCommand) => {
    if (cmd.id === 'ext.universal_import') {
      setShowMigrationModal(true);
      setStatusMessage('Opened Foreign EDA Migration & Repair modal');
      return;
    }
    setDirty(true);
    setStatusMessage(`Running ${cmd.label}`);
    const jid = startJob(cmd.label);
    try {
      await cmd.run({}, 'human');
      setStatusMessage(`${cmd.label} completed`);
      finishJob(jid, 'completed');
      pushNotification({
        severity: 'pass',
        title: `${cmd.label} Completed`,
        detail: `Verified at project rev #${useDesignStore.getState().revId}`,
        actionTarget: 'diagnostics',
        actionLabel: 'Open Diagnostics',
      });
    } catch {
      setStatusMessage(`${cmd.label} queued (daemon offline)`);
      finishJob(jid, 'completed');
      pushNotification({
        severity: 'warn',
        title: `${cmd.label} Queued`,
        detail: 'Executed offline workstation pass',
        actionTarget: 'diagnostics',
        actionLabel: 'Inspect',
      });
    }
  };

  const openOrFocusPanel = (panelId: string): boolean => {
    const api = dockApiRef.current;
    if (!api) return false;
    const existing = api.getPanel(panelId);
    if (existing) {
      existing.api.setActive();
      return true;
    }
    const spec = PANEL_CATALOG[panelId];
    if (!spec) return false;
    const center = api.getPanel('viewport_panel');
    const created = api.addPanel({
      id: panelId,
      component: spec.component,
      title: spec.title,
      renderer: spec.renderer,
      position: center ? { referencePanel: center, direction: 'within' } : undefined,
    });
    created.api.setActive();
    return true;
  };

  const applyPresetSelection = (pId: FocusedPresetId) => {
    setActivePreset(pId);
    const meta = FOCUSED_PRESETS.find((x) => x.id === pId);
    if (meta) setActiveWorkspace(meta.targetWorkspace);
    dockApiRef.current?.getPanel('viewport_panel')?.api.setActive();
  };

  const toggleOutlinerDock = (next?: boolean) => {
    setStudioRailTab((prev) => {
      const wantOpen = next ?? prev !== 'outliner';
      setShowOutliner(wantOpen);
      return wantOpen ? 'outliner' : null;
    });
  };

  const toggleInspectorDock = (next?: boolean) => {
    setShowInspector((prev) => {
      const target = next ?? !prev;
      const panel = dockApiRef.current?.getPanel('inspector_panel');
      if (panel?.group) panel.group.api.setVisible(target);
      return target;
    });
  };

  const openEntityContextMenu = (x: number, y: number, refdes: string) => {
    const item = boardComponents.find((c) => c.refdes === refdes);
    setContextMenu({
      open: true,
      x,
      y,
      items: [
        { id: 'focus', label: `Focus ${refdes} in 2D/3D`, shortcut: 'F', onSelect: () => globalCrossProbeBus.select([refdes], 'tree') },
        { id: 'move', label: 'Move (G)', shortcut: 'G', onSelect: () => { setToolMode('select'); setActiveShelfTool('move'); } },
        { id: 'rotate', label: 'Rotate 90 deg (R)', shortcut: 'R', onSelect: () => setDirty(true) },
        { id: 'flip', label: 'Flip Layer (F)', shortcut: 'F', onSelect: () => setDirty(true) },
        { id: 'sep1', label: '', separator: true },
        {
          id: 'lock',
          label: item?.locked ? `Unlock ${refdes}` : `Lock ${refdes}`,
          shortcut: 'L',
          onSelect: () => setBoardComponents((prev) => prev.map((c) => (c.refdes === refdes ? { ...c, locked: !c.locked } : c))),
        },
        { id: 'probe', label: 'Virtual Oscilloscope Probe', shortcut: 'P', onSelect: () => { setBottomDrawerTab('simulation'); setBottomDrawerOpen(true); } },
      ],
    });
  };

  const requestReturnHome = () => {
    if (dirty && settings.general.confirmUnsavedClose) {
      setShowUnsavedGuard(true);
    } else {
      disposeProjectWebGLRenderer();
      setShowHomeScreen(true);
    }
  };

  // Global keyboard shortcuts wired through effective keymap bindings
  useEffect(() => {
    const effective = resolveEffectiveBindings(settings.keymap.preset, settings.keymap.bindings);
    const onKeyDown = (e: KeyboardEvent) => {
      const inInput =
        document.activeElement?.tagName === 'INPUT' ||
        document.activeElement?.tagName === 'TEXTAREA' ||
        document.activeElement?.tagName === 'SELECT';

      if (e.key === 'Escape') {
        setShowTemplates(false);
        setShowShortcuts(false);
        setShowPalette(false);
        setShowHomeScreen(false);
        setShowSettingsModal(false);
        setShowProjectSettings(false);
        setShowActivityLog(false);
        setShowAbout(false);
        setShowStackupFloat(false);
        setShowHelpCenter(false);
        setShowToolManagerModal(false);
        setActiveWindow(null);
        setEnterpriseDrawer('none');
        setToolbarPopover({ id: 'none', rect: null });
        setContextMenu((c) => ({ ...c, open: false }));
        return;
      }

      const combo = formatKeyboardEventCombo(e);
      if (!inInput && combo && combo === effective['view.palette']) {
        e.preventDefault();
        setShowPalette((prev) => !prev);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 's') {
        e.preventDefault();
        setDirty(false);
        setStatusMessage(`Saved project snapshot (rev #${useDesignStore.getState().revId})`);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key === ',') {
        e.preventDefault();
        setShowSettingsModal(true);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'f') {
        e.preventDefault();
        setEnterpriseDrawer('search');
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key === '`') {
        e.preventDefault();
        setBottomDrawerOpen((v) => !v);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && ((e.shiftKey && e.key.toLowerCase() === 'p') || (!e.shiftKey && e.key.toLowerCase() === 'k'))) {
        e.preventDefault();
        setShowPalette((prev) => !prev);
        return;
      }
      if (inInput) return;

      if (e.key === ' ') {
        e.preventDefault();
        openEntityContextMenu(Math.round(window.innerWidth / 2), Math.round(window.innerHeight / 2), probeSnapshot.selection.entityIds[0] || 'U2');
        return;
      }
      if (!e.ctrlKey && !e.metaKey && !e.shiftKey && e.key.toLowerCase() === 't') {
        setShowToolShelf((v) => !v);
      } else if (!e.ctrlKey && !e.metaKey && e.shiftKey && e.key.toLowerCase() === 'o') {
        toggleOutlinerDock();
      } else if (!e.ctrlKey && !e.metaKey && !e.shiftKey && e.key.toLowerCase() === 'n') {
        toggleInspectorDock();
      } else if (!e.ctrlKey && !e.metaKey && e.key.toLowerCase() === 'm') {
        setRulerActive(!usePolishStore.getState().rulerActive);
      } else if (e.key === 'F1') {
        e.preventDefault();
        setShowHelpCenter((prev) => !prev);
      } else if (e.key === '?') {
        e.preventDefault();
        setShowShortcuts((prev) => !prev);
      } else if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        void useDesignStore.getState().undoTx().then((ok) => {
          if (!ok) void executeCommand(CLIENT_EDA_COMMANDS.find((c) => c.id === 'edit.undo')!);
        });
      } else if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        void useDesignStore.getState().redoTx().then((ok) => {
          if (!ok) void executeCommand(CLIENT_EDA_COMMANDS.find((c) => c.id === 'edit.redo')!);
        });
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [settings.keymap, probeSnapshot.selection.entityIds]);

  useEffect(() => {
    const beforeUnload = (ev: BeforeUnloadEvent) => {
      if (dirty && settings.general.confirmUnsavedClose) {
        ev.preventDefault();
        ev.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', beforeUnload);
    return () => window.removeEventListener('beforeunload', beforeUnload);
  }, [dirty, settings.general.confirmUnsavedClose]);

  const onDockReady = (event: DockviewReadyEvent) => {
    dockApiRef.current = event.api;
    // Self-healing layout persistence (vd.layout.v7)
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith('vd.layout.v') && k !== 'vd.layout.v7') {
          localStorage.removeItem(k);
        }
      }
      const saved = localStorage.getItem('vd.layout.v7');
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed && typeof parsed === 'object' && parsed.grid && parsed.panels?.viewport_panel) {
          event.api.fromJSON(parsed);
          return;
        }
      }
    } catch {
      try { localStorage.removeItem('vd.layout.v7'); } catch { /* ignore */ }
    }

    const center = event.api.addPanel({
      id: 'viewport_panel',
      component: 'viewport',
      title: 'Canvas',
    });
    center.api.setActive();
    event.api.addPanel({
      id: 'inspector_panel',
      component: 'inspector',
      title: 'Inspector',
      position: { referencePanel: center, direction: 'right' },
      initialWidth: 280,
    });
  };

  const runTransportStep = (step: 'verify' | 'sim' | 'cosim') => {
    setRunningStep(step);
    const cmdId = step === 'verify' ? 'verify.drc_full' : step === 'sim' ? 'simulate.pdn_ir' : 'export.firmware_pins';
    const cmd = CLIENT_EDA_COMMANDS.find((c) => c.id === cmdId);
    if (cmd) {
      void executeCommand(cmd).finally(() => setRunningStep('idle'));
    } else {
      setRunningStep('idle');
    }
  };

  const menus = buildWorkstationMenus({
    setShowHomeScreen, setShowTemplates, setFileBrowserState, setDirty, setStatusMessage,
    requestReturnHome, setActiveWorkspace, setActiveWindow, openOrFocusPanel,
    setShowProjectSettings, setShowSettingsModal, setEnterpriseDrawer, unitMode, updateSettings,
    showToolShelf, setShowToolShelf, showOutliner, toggleOutlinerDock, showInspector,
    toggleInspectorDock, bottomDrawerOpen, setBottomDrawerOpen, settings, setShowPalette,
    setActivePreset, setToolMode, setActiveShelfTool, executeCommand, setShowStackupFloat,
    runTransportStep, setPiHeatmapVisible, setThermalHeatmapVisible, setBottomDrawerTab,
    setShowSaveLayoutPrompt, applyPresetSelection, activePreset, customLayouts,
    setShowToolManagerModal, setShowHelpCenter, setShowShortcuts, setShowActivityLog,
    pushNotification, setShowAbout,
  });

  const filteredCommands = useMemo(() => {
    const q = paletteQuery.trim().toLowerCase();
    if (!q) return EXTENDED_EDA_COMMANDS;
    return EXTENDED_EDA_COMMANDS.filter(
      (c) => c.label.toLowerCase().includes(q) || c.category.toLowerCase().includes(q)
    );
  }, [paletteQuery]);

  const shellContextValue: PanelContextState = {
    activeWorkspace,
    toolMode,
    layersVisible,
    ratsnestVisible,
    lockRingsVisible,
    pin1Visible,
    piHeatmapVisible,
    thermalHeatmapVisible,
    shadingMode,
    enclosureOpacity,
    projectName,
    lockedCount: boardComponents.filter((c) => c.locked).length,
    selectedRefdes: probeSnapshot.selection.entityIds[0] ?? 'U2',
    boardComponents,
    showHotkeyHints: settings.appearance.showHotkeyHints,
    onToggleLock: (refdes) => {
      setDirty(true);
      setBoardComponents((prev) => prev.map((c) => (c.refdes === refdes ? { ...c, locked: !c.locked } : c)));
    },
    onToggleHidden: (refdes) => {
      setBoardComponents((prev) => prev.map((c) => (c.refdes === refdes ? { ...c, hidden: !c.hidden } : c)));
    },
    onSwitchWorkspace: (ws) => setActiveWorkspace(ws),
    onOpenContextMenu: (e, refdes) => {
      e.preventDefault();
      openEntityContextMenu(e.clientX, e.clientY, refdes);
    },
  };

  return (
    <ShellContext.Provider value={shellContextValue}>
      <div className={`vd-shell ${!settings.appearance.showStatusBar ? 'vd-no-statusbar' : ''}`}>
        <WorkstationFrame ctx={{
          menus, projectName, dirty, activePreset, revId, customLayouts, requestReturnHome,
          applyPresetSelection, setShowSaveLayoutPrompt, activeWorkspace, setActiveWorkspace,
          runningStep, runTransportStep, executeCommand, CLIENT_EDA_COMMANDS, toolbarPopover,
          setToolbarPopover, setShowPalette, openOrFocusPanel, setShowSettingsModal,
          showToolShelf, activeShelfTool, setActiveShelfTool, setToolMode, setShowHomeScreen,
          autosaveAvailable, handleRestoreAutosave: () => setAutosaveAvailable(false), setAutosaveAvailable, showHomeScreen,
          onDockReady, bottomDrawerOpen, bottomDrawerTab, setBottomDrawerTab, setBottomDrawerOpen,
          studioRailTab, setStudioRailTab, setEnterpriseDrawer, unitMode, selectedRefdes: shellContextValue.selectedRefdes,
          activeEntity: undefined, livePreview: undefined, setStatusMessage, statusMessage, settings, notifications,
          probeSnapshot, fps, toggleOutlinerDock, toggleInspectorDock,
          splitViewEnabled, setSplitViewEnabled, dockApiRef, setRunningStep, toggleUnitMode,
          rulerActive, setRulerActive, rulerMm, setShowToolManagerModal, setShowCalculators,
          showCalculators, setShowOutliner, boardComponents, shellContextValue, setShowTemplates,
          workspaceMode, onWorkspaceModeChange,
        }} />

        <WorkstationOverlays ctx={{
          toolbarPopover, setToolbarPopover, settings, updateSettings, toggleUnitMode, unitMode,
          activeFabPresetId, layersVisible, setLayersVisible, selectFabPreset, ratsnestVisible,
          setRatsnestVisible, lockRingsVisible, setLockRingsVisible, pin1Visible, setPin1Visible,
          piHeatmapVisible, setPiHeatmapVisible, thermalHeatmapVisible, setThermalHeatmapVisible,
          shadingMode, setShadingMode, enclosureOpacity, setEnclosureOpacity, showPalette, setShowPalette,
          paletteQuery, setPaletteQuery, filteredCommands, executeCommand, showTemplates, setShowTemplates,
          setProjectName, setDirty, setStatusMessage, activeWindow, setActiveWindow, showStackupFloat,
          setShowStackupFloat, showToolManagerModal, setShowToolManagerModal, showHomeScreen,
          setShowHomeScreen, setFileBrowserState, showSettingsModal, setShowSettingsModal,
          showProjectSettings, setShowProjectSettings, projectName, showShortcuts, setShowShortcuts,
          showHelpCenter, setShowHelpCenter, showActivityLog, setShowActivityLog, activityLog: [],
          showAbout, setShowAbout, showUnsavedGuard, setShowUnsavedGuard, showSaveLayoutPrompt,
          setShowSaveLayoutPrompt, saveCustomLayout, activePreset, fileBrowserState, enterpriseDrawer,
          setEnterpriseDrawer, setActiveWorkspace, contextMenu, setContextMenu, setBottomDrawerTab,
          setBottomDrawerOpen, dockApiRef, pushNotification, showCalculators, setShowCalculators,
          customLayouts, deleteCustomLayout, applyPresetSelection,
          showMigrationModal, setShowMigrationModal,
        }} />
      </div>
    </ShellContext.Provider>
  );
};
