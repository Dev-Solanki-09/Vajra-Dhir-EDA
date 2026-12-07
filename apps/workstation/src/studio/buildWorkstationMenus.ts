import { CLIENT_EDA_COMMANDS } from '../commandBus';
import type { TopMenuSpec } from '../components/MenuBar';
import { useDesignStore } from '../store/useDesignStore';
import type { FocusedPresetId } from '../store/usePolishStore';

export function buildWorkstationMenus(ctx: Record<string, any>): TopMenuSpec[] {
  const {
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
  } = ctx;
  const menus: TopMenuSpec[] = [
    {
      id: 'file',
      label: 'File',
      items: [
        { id: 'file.new', label: 'New Project...', shortcut: 'Ctrl+N', onSelect: () => setShowHomeScreen(true) },
        { id: 'file.new_tpl', label: 'New from Template', onSelect: () => setShowTemplates(true) },
        { id: 'file.open', label: 'Open Project...', shortcut: 'Ctrl+O', onSelect: () => setFileBrowserState({ open: true, mode: 'folder', ext: '' }) },
        { id: 'file.sep1', label: '', separator: true },
        { id: 'file.save', label: 'Save', shortcut: 'Ctrl+S', onSelect: () => { setDirty(false); setStatusMessage('Saved project snapshot'); } },
        { id: 'file.close_home', label: 'Close Project & Return to Home', onSelect: requestReturnHome },
        { id: 'file.sep2', label: '', separator: true },
        {
          id: 'file.import',
          label: 'Import',
          children: [
            { id: 'imp.kicad', label: 'KiCad Project / PCB / Schematic', onSelect: () => setFileBrowserState({ open: true, mode: 'file', ext: '.kicad_pro,.kicad_pcb,.kicad_sch' }) },
            { id: 'imp.gerber', label: 'Gerber RS-274X', onSelect: () => setActiveWorkspace('mcad_3d') },
            { id: 'imp.step', label: '3D STEP Model', onSelect: () => setActiveWorkspace('mcad_3d') },
          ],
        },
        {
          id: 'file.export',
          label: 'Export',
          children: [
            { id: 'exp.gerber', label: 'Gerber RS-274X + Drill', onSelect: () => setActiveWorkspace('mfg_diff') },
            { id: 'exp.fab', label: 'Full Manufacturing Release Pack...', onSelect: () => setActiveWindow('mfg_studio') },
            { id: 'exp.dossier', label: 'Engineering Dossier PDF', onSelect: () => openOrFocusPanel('report_preview_panel') },
          ],
        },
        { id: 'file.sep3', label: '', separator: true },
        { id: 'file.proj_settings', label: 'Project Settings...', onSelect: () => setShowProjectSettings(true) },
        { id: 'file.prefs', label: 'Preferences...', shortcut: 'Ctrl+,', onSelect: () => setShowSettingsModal(true) },
      ],
    },
    {
      id: 'edit',
      label: 'Edit',
      items: [
        { id: 'edit.undo', label: 'Undo', shortcut: 'Ctrl+Z', onSelect: () => void useDesignStore.getState().undoTx() },
        { id: 'edit.redo', label: 'Redo', shortcut: 'Ctrl+Shift+Z', onSelect: () => void useDesignStore.getState().redoTx() },
        { id: 'edit.sep1', label: '', separator: true },
        { id: 'edit.find', label: 'Find Component or Net...', shortcut: 'Ctrl+Shift+F', onSelect: () => setEnterpriseDrawer('search') },
        { id: 'edit.lock', label: 'Lock Selection', shortcut: 'L', onSelect: () => setDirty(true) },
        {
          id: 'edit.units',
          label: 'Display Units',
          children: [
            { id: 'unit.mm', label: 'Millimeters (mm)', checked: unitMode === 'mm', onSelect: () => void updateSettings({ navigation: { unit: 'mm' } }) },
            { id: 'unit.mil', label: 'Mils (mil)', checked: unitMode === 'mil', onSelect: () => void updateSettings({ navigation: { unit: 'mil' } }) },
          ],
        },
      ],
    },
    {
      id: 'view',
      label: 'View',
      items: [
        { id: 'view.shelf', label: 'Show Tool Shelf', shortcut: 'T', checked: showToolShelf, onSelect: () => setShowToolShelf((v: boolean) => !v) },
        { id: 'view.outliner', label: 'Show Outliner', shortcut: 'Shift+O', checked: showOutliner, onSelect: () => toggleOutlinerDock() },
        { id: 'view.inspector', label: 'Show Inspector', shortcut: 'N', checked: showInspector, onSelect: () => toggleInspectorDock() },
        { id: 'view.bottom', label: 'Show Bottom Drawer', shortcut: 'Ctrl+`', checked: bottomDrawerOpen, onSelect: () => setBottomDrawerOpen((v: boolean) => !v) },
        { id: 'view.sep1', label: '', separator: true },
        {
          id: 'view.density',
          label: 'Density',
          children: [
            { id: 'dens.std', label: 'Standard', checked: settings.appearance.density === 'standard', onSelect: () => void updateSettings({ appearance: { density: 'standard' } }) },
            { id: 'dens.cmp', label: 'Compact', checked: settings.appearance.density === 'compact', onSelect: () => void updateSettings({ appearance: { density: 'compact' } }) },
          ],
        },
        { id: 'view.palette', label: 'Command Palette', shortcut: 'Ctrl+K', onSelect: () => setShowPalette(true) },
      ],
    },
    {
      id: 'design',
      label: 'Design',
      items: [
        { id: 'des.plan', label: 'System Block & Power Planner', onSelect: () => { setActivePreset('plan'); setActiveWorkspace('firmware_pinmux'); } },
        { id: 'des.route45', label: 'Route 45-Deg Trace', shortcut: 'X', onSelect: () => { setToolMode('route'); setActiveShelfTool('route_45'); } },
        { id: 'des.refill', label: 'Refill All Copper Pours', shortcut: 'B', onSelect: () => void executeCommand(CLIENT_EDA_COMMANDS.find((c) => c.id === 'route.copper_refill')!) },
        { id: 'des.stackup', label: 'Layer Stackup & Impedance Calculator...', onSelect: () => setShowStackupFloat(true) },
        { id: 'des.rules', label: 'Design Rules & Constraints Matrix...', onSelect: () => setActiveWindow('design_rules') },
        { id: 'des.bom', label: 'BOM & Cost Optimizer (India/Global)...', onSelect: () => setActiveWindow('bom_optimizer') },
        { id: 'des.pinmux', label: 'Pinmux & Firmware Matrix...', onSelect: () => setActiveWindow('pinmux_matrix') },
      ],
    },
    {
      id: 'verify',
      label: 'Verify',
      items: [
        { id: 'ver.suite', label: 'Run Full Verification Suite', shortcut: 'F5', onSelect: () => runTransportStep('verify') },
        { id: 'ver.z3', label: 'Z3 Pinmux & Voltage-Level Proof', onSelect: () => openOrFocusPanel('ee_audit_panel') },
        { id: 'ver.pi', label: '2.5D Power Integrity (IR-Drop)', onSelect: () => setPiHeatmapVisible((v: boolean) => !v) },
        { id: 'ver.thermal', label: '3D Thermal FEM Analysis', onSelect: () => setThermalHeatmapVisible((v: boolean) => !v) },
      ],
    },
    {
      id: 'simulate',
      label: 'Simulate',
      items: [
        { id: 'sim.studio', label: 'Simulation & Testbench Studio...', onSelect: () => setActiveWindow('sim_studio') },
        { id: 'sim.quick', label: 'Run Quick SPICE Simulation', shortcut: 'F6', onSelect: () => runTransportStep('sim') },
        { id: 'sim.cosim', label: 'Compile & Run Firmware Co-Sim', shortcut: 'F7', onSelect: () => runTransportStep('cosim') },
        { id: 'sim.vcd', label: 'Open Digital VCD Waveform Viewer', onSelect: () => { setBottomDrawerTab('simulation'); setBottomDrawerOpen(true); } },
        { id: 'sim.mfg', label: 'Manufacturing, Bring-Up & Gate-8...', onSelect: () => setActiveWindow('mfg_studio') },
      ],
    },
    {
      id: 'agent',
      label: 'Agent',
      items: [
        {
          id: 'ag.mode',
          label: 'Agent Mode',
          children: [
            { id: 'ag.off', label: 'Off (Manual Only)', checked: settings.agent.agentMode === 'off', onSelect: () => void updateSettings({ agent: { agentMode: 'off' } }) },
            { id: 'ag.cop', label: 'Copilot (Ghost Proposals)', checked: settings.agent.agentMode === 'copilot', onSelect: () => void updateSettings({ agent: { agentMode: 'copilot' } }) },
            { id: 'ag.auto', label: 'Autonomous (Gated)', checked: settings.agent.agentMode === 'autonomous', onSelect: () => void updateSettings({ agent: { agentMode: 'autonomous' } }) },
          ],
        },
        { id: 'ag.plugins', label: 'Plugins & MCP Apps', onSelect: () => setEnterpriseDrawer('plugins') },
        { id: 'ag.caps', label: 'Cost & Token Budget Caps...', onSelect: () => setShowSettingsModal(true) },
      ],
    },
    {
      id: 'window',
      label: 'Window',
      items: [
        { id: 'win.save', label: 'Save Custom Layout...', onSelect: () => setShowSaveLayoutPrompt(true) },
        { id: 'win.reset', label: 'Reset Current Workspace Layout', onSelect: () => applyPresetSelection(activePreset) },
        ...(customLayouts.length > 0
          ? [
              { id: 'win.sep', label: '', separator: true },
              ...customLayouts.map((cl: any) => ({
                id: `win.custom.${cl.name}`,
                label: `Restore: ${cl.name}`,
                onSelect: () => applyPresetSelection(cl.workspaceId as FocusedPresetId),
              })),
            ]
          : []),
        { id: 'win.tools', label: 'Tool Setup & Environment Manager...', onSelect: () => setShowToolManagerModal(true) },
      ],
    },
    {
      id: 'help',
      label: 'Help',
      items: [
        { id: 'help.center', label: 'Help Center & Design Guides', shortcut: 'F1', onSelect: () => setShowHelpCenter(true) },
        { id: 'help.palette', label: 'Command Palette', shortcut: 'Ctrl+K', onSelect: () => setShowPalette(true) },
        { id: 'help.shortcuts', label: 'Keyboard Shortcuts', shortcut: '?', onSelect: () => setShowShortcuts(true) },
        { id: 'help.activity', label: 'Activity Log', onSelect: () => setShowActivityLog(true) },
        {
          id: 'help.bundle',
          label: 'Export Diagnostic Bundle',
          onSelect: async () => {
            try {
              const res = await fetch('/api/v1/system/diagnostics-bundle');
              const data = res.ok ? await res.json() : {};
              void navigator.clipboard?.writeText(JSON.stringify(data, null, 2)).catch(() => {});
              pushNotification({ severity: 'pass', title: 'Diagnostic Bundle Ready', detail: 'Sanitized diagnostics JSON copied' });
            } catch {
              pushNotification({ severity: 'warn', title: 'Daemon Offline', detail: 'Could not fetch diagnostics bundle' });
            }
          },
        },
        { id: 'help.about', label: 'About Vajra-Dhīr EDA', onSelect: () => setShowAbout(true) },
      ],
    },
  ];
  return menus;
}
