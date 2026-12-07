import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import type { BoardViewer, KicadPCB } from '@vajradhir/kicanvas-core';
import { globalKiCadSyncStore, useKiCadSync } from '../kicadSyncClient';
import { globalSpiceOverlayStore, useSpiceOverlay } from '../spiceSimStore';
import { globalPiHeatmapStore, lookupPiSampleAtWorldMm, usePiHeatmap } from '../piHeatmapStore';
import { useMcadThermal } from '../mcadThermalStore';
import { useDesignStore } from '../store/useDesignStore';
import { getProvenanceBannerMeta, resolveDataProvenanceState, selectPcbSourceText, type DataProvenanceState } from '../dataProvenance';
import { computeAlignmentGuides, computeAltRedlineDistance, emitLiveCursorCoords, useUnifiedViewport, type AlignmentGuide, type RedlineDistance } from '../hooks/useUnifiedViewport';
import { MM_TO_NM, type AiGhostSuggestion, type FootprintScreenItem, type PcbTool } from './pcb/pcbTypes';
import { usePcbKiCanvas } from './pcb/usePcbKiCanvas';
import { Pcb2DToolbar } from './pcb/Pcb2DToolbar';
import { Pcb2DOverlays } from './pcb/Pcb2DOverlays';
export interface Pcb2DPanelProps {
  layersVisible?: boolean;
  ratsnestVisible?: boolean;
  lockRingsVisible?: boolean;
  useLegacyCanvasTestId?: boolean;
  isDemoMode?: boolean;
}

export const Pcb2DPanel: React.FC<Pcb2DPanelProps> = ({
  layersVisible = true,
  ratsnestVisible = true,
  lockRingsVisible = true,
  useLegacyCanvasTestId = true,
  isDemoMode: isDemoModeProp = false,
}) => {
  const sync = useKiCadSync();
  const [demoMode, setDemoMode] = useState(isDemoModeProp);
  const demoModeRef = useRef(demoMode);
  demoModeRef.current = demoMode;
  const probe = useSyncExternalStore(
    globalCrossProbeBus.subscribeSnapshot,
    globalCrossProbeBus.getSnapshot
  );

  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const viewerRef = useRef<BoardViewer | null>(null);
  const pcbDocRef = useRef<KicadPCB | null>(null);
  const kcModuleRef = useRef<typeof import('@vajradhir/kicanvas-core') | null>(null);
  const initialFitDoneRef = useRef(false);
  const cursorWorldMmRef = useRef<{ xMm: number; yMm: number } | null>(null);
  const cursorReadoutRef = useRef<HTMLSpanElement | null>(null);

  const spiceOverlay = useSpiceOverlay();
  const piHeatmap = usePiHeatmap();
  const mcadThermal = useMcadThermal();
  const transientPreviews = useDesignStore((s) => s.transientPreviews);
  const [tool, setTool] = useState<PcbTool>('select');
  const [activeLayer, setActiveLayer] = useState<'F.Cu' | 'B.Cu'>('F.Cu');
  const [pourFilled, setPourFilled] = useState(false);
  const [backendLabel, setBackendLabel] = useState<'WebGL2' | 'Canvas2D' | 'Initializing'>('Initializing');
  const [statusNote, setStatusNote] = useState('KiCanvas WebGL2/Canvas2D synced');
  const [fpItems, setFpItems] = useState<FootprintScreenItem[]>([]);
  const [dragRefdes, setDragRefdes] = useState<string | null>(null);
  const [dragPreviewMm, setDragPreviewMm] = useState<{ refdes: string; xMm: number; yMm: number } | null>(null);
  const [alignGuides, setAlignGuides] = useState<AlignmentGuide[]>([]);
  const [altRedline, setAltRedline] = useState<RedlineDistance | null>(null);
  const [routeStartMm, setRouteStartMm] = useState<{ xMm: number; yMm: number } | null>(null);
  const [routeCursorMm, setRouteCursorMm] = useState<{ xMm: number; yMm: number } | null>(null);
  const [aiGhost, setAiGhost] = useState<AiGhostSuggestion | null>(null);
  const [viewportTick, setViewportTick] = useState(0);
  const [routeBusy, setRouteBusy] = useState(false);
  const [routeSummary, setRouteSummary] = useState('');
  const [ghostSegments, setGhostSegments] = useState<
    Array<{ x1_nm: number; y1_nm: number; x2_nm: number; y2_nm: number; layer: string; net_name: string }>
  >([]);
  const [lockedTraceOverlay, setLockedTraceOverlay] = useState<{
    trace_id: string;
    net_name: string;
    x1_nm: number;
    y1_nm: number;
    x2_nm: number;
    y2_nm: number;
    sha256: string;
  } | null>(null);

  const selectedRefdes = probe.selection.entityIds[0] ?? fpItems[0]?.refdes ?? 'none';

  const provenance: DataProvenanceState = resolveDataProvenanceState({
    isDemoMode: demoMode,
    loaded: sync.loaded,
    loading: sync.loading,
    error: sync.error,
    wsConnected: sync.wsConnected,
    hasContent: Boolean(sync.pcbText.trim()),
    entityCount: fpItems.length || (sync.pcbText.includes('(footprint ') ? 1 : 0),
  });
  const provenanceMeta = getProvenanceBannerMeta(provenance, sync.error);

  const projectOverlay = useCallback(() => {
    const viewer = viewerRef.current;
    const doc = pcbDocRef.current;
    const kc = kcModuleRef.current;
    if (!viewer || !doc || !kc || !viewer.viewport?.camera) return;
    const cam = viewer.viewport.camera;

    const nextItems: FootprintScreenItem[] = [];
    for (const fp of doc.footprints) {
      const ref = fp.reference || fp.uuid || 'FP';
      const xMm = fp.at?.position?.x ?? 0;
      const yMm = fp.at?.position?.y ?? 0;
      const rotDeg = fp.at?.rotation ?? 0;
      const layerName = String((fp as { layer?: string }).layer ?? 'F.Cu');
      const padNets = Array.from(
        new Set(
          ((fp as { pads?: Array<{ net?: { name?: string } }> }).pads ?? [])
            .map((p) => p.net?.name?.trim() || '')
            .filter((n) => n && n !== 'NC')
        )
      );
      const centerScreen = cam.world_to_screen(new kc.Vec2(xMm, yMm));
      const bbox = fp.bbox;
      let screenW = 28;
      let screenH = 22;
      if (bbox && bbox.valid) {
        const tl = cam.world_to_screen(new kc.Vec2(bbox.x, bbox.y));
        const br = cam.world_to_screen(new kc.Vec2(bbox.x2, bbox.y2));
        screenW = Math.max(18, Math.abs(br.x - tl.x));
        screenH = Math.max(18, Math.abs(br.y - tl.y));
      }
      nextItems.push({
        refdes: ref,
        uuid: fp.uuid || ref,
        value: fp.value || '',
        locked: Boolean(fp.locked),
        side: layerName.includes('B.') ? 'bottom' : 'top',
        nets: padNets,
        worldXMm: xMm,
        worldYMm: yMm,
        rotDeg,
        screenX: centerScreen.x,
        screenY: centerScreen.y,
        screenW,
        screenH,
      });
    }
    setFpItems(nextItems);
    setViewportTick((t) => t + 1);
  }, []);

  // Initialize KiCanvas BoardViewer lazily so entry chunk < 400KB
  const { toWorldMm, commitMove, handleToggleLock } = usePcbKiCanvas({ canvasRef, containerRef, viewerRef, pcbDocRef, kcModuleRef, setBackendLabel, setStatusNote, projectOverlay, sync, demoMode, demoModeRef, initialFitDoneRef, setFpItems, fpItems, provenance, layersVisible });

  const handleRotate = async (targetRef: string) => {
    const item = fpItems.find((f) => f.refdes === targetRef);
    const nextDeg = ((item?.rotDeg ?? 0) + 90) % 360;
    await globalKiCadSyncStore.dispatchOps(
      `Rotate ${targetRef} +90 deg`,
      [{ op: 'ROTATE_COMPONENT', component_id: targetRef, rot_mdeg: Math.round(nextDeg * 1000) }],
      'human',
      targetRef
    );
  };

  const handleSpawnAiGhost = () => {
    const unlocked = fpItems.find((f) => !f.locked) ?? fpItems[0];
    const targetRef = unlocked?.refdes ?? 'C1';
    const xMm = (unlocked?.worldXMm ?? 20) + 1.5;
    const yMm = (unlocked?.worldYMm ?? 20) + 0.5;
    setAiGhost({
      id: `ghost-${Date.now()}`,
      refdes: targetRef,
      description: `Shift ${targetRef} +1.5 mm for shorter SW loop`,
      targetXNm: Math.round(xMm * MM_TO_NM),
      targetYNm: Math.round(yMm * MM_TO_NM),
    });
  };

  const handleTestAgentLockViolation = async () => {
    const locked = fpItems.find((f) => f.locked)?.refdes ?? 'J1';
    await globalKiCadSyncStore.dispatchOps(
      `Agent attempted relocation of human-locked ${locked}`,
      [{ op: 'MOVE_COMPONENT', component_id: locked, x_nm: 10_000_000, y_nm: 20_000_000 }],
      'agent',
      locked
    );
  };

  const handleFlipSide = async (targetRef: string) => {
    const item = fpItems.find((f) => f.refdes === targetRef);
    const nextSide = item?.side === 'bottom' ? 'top' : 'bottom';
    await globalKiCadSyncStore.dispatchOps(
      `Flip ${targetRef} to ${nextSide}`,
      [{ op: 'FLIP_SIDE', component_id: targetRef, side: nextSide }],
      'human',
      targetRef
    );
    setStatusNote(`Flipped ${targetRef} to ${nextSide}`);
  };

  const handleDeleteSelected = async (targetRef: string) => {
    const item = fpItems.find((f) => f.refdes === targetRef);
    if (!item || item.locked) return;
    await globalKiCadSyncStore.dispatchOps(
      `Delete ${targetRef}`,
      [{ op: 'DELETE_COMPONENT', component_id: targetRef }],
      'human',
      targetRef
    );
    setStatusNote(`Deleted ${targetRef}`);
  };

  const viewport = useUnifiedViewport({
    onZoom: (factor, clientX, clientY) => {
      const viewer = viewerRef.current;
      const canvas = canvasRef.current;
      const kc = kcModuleRef.current;
      if (!viewer?.viewport?.camera || !canvas || !kc) return;
      const cam = viewer.viewport.camera;
      const rect = canvas.getBoundingClientRect();
      const before = cam.screen_to_world(new kc.Vec2(clientX - rect.left, clientY - rect.top));
      cam.zoom = Math.max(0.5, Math.min(200, cam.zoom * factor));
      const after = cam.screen_to_world(new kc.Vec2(clientX - rect.left, clientY - rect.top));
      cam.center = new kc.Vec2(cam.center.x + (before.x - after.x), cam.center.y + (before.y - after.y));
      viewer.draw();
      projectOverlay();
    },
    onPanDelta: (dxPx, dyPx) => {
      const viewer = viewerRef.current;
      const kc = kcModuleRef.current;
      if (!viewer?.viewport?.camera || !kc) return;
      const cam = viewer.viewport.camera;
      cam.center = new kc.Vec2(cam.center.x - dxPx / cam.zoom, cam.center.y - dyPx / cam.zoom);
      viewer.draw();
      projectOverlay();
    },
    onFit: () => {
      viewerRef.current?.zoom_to_board();
      projectOverlay();
    },
  });

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.code === 'Space') {
      e.preventDefault();
      viewport.setSpaceHeld(true);
      return;
    }
    const k = e.key.toLowerCase();
    if (e.shiftKey && k === 'f') {
      e.preventDefault();
      void handleFlipSide(selectedRefdes);
    } else if (k === '0' || k === 'f' || e.key === 'Home') {
      e.preventDefault();
      viewerRef.current?.zoom_to_board();
      projectOverlay();
    } else if (k === 'x') {
      e.preventDefault();
      setTool((t) => (t === 'route' ? 'select' : 'route'));
      setRouteStartMm(null);
      setRouteCursorMm(null);
    } else if (k === 'b') {
      e.preventDefault();
      setPourFilled((prev) => !prev);
      viewerRef.current?.draw();
      setStatusNote((prev) => (prev.includes('refilled') ? 'Copper zones hidden' : 'Copper zones refilled (GND/B.Cu)'));
    } else if (k === 'g') {
      e.preventDefault();
      setTool((t) => (t === 'drag' ? 'select' : 'drag'));
    } else if (k === 'r') {
      e.preventDefault();
      void handleRotate(selectedRefdes);
    } else if (k === 'l') {
      e.preventDefault();
      void handleToggleLock(selectedRefdes);
    } else if (k === 'v') {
      e.preventDefault();
      if (tool === 'route' && routeStartMm && cursorWorldMmRef.current) {
        const pt = cursorWorldMmRef.current;
        const xNm = Math.round(pt.xMm * MM_TO_NM);
        const yNm = Math.round(pt.yMm * MM_TO_NM);
        const nextLayer = activeLayer === 'F.Cu' ? 'B.Cu' : 'F.Cu';
        void globalKiCadSyncStore.dispatchOps(
          'Mid-route Via & Layer Switch',
          [
            {
              op: 'ADD_TRACE_SEGMENT',
              net_name: 'SW_NODE',
              layer_name: activeLayer,
              x1_nm: Math.round(routeStartMm.xMm * MM_TO_NM),
              y1_nm: Math.round(routeStartMm.yMm * MM_TO_NM),
              x2_nm: xNm,
              y2_nm: yNm,
              width_nm: 250000,
            },
            { op: 'ADD_VIA', net_name: 'SW_NODE', x_nm: xNm, y_nm: yNm, diameter_nm: 600000, drill_nm: 300000 },
          ],
          'human',
          'via'
        );
        setActiveLayer(nextLayer);
        setRouteStartMm(pt);
        setStatusNote(`Dropped via -> switched layer to ${nextLayer}`);
      } else {
        setTool('via');
      }
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      void handleDeleteSelected(selectedRefdes);
    } else if (k === 'escape') {
      setDragRefdes(null);
      setDragPreviewMm(null);
      setAlignGuides([]);
      setAltRedline(null);
      setRouteStartMm(null);
      setRouteCursorMm(null);
      setTool('select');
    }
  };

  const handleKeyUp = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.code === 'Space') {
      viewport.setSpaceHeld(false);
    }
    if (!e.altKey && altRedline) {
      setAltRedline(null);
    }
  };

  // Compute 45-degree two-segment preview polyline in screen coordinates
  const routePreviewSvgPoints = useMemo(() => {
    const viewer = viewerRef.current;
    const kc = kcModuleRef.current;
    if (!routeStartMm || !routeCursorMm || !viewer?.viewport?.camera || !kc) return null;
    const dx = routeCursorMm.xMm - routeStartMm.xMm;
    const dy = routeCursorMm.yMm - routeStartMm.yMm;
    const diag = Math.min(Math.abs(dx), Math.abs(dy));
    const midX = routeStartMm.xMm + Math.sign(dx) * diag;
    const midY = routeStartMm.yMm + Math.sign(dy) * diag;
    const p1 = viewer.viewport.camera.world_to_screen(new kc.Vec2(routeStartMm.xMm, routeStartMm.yMm));
    const pMid = viewer.viewport.camera.world_to_screen(new kc.Vec2(midX, midY));
    const p2 = viewer.viewport.camera.world_to_screen(new kc.Vec2(routeCursorMm.xMm, routeCursorMm.yMm));
    return { p1, pMid, p2, midX, midY };
  }, [routeStartMm, routeCursorMm, viewportTick]);

  // Live ratsnest lines connecting footprints sharing common nets
  const ratsnestLines = useMemo(() => {
    if (!ratsnestVisible || fpItems.length < 2) return [];
    const byNet = new Map<string, FootprintScreenItem[]>();
    for (const fp of fpItems) {
      for (const net of fp.nets) {
        const list = byNet.get(net) ?? [];
        list.push(fp);
        byNet.set(net, list);
      }
    }
    const lines: Array<{ net: string; x1: number; y1: number; x2: number; y2: number }> = [];
    for (const [net, items] of byNet.entries()) {
      for (let i = 0; i < items.length - 1; i++) {
        lines.push({
          net,
          x1: items[i].screenX,
          y1: items[i].screenY,
          x2: items[i + 1].screenX,
          y2: items[i + 1].screenY,
        });
      }
    }
    return lines.slice(0, 80);
  }, [fpItems, ratsnestVisible]);

  const activeHighlightNet = probe.activeHighlight.netId ?? spiceOverlay.activeProbeNet ?? null;

  // Project DRC markers to screen space
  const drcScreenMarkers = useMemo(() => {
    const viewer = viewerRef.current;
    const kc = kcModuleRef.current;
    if (!viewer?.viewport?.camera || !kc) return [];
    return sync.drcFindings.map((f, idx) => {
      const xMm = f.pos_nm.x_nm / MM_TO_NM;
      const yMm = f.pos_nm.y_nm / MM_TO_NM;
      const pt = viewer.viewport.camera.world_to_screen(new kc.Vec2(xMm, yMm));
      return { ...f, idx, sx: pt.x, sy: pt.y };
    });
  }, [sync.drcFindings, viewportTick]);

  return (
    <div
      ref={containerRef}
      data-testid="pcb-2d-panel"
      tabIndex={0}
      onKeyDown={handleKeyDown}
      onKeyUp={handleKeyUp}
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        minHeight: 360,
        gap: 6,
        outline: 'none',
        position: 'relative',
      }}
    >
      {/* Persistent Data Provenance Banner */}
      <div
        data-testid="pcb-provenance-banner"
        data-provenance={provenance}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          padding: '4px 8px',
          borderRadius: 4,
          fontSize: 11,
          border: '1px solid var(--vd-border-subtle)',
          backgroundColor:
            provenanceMeta.tone === 'error'
              ? 'rgba(194,75,75,0.16)'
              : provenanceMeta.tone === 'demo'
                ? 'rgba(167,139,250,0.16)'
                : provenanceMeta.tone === 'warn'
                  ? 'rgba(245,158,11,0.14)'
                  : 'var(--vd-bg-panel)',
          color: 'var(--vd-text-primary)',
        }}
      >
        <span>
          <strong>{provenanceMeta.label}</strong> — {provenanceMeta.detail}
        </span>
        <button
          type="button"
          data-testid="pcb-toggle-demo-btn"
          className="vd-btn"
          style={{ minHeight: 20, padding: '1px 6px', fontSize: 10 }}
          onClick={() => setDemoMode((v) => !v)}
        >
          {demoMode ? 'Exit Demo' : 'Demo Fixture'}
        </button>
      </div>

      <Pcb2DToolbar ctx={{ tool, setTool, setRouteStartMm, setRouteCursorMm, activeLayer, setActiveLayer, pourFilled, setPourFilled, routeBusy, setRouteBusy, routeSummary, setRouteSummary, sync, piHeatmap, mcadThermal, backendLabel, setStatusNote, setGhostSegments, handleSpawnAiGhost, fpItems, viewerRef, handleRotate, selectedRefdes, handleToggleLock, handleTestAgentLockViolation, projectOverlay, spiceOverlay, setLockedTraceOverlay }} />
      <div
        onWheelCapture={(e) => {
          e.stopPropagation();
          viewport.handleWheel(e);
        }}
        onPointerDownCapture={(e) => {
          if (e.button === 1 || e.button === 2 || (e.button === 0 && viewport.isSpaceHeld())) {
            viewport.handlePointerDown(e);
          }
        }}
        onContextMenu={viewport.handleContextMenu}
        style={{
          position: 'relative',
          flex: 1,
          minHeight: 300,
          backgroundColor: '#0B0E14',
          border: '1px solid var(--vd-border-subtle)',
          borderRadius: 6,
          overflow: 'hidden',
        }}
        onPointerMove={(e) => {
          viewport.handlePointerMove(e);
          const w = toWorldMm(e.clientX, e.clientY);
          if (w) {
            cursorWorldMmRef.current = w;
            emitLiveCursorCoords(w.xMm, w.yMm, activeLayer);
            if (cursorReadoutRef.current) {
              cursorReadoutRef.current.textContent = `${w.xMm.toFixed(3)} mm, ${w.yMm.toFixed(3)} mm`;
            }
            if (piHeatmap.enabled && piHeatmap.result) {
              globalPiHeatmapStore.setHoverSample(lookupPiSampleAtWorldMm(piHeatmap.result, w.xMm, w.yMm));
            }
            if (routeStartMm) {
              setRouteCursorMm(w);
            }
            if (e.altKey) {
              const sel = fpItems.find((f) => f.refdes === selectedRefdes);
              if (sel) {
                setAltRedline(computeAltRedlineDistance({ xMm: sel.worldXMm, yMm: sel.worldYMm }, w));
              }
            } else if (altRedline) {
              setAltRedline(null);
            }
          }
          if (dragRefdes && w) {
            const aligned = computeAlignmentGuides(dragRefdes, w.xMm, w.yMm, fpItems);
            setAlignGuides(aligned.guides);
            setDragPreviewMm({ refdes: dragRefdes, xMm: aligned.snappedX, yMm: aligned.snappedY });
            useDesignStore.getState().setTransientPreview({
              refdes: dragRefdes,
              x_nm: Math.round(aligned.snappedX * MM_TO_NM),
              y_nm: Math.round(aligned.snappedY * MM_TO_NM),
              rot_mdeg: 0,
              side: 'top',
              sourcePaneId: 'pcb2d',
              timestamp: performance.now(),
            });
          }
        }}
        onPointerUp={async (e) => {
          viewport.handlePointerUp(e);
          if (dragRefdes && dragPreviewMm) {
            const target = fpItems.find((f) => f.refdes === dragRefdes);
            const r = dragPreviewMm.refdes;
            const x = dragPreviewMm.xMm;
            const y = dragPreviewMm.yMm;
            setDragRefdes(null);
            setDragPreviewMm(null);
            setAlignGuides([]);
            useDesignStore.getState().clearTransientPreview(r);
            await commitMove(r, x, y, target?.rotDeg ?? 0);
            return;
          }
          if (tool === 'via') {
            const w = toWorldMm(e.clientX, e.clientY);
            if (w) {
              const xNm = Math.round(w.xMm * MM_TO_NM);
              const yNm = Math.round(w.yMm * MM_TO_NM);
              setStatusNote(`Dropped via at (${xNm} nm, ${yNm} nm)`);
              await globalKiCadSyncStore.dispatchOps(
                'Drop via from Pcb2DPanel',
                [{ op: 'ADD_VIA', net_name: 'GND', x_nm: xNm, y_nm: yNm, diameter_nm: 600000, drill_nm: 300000 }],
                'human',
                'via'
              );
              setTool('select');
            }
          } else if (tool === 'route') {
            const w = toWorldMm(e.clientX, e.clientY);
            if (!w) return;
            if (!routeStartMm) {
              setRouteStartMm(w);
              setRouteCursorMm(w);
              setStatusNote(`Route anchor (${w.xMm.toFixed(2)}, ${w.yMm.toFixed(2)} mm) on ${activeLayer} — press V for via, click target`);
            } else {
              const dx = w.xMm - routeStartMm.xMm;
              const dy = w.yMm - routeStartMm.yMm;
              const diag = Math.min(Math.abs(dx), Math.abs(dy));
              const midX = routeStartMm.xMm + Math.sign(dx) * diag;
              const midY = routeStartMm.yMm + Math.sign(dy) * diag;
              const ops: Array<Record<string, unknown>> = [
                {
                  op: 'ADD_TRACE_SEGMENT',
                  net_name: 'SW_NODE',
                  layer_name: activeLayer,
                  x1_nm: Math.round(routeStartMm.xMm * MM_TO_NM),
                  y1_nm: Math.round(routeStartMm.yMm * MM_TO_NM),
                  x2_nm: Math.round(midX * MM_TO_NM),
                  y2_nm: Math.round(midY * MM_TO_NM),
                  width_nm: 250000,
                },
              ];
              if (Math.hypot(w.xMm - midX, w.yMm - midY) > 0.05) {
                ops.push({
                  op: 'ADD_TRACE_SEGMENT',
                  net_name: 'SW_NODE',
                  layer_name: activeLayer,
                  x1_nm: Math.round(midX * MM_TO_NM),
                  y1_nm: Math.round(midY * MM_TO_NM),
                  x2_nm: Math.round(w.xMm * MM_TO_NM),
                  y2_nm: Math.round(w.yMm * MM_TO_NM),
                  width_nm: 250000,
                });
              }
              setRouteStartMm(null);
              setRouteCursorMm(null);
              await globalKiCadSyncStore.dispatchOps('Add 45-deg route segment', ops, 'human', 'SW_NODE');
              setStatusNote(`Committed 45° route segment on ${activeLayer}`);
            }
          }
        }}
      >
        <canvas
          ref={canvasRef}
          data-testid={useLegacyCanvasTestId ? 'pcb-engine-canvas' : 'pcb-kicanvas-canvas'}
          aria-label="KiCanvas 2D PCB Viewport"
          style={{ width: '100%', height: '100%', display: 'block', backgroundColor: '#0B0E14' }}
        />

        <Pcb2DOverlays ctx={{ pourFilled, piHeatmap, fpItems, probe, dragRefdes, dragPreviewMm, transientPreviews, sync, alignGuides, altRedline, routeStartMm, routeCursorMm, activeLayer, aiGhost, setAiGhost, spiceOverlay, ghostSegments, mcadThermal, drcScreenMarkers, ratsnestLines, activeHighlightNet, tool, setDragRefdes, setDragPreviewMm, routePreviewSvgPoints, lockedTraceOverlay, setLockedTraceOverlay, layersVisible, ratsnestVisible, lockRingsVisible, selectedRefdes, viewerRef, kcModuleRef, handleToggleLock, setStatusNote }} />
      </div>

      <div
        className="vd-metric"
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          fontSize: 11,
          color: 'var(--vd-text-secondary)',
          padding: '2px 4px',
        }}
      >
        <span>{statusNote}</span>
        <span>
          Cursor:{' '}
          <span ref={cursorReadoutRef}>—</span>
          {' '}· Layer: {activeLayer} · Selected: {selectedRefdes}
        </span>
      </div>
    </div>
  );
};
