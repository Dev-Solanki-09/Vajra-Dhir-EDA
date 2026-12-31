import React from 'react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { Popover, ContextMenu } from '../components/FloatingWindow';
import { PolishToolsModal } from '../components/PolishToolsModal';
import { HomeScreen } from '../components/HomeScreen';
import { HelpCenterModal } from '../components/HelpCenterModal';
import { SettingsModal } from '../components/SettingsModal';
import { EnterpriseDrawers, ToastStack } from '../components/EnterpriseDrawers';
import {
  AboutModal, ActivityLogModal, InputPromptDialog, ProjectSettingsDialog,
  ShortcutsModal, StackupCalculatorWindow, UnsavedGuardDialog,
} from '../components/Dialogs';
import { FileBrowserModal } from '../components/FileBrowserModal';
import {
  BomCostOptimizerWindow, DesignRulesWindow, ManufacturingStudioWindow,
  PinmuxMatrixWindow, SimStudioWindow,
} from '../components/BespokeStudioWindows';
import { CalculatorDrawer } from '../components/CalculatorDrawer';
import { MigrationRepairModal } from '../components/MigrationRepairModal';
import { disposeProjectWebGLRenderer } from '../engines/threeRendererPool';
import { globalKiCadSyncStore } from '../kicadSyncClient';
import { globalIdeWorkspaceStore } from '../ideFileStore';
import { globalSessionContextBus } from '../store/sessionContextBus';
import { useDesignStore } from '../store/useDesignStore';
import { PROJECT_TEMPLATES } from './WorkstationContext';

export const WorkstationOverlays: React.FC<{ ctx: Record<string, any> }> = ({ ctx }) => {
  const {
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
    showHelpCenter, setShowHelpCenter, showActivityLog, setShowActivityLog, activityLog,
    showAbout, setShowAbout, showUnsavedGuard, setShowUnsavedGuard, showSaveLayoutPrompt,
    setShowSaveLayoutPrompt, saveCustomLayout, activePreset, fileBrowserState, enterpriseDrawer,
    setEnterpriseDrawer, setActiveWorkspace, contextMenu, setContextMenu, setBottomDrawerTab,
    setBottomDrawerOpen, dockApiRef, pushNotification, showCalculators, setShowCalculators,
    customLayouts, deleteCustomLayout, applyPresetSelection,
    showMigrationModal, setShowMigrationModal,
  } = ctx;
  return (
    <>
        {/* Zone 2 Anchored Popovers */}
        <Popover
          open={toolbarPopover.id === 'grid'}
          anchorRect={toolbarPopover.rect}
          onClose={() => setToolbarPopover({ id: 'none', rect: null })}
          data-testid="popover-grid"
        >
          <div style={{ display: 'grid', gap: 6, fontSize: 11 }}>
            <strong style={{ fontSize: 11 }}>Grid &amp; Snap</strong>
            <select className="vd-select vd-metric" value={settings.navigation.gridMm} onChange={(e) => void updateSettings({ navigation: { gridMm: Number(e.target.value) } })}>
              <option value={0.1}>0.10 mm</option>
              <option value={0.25}>0.25 mm</option>
              <option value={0.5}>0.50 mm</option>
              <option value={1.0}>1.00 mm</option>
            </select>
            <button type="button" className="vd-btn" onClick={toggleUnitMode}>Toggle mm / mil ({unitMode})</button>
          </div>
        </Popover>

        <Popover
          open={toolbarPopover.id === 'layers'}
          anchorRect={toolbarPopover.rect}
          onClose={() => setToolbarPopover({ id: 'none', rect: null })}
          data-testid="popover-layers"
        >
          <div style={{ display: 'grid', gap: 4, fontSize: 11 }}>
            <strong style={{ fontSize: 11 }}>PCB Layers ({activeFabPresetId})</strong>
            <label style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>All Copper Layers</span>
              <input type="checkbox" checked={layersVisible} onChange={(e) => setLayersVisible(e.target.checked)} />
            </label>
            <button type="button" className="vd-btn" onClick={() => void selectFabPreset(activeFabPresetId)}>Sync Stackup Rules</button>
          </div>
        </Popover>

        <Popover
          open={toolbarPopover.id === 'overlays'}
          anchorRect={toolbarPopover.rect}
          onClose={() => setToolbarPopover({ id: 'none', rect: null })}
          data-testid="popover-overlays"
        >
          <div style={{ display: 'grid', gap: 5, fontSize: 11 }}>
            <strong style={{ fontSize: 11 }}>Viewport Overlays</strong>
            <label style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Ratsnest</span>
              <input type="checkbox" checked={ratsnestVisible} onChange={(e) => setRatsnestVisible(e.target.checked)} />
            </label>
            <label style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Human Lock Rings</span>
              <input type="checkbox" checked={lockRingsVisible} onChange={(e) => setLockRingsVisible(e.target.checked)} />
            </label>
            <label style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Pin-1 Markers</span>
              <input type="checkbox" checked={pin1Visible} onChange={(e) => setPin1Visible(e.target.checked)} />
            </label>
            <label style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>PI IR-Drop Heatmap</span>
              <input type="checkbox" checked={piHeatmapVisible} onChange={(e) => setPiHeatmapVisible(e.target.checked)} />
            </label>
            <label style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Thermal FEM Heatmap</span>
              <input type="checkbox" checked={thermalHeatmapVisible} onChange={(e) => setThermalHeatmapVisible(e.target.checked)} />
            </label>
          </div>
        </Popover>

        <Popover
          open={toolbarPopover.id === 'shading'}
          anchorRect={toolbarPopover.rect}
          onClose={() => setToolbarPopover({ id: 'none', rect: null })}
          data-testid="popover-shading"
        >
          <div style={{ display: 'grid', gap: 6, fontSize: 11 }}>
            <strong style={{ fontSize: 11 }}>3D Shading Mode</strong>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
              {(['wireframe', 'matte', 'pbr', 'xray'] as const).map((sm) => (
                <button key={sm} type="button" className={`vd-btn ${shadingMode === sm ? 'vd-btn-primary' : ''}`} onClick={() => setShadingMode(sm)}>
                  {sm}
                </button>
              ))}
            </div>
            <label style={{ display: 'grid', gap: 2 }}>
              <span>Enclosure Opacity ({enclosureOpacity}%)</span>
              <input type="range" min={10} max={100} value={enclosureOpacity} onChange={(e) => setEnclosureOpacity(Number(e.target.value))} />
            </label>
          </div>
        </Popover>

        {/* Modals & Floating Utility Windows */}
        {showTemplates && (
          <div className="vd-modal-backdrop" role="dialog" aria-modal="true" aria-label="New project from template">
            <div className="vd-modal-panel">
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}>
                <strong>New project from template</strong>
                <button type="button" className="vd-btn" onClick={() => setShowTemplates(false)}>Close</button>
              </div>
              <div style={{ display: 'grid', gap: 6 }}>
                {PROJECT_TEMPLATES.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    className="vd-btn"
                    style={{ justifyContent: 'space-between', padding: 8 }}
                    onClick={() => {
                      setProjectName(tpl.id);
                      setDirty(false);
                      setShowTemplates(false);
                      setStatusMessage(`Loaded template ${tpl.name}`);
                    }}
                  >
                    <span>{tpl.name}</span>
                    <span style={{ color: 'var(--vd-text-secondary)', fontSize: 11 }}>{tpl.summary}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {showPalette && (
          <div className="vd-modal-backdrop" role="dialog" aria-modal="true" aria-label="Command palette">
            <div className="vd-modal-panel" style={{ maxWidth: 560 }}>
              <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
                <input
                  type="text"
                  autoFocus
                  aria-label="Filter hardware commands"
                  value={paletteQuery}
                  onChange={(e) => setPaletteQuery(e.target.value)}
                  placeholder="Type a hardware command, component, or workspace..."
                  className="vd-input"
                  style={{ flex: 1 }}
                />
                <button type="button" className="vd-btn" onClick={() => setShowPalette(false)}>Close</button>
              </div>
              <div style={{ display: 'grid', gap: 4, maxHeight: 300, overflowY: 'auto' }}>
                {filteredCommands.map((cmd: any) => (
                  <button
                    key={cmd.id}
                    type="button"
                    className="vd-btn"
                    style={{ justifyContent: 'space-between' }}
                    onClick={() => {
                      setShowPalette(false);
                      void executeCommand(cmd);
                    }}
                  >
                    <span>{cmd.label}</span>
                    <span className="vd-metric" style={{ fontSize: 10.5, color: 'var(--vd-text-secondary)' }}>{cmd.shortcut}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        <ShortcutsModal open={showShortcuts} onClose={() => setShowShortcuts(false)} />
        <ProjectSettingsDialog open={showProjectSettings} onClose={() => setShowProjectSettings(false)} />
        <ActivityLogModal open={showActivityLog} onClose={() => setShowActivityLog(false)} />
        <AboutModal open={showAbout} onClose={() => setShowAbout(false)} />
        <StackupCalculatorWindow open={showStackupFloat} onClose={() => setShowStackupFloat(false)} />
        <DesignRulesWindow open={activeWindow === 'design_rules'} onClose={() => setActiveWindow(null)} />
        <BomCostOptimizerWindow open={activeWindow === 'bom_optimizer'} onClose={() => setActiveWindow(null)} />
        <PinmuxMatrixWindow open={activeWindow === 'pinmux_matrix'} onClose={() => setActiveWindow(null)} />
        <SimStudioWindow open={activeWindow === 'sim_studio'} onClose={() => setActiveWindow(null)} />
        <ManufacturingStudioWindow open={activeWindow === 'mfg_studio'} onClose={() => setActiveWindow(null)} />
        <UnsavedGuardDialog
          open={showUnsavedGuard}
          projectName={projectName}
          onSaveAndContinue={() => {
            setDirty(false);
            setShowUnsavedGuard(false);
            disposeProjectWebGLRenderer();
            setShowHomeScreen(true);
            setStatusMessage('Saved & returned to Home');
          }}
          onDiscardAndContinue={() => {
            setDirty(false);
            setShowUnsavedGuard(false);
            disposeProjectWebGLRenderer();
            setShowHomeScreen(true);
          }}
          onCancel={() => setShowUnsavedGuard(false)}
        />
        <InputPromptDialog
          open={showSaveLayoutPrompt}
          title="Save Custom Workspace Layout"
          label="Layout Name"
          initialValue={`Custom-${activePreset}`}
          confirmLabel="Save Layout"
          onSubmit={(name) => {
            saveCustomLayout({
              name,
              workspaceId: activePreset,
              savedAtUtc: new Date().toISOString(),
              layoutJson: dockApiRef.current?.toJSON() ?? {},
            });
            setShowSaveLayoutPrompt(false);
            pushNotification({ severity: 'pass', title: 'Workspace Saved', detail: `Saved layout "${name}"` });
          }}
          onCancel={() => setShowSaveLayoutPrompt(false)}
        />
        <CalculatorDrawer open={showCalculators} onClose={() => setShowCalculators(false)} />
        <PolishToolsModal open={showToolManagerModal} onClose={() => setShowToolManagerModal(false)} />
        <HelpCenterModal open={showHelpCenter} onClose={() => setShowHelpCenter(false)} />
        <HomeScreen
          open={showHomeScreen}
          activeProjectName={projectName}
          onClose={() => setShowHomeScreen(false)}
          onSelectProject={(_id, name) => {
            setProjectName(name);
            setDirty(false);
            setStatusMessage(`Loaded ${name}`);
            globalSessionContextBus.updateContext({ projectName: name, dirty: false });
            void useDesignStore.getState().hydrateFromDaemon();
            void globalKiCadSyncStore.fetchFiles();
            void globalIdeWorkspaceStore.refreshTree();
          }}
          onOpenFileBrowser={(mode = 'folder', ext = '', onPicked) => setFileBrowserState({ open: true, mode, ext, onPicked })}
          onOpenSettings={() => setShowSettingsModal(true)}
        />
        <SettingsModal
          open={showSettingsModal}
          onClose={() => setShowSettingsModal(false)}
          onBrowseDir={(onPicked) => setFileBrowserState({ open: true, mode: 'folder', ext: '', onPicked })}
          onResetWorkspaceLayouts={() => {
            customLayouts.forEach((l: any) => deleteCustomLayout(l.name));
            applyPresetSelection('pcb_3d');
            pushNotification({ severity: 'info', title: 'Layouts Reset', detail: 'Cleared saved custom layouts' });
          }}
        />
        <FileBrowserModal
          open={fileBrowserState.open}
          mode={fileBrowserState.mode}
          extFilter={fileBrowserState.ext}
          onSelect={(selectedPath) => {
            if (fileBrowserState.onPicked) {
              fileBrowserState.onPicked(selectedPath);
            } else {
              const name = selectedPath.split(/[\\/]/).pop() || selectedPath;
              setProjectName(name);
              setStatusMessage(`Opened ${selectedPath}`);
            }
          }}
          onClose={() => setFileBrowserState((f: any) => ({ ...f, open: false, onPicked: undefined }))}
        />
        <EnterpriseDrawers
          mode={enterpriseDrawer}
          onClose={() => setEnterpriseDrawer('none')}
          onJumpToEntity={(refdes) => globalCrossProbeBus.select([refdes], 'tree')}
          onJumpToWorkspace={(ws) => setActiveWorkspace(ws)}
        />
        <ContextMenu
          open={contextMenu.open}
          x={contextMenu.x}
          y={contextMenu.y}
          items={contextMenu.items}
          onClose={() => setContextMenu((c: any) => ({ ...c, open: false }))}
          data-testid="cursor-context-menu"
        />
        <ToastStack
          onOpenDiagnostics={() => { setBottomDrawerTab('diagnostics'); setBottomDrawerOpen(true); }}
          onOpenSettings={() => setShowSettingsModal(true)}
        />
        <MigrationRepairModal
          open={Boolean(showMigrationModal)}
          onClose={() => setShowMigrationModal?.(false)}
          onImported={(res) => {
            setStatusMessage(`Imported ${res.format.toUpperCase()}: ${res.imported_components} components`);
            void useDesignStore.getState().hydrateFromDaemon();
          }}
        />
    </>
  );
};
