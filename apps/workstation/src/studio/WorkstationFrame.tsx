import React from 'react';
import { DockviewReact } from 'dockview-react';
import { WORKSPACE_TABS, type WorkspaceId } from '../commandBus';
import { MenuBar } from '../components/MenuBar';
import { ToolShelf } from '../components/ToolShelf';
import { BottomDrawer } from '../components/BottomDrawer';
import { StudioDrawerRail } from '../components/StudioDrawerRail';
import { VajraIcon } from '../components/VajraIcons';
import { formatCoordUnit, type FocusedPresetId } from '../store/usePolishStore';
import { useDesignStore } from '../store/useDesignStore';
import { DOCK_COMPONENTS } from './WorkstationDockPanels';

export const WorkstationFrame: React.FC<{ ctx: Record<string, any> }> = ({ ctx }) => {
  const {
    menus, projectName, dirty, activePreset, revId, customLayouts, requestReturnHome,
    applyPresetSelection, setShowSaveLayoutPrompt, activeWorkspace, setActiveWorkspace,
    runningStep, runTransportStep, executeCommand, CLIENT_EDA_COMMANDS, toolbarPopover,
    setToolbarPopover, setShowPalette, openOrFocusPanel, setShowSettingsModal,
    showToolShelf, activeShelfTool, setActiveShelfTool, setToolMode, setShowHomeScreen,
    autosaveAvailable, handleRestoreAutosave, setAutosaveAvailable, showHomeScreen,
    onDockReady, bottomDrawerOpen, bottomDrawerTab, setBottomDrawerTab, setBottomDrawerOpen,
    studioRailTab, setStudioRailTab, setEnterpriseDrawer, unitMode, selectedRefdes,
    activeEntity, livePreview, setStatusMessage, statusMessage, settings, notifications,
    probeSnapshot, fps, toggleOutlinerDock, toggleInspectorDock,
    splitViewEnabled, setSplitViewEnabled, dockApiRef, setRunningStep, toggleUnitMode,
    rulerActive, setRulerActive, rulerMm, setShowToolManagerModal, setShowCalculators,
    showCalculators, setShowOutliner, boardComponents, shellContextValue, setShowTemplates,
    workspaceMode, onWorkspaceModeChange,
  } = ctx;
  return (
    <>
        {/* ZONE 1: Top Menu Bar + Single Canonical Workspace Tabs + System Pills */}
        <MenuBar
          menus={menus}
          projectName={projectName}
          dirty={dirty}
          activePreset={activePreset}
          revId={revId}
          customLayouts={customLayouts}
          workspaceMode={workspaceMode}
          onWorkspaceModeChange={onWorkspaceModeChange}
          onOpenHome={requestReturnHome}
          onSelectPreset={applyPresetSelection}
          onSelectCustomLayout={(cl) => applyPresetSelection(cl.workspaceId as FocusedPresetId)}
          onSaveCustomLayout={() => setShowSaveLayoutPrompt(true)}
        />

        {/* ZONE 2: Contextual Control & Transport Bar (32px) */}
        <div className="vd-transport-bar" data-testid="zone2-transport-bar">
          {/* Left: Mode Dropdown + Quick Actions */}
          <div className="vd-bar-cluster">
            <select
              aria-label="Active Design Mode"
              data-testid="mode-selector-dropdown"
              className="vd-select"
              value={activeWorkspace}
              onChange={(e) => setActiveWorkspace(e.target.value as WorkspaceId)}
            >
              {WORKSPACE_TABS.map((wt) => (
                <option key={wt.id} value={wt.id}>{wt.title}</option>
              ))}
            </select>
            <button type="button" className="vd-btn vd-btn-icon" title="Undo (Ctrl+Z)" aria-label="Undo" onClick={() => void useDesignStore.getState().undoTx()}>
              <VajraIcon name="undo" size={12} />
            </button>
            <button type="button" className="vd-btn vd-btn-icon" title="Redo (Ctrl+Shift+Z)" aria-label="Redo" onClick={() => void useDesignStore.getState().redoTx()}>
              <VajraIcon name="redo" size={12} />
            </button>
            <button type="button" className="vd-btn" title="Create from Hardware Template" onClick={() => setShowTemplates(true)}>Templates</button>
            <button
              type="button"
              data-testid="toggle-split-view-btn"
              className={`vd-btn ${splitViewEnabled ? 'vd-btn-primary' : ''}`}
              aria-pressed={splitViewEnabled}
              title="Toggle Schematic + PCB Split View"
              onClick={() => {
                const next = !splitViewEnabled;
                setSplitViewEnabled(next);
                if (next) {
                  openOrFocusPanel('schematic2d_panel');
                  openOrFocusPanel('pcb2d_panel');
                  const pcbPanel = dockApiRef.current?.getPanel('pcb2d_panel');
                  const schPanel = dockApiRef.current?.getPanel('schematic2d_panel');
                  if (pcbPanel && schPanel?.group) {
                    schPanel.api.setActive();
                    pcbPanel.api.moveTo({ group: schPanel.group, position: 'right' });
                  }
                } else {
                  dockApiRef.current?.getPanel('viewport_panel')?.api.setActive();
                }
              }}
            >
              Split
            </button>
          </div>

          {/* Center: Iconic Transport Bar */}
          <div className="vd-bar-cluster" data-testid="transport-cluster">
            <button type="button" data-testid="transport-verify-btn" className="vd-btn" onClick={() => runTransportStep('verify')}>
              <VajraIcon name="play" size={10} color="var(--vd-pass)" /> {runningStep === 'verify' ? 'Verifying...' : 'Verify (F5)'}
            </button>
            <button type="button" data-testid="transport-sim-btn" className="vd-btn" onClick={() => runTransportStep('sim')}>
              <VajraIcon name="play" size={10} color="var(--vd-border-active)" /> {runningStep === 'sim' ? 'Simulating...' : 'Sim (F6)'}
            </button>
            <button type="button" data-testid="transport-cosim-btn" className="vd-btn" onClick={() => runTransportStep('cosim')}>
              <VajraIcon name="play" size={10} color="var(--vd-agent-pulse)" /> {runningStep === 'cosim' ? 'Running...' : 'Co-Sim (F7)'}
            </button>
            <button type="button" className="vd-btn vd-btn-icon" disabled={runningStep === 'idle'} onClick={() => setRunningStep('idle')} title="Stop Active Run" aria-label="Stop Active Run">
              <VajraIcon name="stop" size={10} />
            </button>
          </div>

          {/* Right: Blender-Style Viewport Popovers + Quick Tools */}
          <div className="vd-bar-cluster">
            <button
              type="button"
              data-testid="popover-btn-grid"
              className="vd-btn vd-metric"
              title="Grid Snap Step"
              aria-label={`Grid Snap Step: ${settings.navigation.gridMm.toFixed(2)} mm`}
              aria-haspopup="true"
              aria-expanded={toolbarPopover.id === 'grid'}
              onClick={(e) => setToolbarPopover({ id: toolbarPopover.id === 'grid' ? 'none' : 'grid', rect: e.currentTarget.getBoundingClientRect() })}
            >
              {settings.navigation.gridMm.toFixed(2)}mm ▾
            </button>
            <button
              type="button"
              data-testid="popover-btn-layers"
              className="vd-btn"
              aria-haspopup="true"
              aria-expanded={toolbarPopover.id === 'layers'}
              onClick={(e) => setToolbarPopover({ id: toolbarPopover.id === 'layers' ? 'none' : 'layers', rect: e.currentTarget.getBoundingClientRect() })}
            >
              Layers ▾
            </button>
            <button
              type="button"
              data-testid="popover-btn-overlays"
              className="vd-btn"
              aria-haspopup="true"
              aria-expanded={toolbarPopover.id === 'overlays'}
              onClick={(e) => setToolbarPopover({ id: toolbarPopover.id === 'overlays' ? 'none' : 'overlays', rect: e.currentTarget.getBoundingClientRect() })}
            >
              Overlays ▾
            </button>
            <button
              type="button"
              data-testid="popover-btn-shading"
              className="vd-btn"
              aria-haspopup="true"
              aria-expanded={toolbarPopover.id === 'shading'}
              onClick={(e) => setToolbarPopover({ id: toolbarPopover.id === 'shading' ? 'none' : 'shading', rect: e.currentTarget.getBoundingClientRect() })}
            >
              Shading ▾
            </button>
            <button type="button" data-testid="unit-toggle-btn" className="vd-btn vd-metric" aria-label="Toggle Coordinate Unit" onClick={toggleUnitMode}>
              {unitMode}
            </button>
            <button type="button" data-testid="ruler-toggle-btn" className={`vd-btn ${rulerActive ? 'vd-btn-primary' : ''}`} aria-pressed={rulerActive} onClick={() => setRulerActive(!rulerActive)}>
              {rulerActive ? `Ruler: ${formatCoordUnit(rulerMm, unitMode)}` : 'Ruler (M)'}
            </button>
            <button type="button" data-testid="tool-manager-btn" className="vd-btn" title="Tools & Fab Stackup Presets" onClick={() => setShowToolManagerModal(true)}>
              Fabs
            </button>
            <button type="button" className="vd-btn" title="EE Engineering Calculators" onClick={() => setShowCalculators((v: boolean) => !v)} aria-pressed={showCalculators}>
              Calc
            </button>
            <button type="button" data-testid="topbar-search-btn" className="vd-btn vd-btn-icon" onClick={() => setEnterpriseDrawer('search')} title="Global Search (Ctrl+Shift+F)" aria-label="Global Search">
              <VajraIcon name="search" size={12} />
            </button>
            <button type="button" data-testid="topbar-plugins-btn" className="vd-btn vd-btn-icon" onClick={() => setEnterpriseDrawer('plugins')} title="Plugins & MCP Apps" aria-label="Plugins and MCP Apps">
              <VajraIcon name="plugin" size={12} />
            </button>
            <button type="button" data-testid="topbar-notifications-btn" className="vd-btn" onClick={() => setEnterpriseDrawer('notifications')} title="Notifications" aria-label={`Notifications (${notifications.length})`}>
              <VajraIcon name="bell" size={12} /> {notifications.length}
            </button>
            <button type="button" data-testid="topbar-settings-btn" className="vd-btn vd-btn-icon" onClick={() => setShowSettingsModal(true)} title="Settings (Ctrl+,)" aria-label="Open Settings">
              <VajraIcon name="settings" size={12} />
            </button>
          </div>
        </div>

        {/* ZONE 3 + ZONE 4: Studio Rail + Tool Shelf + Dockview Workbench + Bottom Drawer */}
        <div className="vd-workbench-body">
          <StudioDrawerRail
            activeTab={studioRailTab}
            onSelectTab={(tab) => {
              setStudioRailTab(tab);
              setShowOutliner(tab === 'outliner');
            }}
            selectedRefdes={probeSnapshot.selection.entityIds[0] ?? 'U2'}
            boardComponents={boardComponents}
            onToggleLock={shellContextValue.onToggleLock}
            onToggleHidden={shellContextValue.onToggleHidden}
            onOpenContextMenu={shellContextValue.onOpenContextMenu}
            onStatusMessage={setStatusMessage}
            onOpenCodeFile={() => openOrFocusPanel('code_editor_panel')}
            onOpenPluginUi={() => setEnterpriseDrawer('plugins')}
          />

          <ToolShelf
            visible={showToolShelf}
            workspace={activeWorkspace}
            activeTool={activeShelfTool}
            onSelectTool={(id) => {
              setActiveShelfTool(id);
              if (id.startsWith('route')) setToolMode('route');
              else if (id === 'ruler') setRulerActive(true);
              else if (id === 'probe' || id === 'probe_v' || id === 'probe_i') setToolMode('inspect');
              else setToolMode('select');
            }}
          />

          <div className="vd-center-stack">
            {autosaveAvailable && (
              <div
                data-testid="crash-recovery-banner"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '4px 10px',
                  backgroundColor: 'var(--vd-bg-elevated)',
                  borderBottom: '1px solid var(--vd-human-lock)',
                  fontSize: 11,
                }}
              >
                <span>Crash recovery snapshot available (.vd.autosave.jsonl)</span>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button
                    type="button"
                    className="vd-btn vd-btn-lock"
                    onClick={() => {
                      setAutosaveAvailable(false);
                      setStatusMessage('Recovered .vd.autosave.jsonl snapshot');
                    }}
                  >
                    Restore autosave
                  </button>
                  <button type="button" className="vd-btn" onClick={() => setAutosaveAvailable(false)}>Dismiss</button>
                </div>
              </div>
            )}

            <div style={{ flex: 1, minHeight: 0, position: 'relative' }}>
              {!showHomeScreen && (
                <DockviewReact
                  proportionalLayout={false}
                  components={DOCK_COMPONENTS}
                  onReady={onDockReady}
                  className="dockview-theme-dark"
                />
              )}
            </div>

            <BottomDrawer
              open={bottomDrawerOpen}
              activeTab={bottomDrawerTab}
              onSelectTab={setBottomDrawerTab}
              onClose={() => setBottomDrawerOpen(false)}
              onFocusEntity={() => setActiveWorkspace('pcb_layout')}
            />
          </div>
        </div>

        {/* ZONE 6: Ultra-Slim Status Bar (22px) */}
        {settings.appearance.showStatusBar && (
          <footer className="vd-statusbar" data-testid="zone6-statusbar">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }} className="vd-metric">
              <span data-testid="status-cursor-coords">X: —  Y: —</span>
              <span>Grid: {settings.navigation.gridMm.toFixed(2)} mm</span>
              <span>Layer: F.Cu</span>
              <span>Selection: {probeSnapshot.selection.entityIds[0] || '—'}</span>
            </div>

            <button
              type="button"
              data-testid="statusbar-jobs-btn"
              className="vd-status-chip vd-metric"
              onClick={() => setEnterpriseDrawer('jobs')}
            >
              {statusMessage}
            </button>

            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }} className="vd-metric">
              <button type="button" data-testid="statusbar-drawer-toggle" className="vd-status-chip" onClick={() => { setBottomDrawerTab('diagnostics'); setBottomDrawerOpen((v: any) => !v); }}>
                Diagnostics &amp; Checks
              </button>
              <span style={{ color: 'var(--vd-dlp-airgap)' }}>
                {settings.agent.dlpMode === 'NDA_AIRGAPPED' ? 'Airgapped Local' : settings.agent.dlpMode === 'PRIVATE_CLOUD_OK' ? 'Private Key' : 'Open Hardware'}
              </span>
              <span>Rev #{revId}</span>
              <span>CrossProbe: {probeSnapshot.lastLatencyMs.toFixed(2)} ms</span>
              <span>Measured FPS: {fps}</span>
              <button type="button" className="vd-status-chip" onClick={() => setEnterpriseDrawer('notifications')} title="Notification Center">
                <span>{notifications.length}</span>
              </button>
            </div>
          </footer>
        )}
    </>
  );
};
