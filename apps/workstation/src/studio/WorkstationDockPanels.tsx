import React, { Suspense, useState, useSyncExternalStore } from 'react';
import type { IDockviewPanelProps } from 'dockview-react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { WORKSPACE_TABS } from '../commandBus';
import { PanelErrorBoundary } from '../components/PanelErrorBoundary';
import { AgentDockPanel } from '../components/AgentDockPanel';
import { ActiveWorkspaceView } from '../components/Workspaces';
import { useDesignStore } from '../store/useDesignStore';
import { usePolishStore } from '../store/usePolishStore';
import { VajraIcon } from '../components/VajraIcons';
import { ScrubInput } from '../components/ScrubInput';
import { ShellContext } from './WorkstationContext';

const ViewportPanel: React.FC<IDockviewPanelProps> = () => {
  const ctx = React.useContext(ShellContext);
  const activeTab = WORKSPACE_TABS.find((t) => t.id === ctx.activeWorkspace) ?? WORKSPACE_TABS[1];
  const compMeta = ctx.boardComponents.find((c) => c.refdes === ctx.selectedRefdes);
  const isSelectedLocked = compMeta ? compMeta.locked : false;

  return (
    <PanelErrorBoundary panelTitle={activeTab.title}>
      <div
        data-testid="workstation-viewport"
        style={{
          height: '100%',
          backgroundColor: 'var(--vd-bg-canvas)',
          color: 'var(--vd-text-primary)',
          padding: 8,
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          position: 'relative',
        }}
      >
        {/* Minimal Blender/Unreal Transparent Viewport HUD Overlay */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11 }}>
          <div className="vd-metric" style={{ color: 'var(--vd-text-secondary)' }}>
            <span>{ctx.projectName}</span>
            <span> › Main Board › </span>
            <span style={{ color: 'var(--vd-text-primary)' }}>{ctx.selectedRefdes}</span>
            <span> · {activeTab.title}</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            {ctx.activeWorkspace === 'mcad_3d' && (
              <span className="vd-pill vd-metric" data-testid="hud-3d-gizmo">
                XYZ · {ctx.shadingMode.toUpperCase()} ({ctx.enclosureOpacity}%)
              </span>
            )}
            <span
              className="vd-metric"
              style={{
                padding: '1px 6px',
                border: `1px solid ${isSelectedLocked ? 'var(--vd-human-lock)' : 'var(--vd-pass)'}`,
                borderRadius: 2,
                color: isSelectedLocked ? 'var(--vd-human-lock)' : 'var(--vd-pass)',
                fontSize: 10.5,
              }}
            >
              {ctx.selectedRefdes} {isSelectedLocked ? 'human-locked' : 'unlocked'}
            </span>
          </div>
        </div>

        <ActiveWorkspaceView
          workspace={ctx.activeWorkspace}
          layersVisible={ctx.layersVisible}
          ratsnestVisible={ctx.ratsnestVisible}
          lockRingsVisible={ctx.lockRingsVisible}
        />

        {ctx.showHotkeyHints && (
          <div
            data-testid="hud-hotkey-hints"
            className="vd-metric"
            style={{
              fontSize: 10,
              color: 'var(--vd-text-muted)',
              display: 'flex',
              gap: 12,
              paddingTop: 2,
            }}
          >
            <span>Space: Cursor Menu</span>
            <span>G: Move</span>
            <span>R: Rotate</span>
            <span>X: Route 45</span>
            <span>L: Lock</span>
            <span>Ctrl+K: Palette</span>
          </div>
        )}
      </div>
    </PanelErrorBoundary>
  );
};

const ExplorerPanel: React.FC<IDockviewPanelProps> = () => {
  const ctx = React.useContext(ShellContext);
  const [query, setQuery] = useState('');
  const [filterKind, setFilterKind] = useState<'all' | 'locked' | 'nets'>('all');

  const filtered = ctx.boardComponents.filter((c) => {
    if (filterKind === 'locked' && !c.locked) return false;
    if (!query.trim()) return true;
    const q = query.trim().toLowerCase();
    return c.refdes.toLowerCase().includes(q) || c.detail.toLowerCase().includes(q) || c.net.toLowerCase().includes(q);
  });

  return (
    <PanelErrorBoundary panelTitle="Outliner">
      <div
        data-testid="outliner-panel"
        style={{
          padding: 6,
          height: '100%',
          backgroundColor: 'var(--vd-bg-panel)',
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          overflowY: 'auto',
        }}
      >
        <div style={{ display: 'flex', gap: 4 }}>
          <input
            type="text"
            aria-label="Filter outliner"
            data-testid="outliner-search-input"
            className="vd-input"
            placeholder="Search Outliner..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ flex: 1 }}
          />
          {(['all', 'locked', 'nets'] as const).map((fk) => (
            <button
              key={fk}
              type="button"
              className={`vd-btn ${filterKind === fk ? 'vd-btn-primary' : ''}`}
              style={{ minHeight: 20, padding: '1px 5px', fontSize: 10 }}
              onClick={() => setFilterKind(fk)}
            >
              {fk}
            </button>
          ))}
        </div>

        <div className="vd-section-title" style={{ padding: '2px 4px' }}>
          Components ({filtered.length})
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          {filtered.map((item) => {
            const selected = ctx.selectedRefdes === item.refdes;
            return (
              <div
                key={item.refdes}
                className="vd-tree-row"
                data-testid={`outliner-row-${item.refdes}`}
                data-selected={selected}
                onContextMenu={(e) => ctx.onOpenContextMenu(e, item.refdes)}
              >
                <button
                  type="button"
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: item.hidden ? 'var(--vd-text-muted)' : 'var(--vd-text-primary)',
                    textAlign: 'left',
                    padding: 0,
                    cursor: 'pointer',
                    fontFamily: 'var(--vd-font-mono)',
                    fontSize: 11,
                    flex: 1,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                  onClick={() => {
                    globalCrossProbeBus.select([item.refdes], 'tree');
                    globalCrossProbeBus.highlightNet(item.net, 'tree');
                  }}
                >
                  {item.refdes} ({item.detail})
                </button>
                <span className="vd-row-actions">
                  <button
                    type="button"
                    data-testid={`outliner-lock-${item.refdes}`}
                    aria-pressed={item.locked}
                    className="vd-btn vd-btn-icon"
                    style={{
                      minHeight: 18,
                      borderColor: 'transparent',
                      backgroundColor: 'transparent',
                      color: item.locked ? 'var(--vd-human-lock)' : 'var(--vd-text-muted)',
                    }}
                    title={item.locked ? 'Locked (click to unlock)' : 'Unlocked (click to lock)'}
                    onClick={() => ctx.onToggleLock(item.refdes)}
                  >
                    <VajraIcon name={item.locked ? 'lockClosed' : 'lockOpen'} size={11} />
                  </button>
                  <button
                    type="button"
                    data-testid={`outliner-eye-${item.refdes}`}
                    aria-pressed={!item.hidden}
                    className="vd-btn vd-btn-icon"
                    style={{
                      minHeight: 18,
                      borderColor: 'transparent',
                      backgroundColor: 'transparent',
                      color: item.hidden ? 'var(--vd-text-muted)' : 'var(--vd-text-secondary)',
                    }}
                    title={item.hidden ? 'Hidden (click to show)' : 'Visible (click to hide)'}
                    onClick={() => ctx.onToggleHidden(item.refdes)}
                  >
                    <VajraIcon name={item.hidden ? 'eyeClosed' : 'eyeOpen'} size={11} />
                  </button>
                </span>
              </div>
            );
          })}
        </div>

        <div className="vd-section-title" style={{ padding: '6px 4px 2px' }}>
          Workspaces
        </div>
        <div style={{ display: 'grid', gap: 2 }}>
          {WORKSPACE_TABS.map((wt) => (
            <button
              key={wt.id}
              type="button"
              className={`vd-btn ${ctx.activeWorkspace === wt.id ? 'vd-btn-primary' : ''}`}
              style={{ justifyContent: 'flex-start', minHeight: 20, fontSize: 10.5 }}
              onClick={() => ctx.onSwitchWorkspace(wt.id)}
            >
              {wt.title}
            </button>
          ))}
        </div>
      </div>
    </PanelErrorBoundary>
  );
};

const AccordionSection: React.FC<{ title: string; defaultOpen?: boolean; children: React.ReactNode }> = ({
  title,
  defaultOpen = true,
  children,
}) => {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div>
      <button type="button" className="vd-accordion-header" onClick={() => setOpen((o) => !o)}>
        <VajraIcon name={open ? 'chevronDown' : 'chevronRight'} size={11} />
        <span>{title}</span>
      </button>
      {open && <div style={{ padding: '6px 8px', display: 'grid', gap: 5 }}>{children}</div>}
    </div>
  );
};

const InspectorPanel: React.FC<IDockviewPanelProps> = () => {
  const ctx = React.useContext(ShellContext);
  const probe = useSyncExternalStore(
    globalCrossProbeBus.subscribeSnapshot,
    globalCrossProbeBus.getSnapshot
  );
  const revId = useDesignStore((s) => s.revId);
  const entitiesByRefdes = useDesignStore((s) => s.entitiesByRefdes);
  const transientPreviews = useDesignStore((s) => s.transientPreviews);
  const stageFreshness = useDesignStore((s) => s.stageFreshness);
  const unitMode = usePolishStore((s) => s.unitMode);

  const activeRef = probe.selection.entityIds[0] || ctx.selectedRefdes;
  const activeEntity = entitiesByRefdes[activeRef];
  const compMeta = ctx.boardComponents.find((c) => c.refdes === activeRef);
  const livePreview = transientPreviews[activeRef];
  const displayXNm = livePreview ? livePreview.x_nm : (activeEntity?.x_nm ?? 12_500_000);
  const displayYNm = livePreview ? livePreview.y_nm : (activeEntity?.y_nm ?? 15_000_000);
  const displayRotMdeg = livePreview ? livePreview.rot_mdeg : (activeEntity?.rot_mdeg ?? 0);
  const displaySide = livePreview ? livePreview.side : (activeEntity?.side ?? 'top');
  const staleCount = Object.values(stageFreshness).filter((v) => v === 'STALE').length;

  return (
    <PanelErrorBoundary panelTitle="Inspector">
      <div
        data-testid="inspector-panel"
        className="vd-scroll-slim"
        style={{ height: '100%', backgroundColor: 'var(--vd-bg-panel)', display: 'flex', flexDirection: 'column', overflowY: 'auto' }}
      >
        {/* Dynamic Entity Header */}
        <div style={{ padding: '6px 8px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--vd-border-subtle)', backgroundColor: 'var(--vd-bg-elevated)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
            <VajraIcon name="cpuChip" size={13} />
            <strong className="vd-metric" style={{ fontSize: 12 }}>{activeRef}</strong>
            <span className="vd-pill vd-metric">{activeEntity?.mpn || compMeta?.detail || 'Component'}</span>
          </div>
          <div style={{ display: 'flex', gap: 3 }}>
            <button
              type="button"
              className="vd-btn vd-btn-icon"
              title="Toggle Lock"
              onClick={() => ctx.onToggleLock(activeRef)}
            >
              <VajraIcon name={compMeta?.locked || activeEntity?.locked ? 'lockClosed' : 'lockOpen'} size={11} color={compMeta?.locked ? 'var(--vd-human-lock)' : undefined} />
            </button>
            <button
              type="button"
              className="vd-btn vd-btn-icon"
              title="Focus Entity"
              onClick={() => globalCrossProbeBus.select([activeRef], 'inspector')}
            >
              <VajraIcon name="search" size={11} />
            </button>
          </div>
        </div>

        <div style={{ padding: '5px 8px', borderBottom: '1px solid var(--vd-border-subtle)' }}>
          <div className="vd-metric" data-testid="inspector-sync-rev" style={{ fontSize: 10.5, color: 'var(--vd-pass)' }}>
            Sync rev_id: {revId} · {staleCount > 0 ? `${staleCount} STALE` : 'FRESH'}
          </div>
          <div className="vd-metric" data-testid="inspector-live-coords" style={{ fontSize: 10.5, color: 'var(--vd-text-secondary)' }}>
            {activeRef}: ({(displayXNm / 1_000_000).toFixed(2)}, {(Number(displayYNm) / 1_000_000).toFixed(2)}) mm · {displaySide}
          </div>
        </div>

        <AccordionSection title="Transform" defaultOpen>
          <ScrubInput
            label="X Pos"
            data-testid="inspector-scrub-x"
            unit={unitMode}
            value={Number((displayXNm / 1_000_000).toFixed(2))}
            onChange={(nxMm) => {
              void useDesignStore.getState().commitTx(
                'inspector-scrub',
                [{ op: 'MOVE_COMPONENT', refdes: activeRef, x_nm: Math.round(nxMm * 1_000_000), y_nm: Number(displayYNm) }],
                `Scrub ${activeRef} X=${nxMm}mm`,
                'human'
              );
            }}
          />
          <ScrubInput
            label="Y Pos"
            data-testid="inspector-scrub-y"
            unit={unitMode}
            value={Number((Number(displayYNm) / 1_000_000).toFixed(2))}
            onChange={(nyMm) => {
              void useDesignStore.getState().commitTx(
                'inspector-scrub',
                [{ op: 'MOVE_COMPONENT', refdes: activeRef, x_nm: displayXNm, y_nm: Math.round(nyMm * 1_000_000) }],
                `Scrub ${activeRef} Y=${nyMm}mm`,
                'human'
              );
            }}
          />
          <ScrubInput
            label="Rot"
            unit="deg"
            step={15}
            value={Number((displayRotMdeg / 1000).toFixed(1))}
            onChange={(deg) => {
              void useDesignStore.getState().commitTx(
                'inspector-scrub',
                [{ op: 'ROTATE_COMPONENT', refdes: activeRef, rot_mdeg: Math.round(deg * 1000) }],
                `Rotate ${activeRef} ${deg}deg`,
                'human'
              );
            }}
          />
        </AccordionSection>

        <AccordionSection title="Electrical & Part" defaultOpen={false}>
          <div className="vd-metric" style={{ fontSize: 10.5, color: 'var(--vd-text-secondary)' }}>
            MPN: {activeEntity?.mpn || compMeta?.detail || 'TPS54302'} · Pkg: {activeEntity?.package || 'SOT-23-6'}
          </div>
          <div className="vd-metric" style={{ fontSize: 10.5, color: 'var(--vd-text-secondary)' }}>
            Probe: {probe.selection.entityIds.join(', ') || ctx.selectedRefdes} · Net: {probe.activeHighlight.netId ?? 'none'} ({probe.lastLatencyMs.toFixed(2)} ms)
          </div>
        </AccordionSection>

        <AccordionSection title="Pins & Connectivity" defaultOpen={false}>
          <div className="vd-metric" style={{ fontSize: 10.5, color: 'var(--vd-text-secondary)' }}>
            Active Net: {compMeta?.net || 'SW_NODE'} · Guard: {ctx.lockedCount} human-locked
          </div>
        </AccordionSection>

        <AccordionSection title="Netclass & Rules" defaultOpen={false}>
          <div className="vd-metric" style={{ fontSize: 10.5, color: 'var(--vd-text-secondary)' }}>
            USB_HS: min_w=150um · clearance=150um · i64 nm checked
          </div>
        </AccordionSection>

        <AccordionSection title="Agent Console" defaultOpen>
          <AgentDockPanel />
        </AccordionSection>
      </div>
    </PanelErrorBoundary>
  );
};

const LazyPcb2DPanel = React.lazy(() => import('../components/Pcb2DPanel').then((m) => ({ default: m.Pcb2DPanel })));
const LazySchematic2DPanel = React.lazy(() => import('../components/Schematic2DPanel').then((m) => ({ default: m.Schematic2DPanel })));
const LazyViewport3DPanel = React.lazy(() => import('../components/Viewport3DPanel').then((m) => ({ default: m.Viewport3DPanel })));
const LazyFileExplorerPanel = React.lazy(() => import('../components/FileExplorerPanel').then((m) => ({ default: m.FileExplorerPanel })));
const LazyCodeEditorPanel = React.lazy(() => import('../components/CodeEditorPanel').then((m) => ({ default: m.CodeEditorPanel })));
const LazyTerminalPanel = React.lazy(() => import('../components/TerminalPanel').then((m) => ({ default: m.TerminalPanel })));
const LazyArchitecturePlannerPanel = React.lazy(() => import('../components/ArchitecturePlannerPanel').then((m) => ({ default: m.ArchitecturePlannerPanel })));
const LazyComponentLibraryPanel = React.lazy(() => import('../components/ComponentLibraryPanel').then((m) => ({ default: m.ComponentLibraryPanel })));
const LazyEeAuditPanel = React.lazy(() => import('../components/EeAuditPanel').then((m) => ({ default: m.EeAuditPanel })));
const LazySimulationLabPanel = React.lazy(() => import('../components/SimulationLabPanel').then((m) => ({ default: m.SimulationLabPanel })));
const LazyCosimPanel = React.lazy(() => import('../components/CosimPanel').then((m) => ({ default: m.CosimPanel })));
const LazyGerberInspectorPanel = React.lazy(() => import('../components/GerberInspectorPanel').then((m) => ({ default: m.GerberInspectorPanel })));
const LazyFabReleasePanel = React.lazy(() => import('../components/FabReleasePanel').then((m) => ({ default: m.FabReleasePanel })));
const LazyReportPreviewPanel = React.lazy(() => import('../components/ReportPreviewPanel').then((m) => ({ default: m.ReportPreviewPanel })));

const DockViewport3DPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Viewport 3D (STEP)">
    <div style={{ padding: 8, height: '100%', backgroundColor: 'var(--vd-bg-canvas)' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading Three.js + OCCT 3D engine...</div>}>
        <LazyViewport3DPanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockFileExplorerPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Files">
    <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading workspace files...</div>}>
      <LazyFileExplorerPanel />
    </Suspense>
  </PanelErrorBoundary>
);

const DockCodeEditorPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Code Editor">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading Monaco Editor...</div>}>
        <LazyCodeEditorPanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockTerminalPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Terminal">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading PTY Terminal...</div>}>
        <LazyTerminalPanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockArchitecturePlannerPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="System Architecture (xyflow)">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading xyflow System Architecture...</div>}>
        <LazyArchitecturePlannerPanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockComponentLibraryPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Component Knowledge Graph">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading DuckDB Knowledge Graph...</div>}>
        <LazyComponentLibraryPanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockEeAuditPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="EE Audit (Z3/SymPy)">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading Senior EE Verification Brain...</div>}>
        <LazyEeAuditPanel autoRun={false} />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockSimulationLabPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="SPICE Virtual Lab">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading ngspice Virtual Lab...</div>}>
        <LazySimulationLabPanel autoRun={false} />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockCosimPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="MCU Co-Simulation">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading MCU Digital Twin...</div>}>
        <LazyCosimPanel autoRun={false} />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockGerberInspectorPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Gerber Inspector">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading Gerber Layer Viewer...</div>}>
        <LazyGerberInspectorPanel autoLoad={false} />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockFabReleasePanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Fab Release">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading Fab Release Package...</div>}>
        <LazyFabReleasePanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockReportPreviewPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Engineering Dossier">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', overflowY: 'auto' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading Engineering Dossier Preview...</div>}>
        <LazyReportPreviewPanel />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockPcb2DPanel: React.FC<IDockviewPanelProps> = () => {
  const ctx = React.useContext(ShellContext);
  return (
    <PanelErrorBoundary panelTitle="PCB 2D (.kicad_pcb)">
      <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)' }}>
        <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading KiCanvas PCB engine...</div>}>
          <LazyPcb2DPanel
            layersVisible={ctx.layersVisible}
            ratsnestVisible={ctx.ratsnestVisible}
            lockRingsVisible={ctx.lockRingsVisible}
            useLegacyCanvasTestId={false}
          />
        </Suspense>
      </div>
    </PanelErrorBoundary>
  );
};

const DockSchematic2DPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="Schematic 2D (.kicad_sch)">
    <div style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)' }}>
      <Suspense fallback={<div className="vd-metric" style={{ padding: 8 }}>Loading KiCanvas Schematic engine...</div>}>
        <LazySchematic2DPanel useLegacySvgTestId={false} />
      </Suspense>
    </div>
  </PanelErrorBoundary>
);

const DockMcpAppPanel: React.FC<IDockviewPanelProps> = () => (
  <PanelErrorBoundary panelTitle="MCP App">
    <div
      data-testid="mcp-app-dock-panel"
      style={{ padding: 6, height: '100%', backgroundColor: 'var(--vd-bg-canvas)', color: 'var(--vd-text-primary)', overflowY: 'auto' }}
    >
      <div className="vd-metric" style={{ fontSize: 11, color: 'var(--vd-text-secondary)' }}>
        Sandboxed MCP App host (`text/html;profile=mcp-app`, `connect-src 'none'`).
      </div>
    </div>
  </PanelErrorBoundary>
);

export const DOCK_COMPONENTS = {
  viewport: ViewportPanel,
  pcb2d: DockPcb2DPanel,
  schematic2d: DockSchematic2DPanel,
  viewport3d: DockViewport3DPanel,
  fileExplorer: DockFileExplorerPanel,
  codeEditor: DockCodeEditorPanel,
  terminal: DockTerminalPanel,
  architecture: DockArchitecturePlannerPanel,
  componentLibrary: DockComponentLibraryPanel,
  eeAudit: DockEeAuditPanel,
  simLab: DockSimulationLabPanel,
  cosimLab: DockCosimPanel,
  gerberInspector: DockGerberInspectorPanel,
  fabRelease: DockFabReleasePanel,
  reportPreview: DockReportPreviewPanel,
  explorer: ExplorerPanel,
  inspector: InspectorPanel,
  mcpAppPanel: DockMcpAppPanel,
};

export const PANEL_CATALOG: Record<string, { component: keyof typeof DOCK_COMPONENTS; title: string; renderer?: 'onlyWhenVisible' | 'always' }> = {
  viewport_panel: { component: 'viewport', title: 'Workspace' },
  pcb2d_panel: { component: 'pcb2d', title: 'PCB 2D' },
  schematic2d_panel: { component: 'schematic2d', title: 'Schematic 2D' },
  viewport3d_panel: { component: 'viewport3d', title: '3D View' },
  code_editor_panel: { component: 'codeEditor', title: 'Code Editor' },
  terminal_panel: { component: 'terminal', title: 'Terminal' },
  architecture_panel: { component: 'architecture', title: 'System Plan' },
  ee_audit_panel: { component: 'eeAudit', title: 'Design Audit' },
  sim_lab_panel: { component: 'simLab', title: 'SPICE Lab' },
  cosim_panel: { component: 'cosimLab', title: 'Firmware Co-Sim' },
  gerber_panel: { component: 'gerberInspector', title: 'Gerber Inspector' },
  fab_release_panel: { component: 'fabRelease', title: 'Fab Release' },
  report_preview_panel: { component: 'reportPreview', title: 'Dossier' },
  mcp_app_panel: { component: 'mcpAppPanel', title: 'MCP App', renderer: 'always' },
};
