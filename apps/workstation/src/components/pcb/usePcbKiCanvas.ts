import { useEffect } from 'react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { globalKiCadSyncStore } from '../../kicadSyncClient';
import type { KicadPCB } from '@vajradhir/kicanvas-core';
import { resolveDataProvenanceState, selectPcbSourceText } from '../../dataProvenance';
import { MM_TO_NM, OFFLINE_FALLBACK_PCB } from './pcbTypes';

export function usePcbKiCanvas(ctx: Record<string, any>) {
  const {
    canvasRef, viewerRef, pcbDocRef, kcModuleRef, setBackendLabel, setStatusNote,
    projectOverlay, sync, demoMode, demoModeRef, initialFitDoneRef, setFpItems, fpItems, containerRef, provenance, layersVisible,
  } = ctx;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let disposed = false;

    void import('@vajradhir/kicanvas-core').then(async (kc) => {
      if (disposed) return;
      kcModuleRef.current = kc;
      const viewer = new kc.BoardViewer(canvas, true, kc.SILICON_DARKROOM_BOARD_THEME);
      viewerRef.current = viewer;

      await viewer.setup();
      setBackendLabel(viewer.rendererBackend === 'webgl2' ? 'WebGL2' : 'Canvas2D');

      viewer.addEventListener('kicanvas:select', (ev) => {
        const detail = (ev as CustomEvent<{ item?: unknown }>).detail;
        const item = detail?.item as { reference?: string } | undefined;
        if (item?.reference) {
          globalCrossProbeBus.select([item.reference], 'pcb');
        }
        projectOverlay();
      });

      const onRedraw = () => projectOverlay();
      canvas.addEventListener('panzoom', onRedraw);
      canvas.addEventListener('kicanvas:context-lost', () => {
        setStatusNote('WebGL context lost — Canvas2D fallback ready');
      });
      canvas.addEventListener('kicanvas:context-restored', () => {
        setStatusNote('WebGL context restored');
        projectOverlay();
      });

      const snap = globalKiCadSyncStore.getSnapshot();
      const initProv = resolveDataProvenanceState({
        isDemoMode: demoModeRef.current,
        loaded: snap.loaded,
        loading: snap.loading,
        error: snap.error,
        wsConnected: snap.wsConnected,
        hasContent: Boolean(snap.pcbText.trim()),
        entityCount: snap.pcbText.includes('(footprint ') ? 1 : 0,
      });
      const latestText = selectPcbSourceText(initProv, snap.pcbText, OFFLINE_FALLBACK_PCB);
      const isReal = initProv !== 'DEMO_FIXTURE' && initProv !== 'EMPTY_PROJECT' && initProv !== 'SYNC_ERROR';
      const doc = new kc.KicadPCB('active.kicad_pcb', latestText);
      pcbDocRef.current = doc;
      await viewer.load(doc);
      viewer.zoom_to_board();
      initialFitDoneRef.current = isReal;
      projectOverlay();
    });

    const container = containerRef.current;
    let observer: ResizeObserver | null = null;
    if (container && typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(() => {
        const viewer = viewerRef.current;
        if (viewer?.renderer && container.clientWidth > 0 && container.clientHeight > 0) {
          viewer.renderer.update_canvas_size();
          if (!Number.isFinite(viewer.viewport?.camera?.zoom ?? 0) || (viewer.viewport?.camera?.zoom ?? 0) <= 0) {
            viewer.zoom_to_board();
          }
          viewer.draw();
          projectOverlay();
        }
      });
      observer.observe(container);
    }

    return () => {
      disposed = true;
      observer?.disconnect();
      viewerRef.current?.dispose();
      viewerRef.current = null;
    };
  }, [projectOverlay]);

  // Reload PCB file when P1 pushes a delta or provenance state switches (live vs empty vs demo)
  useEffect(() => {
    const viewer = viewerRef.current;
    const kc = kcModuleRef.current;
    if (!viewer || !kc) return;
    const nextText = selectPcbSourceText(provenance, sync.pcbText, OFFLINE_FALLBACK_PCB);
    if (!nextText) return;
    let active = true;

    const cam = viewer.viewport?.camera;
    const savedCenter = cam && initialFitDoneRef.current ? cam.center.copy() : null;
    const savedZoom = cam && initialFitDoneRef.current ? cam.zoom : null;

    let nextDoc: KicadPCB;
    try {
      nextDoc = new kc.KicadPCB('active.kicad_pcb', nextText);
    } catch (err) {
      setStatusNote(err instanceof Error ? `PCB parse error: ${err.message}` : 'PCB parse error');
      return;
    }
    pcbDocRef.current = nextDoc;
    void viewer.load(nextDoc).then(() => {
      if (!active) return;
      if (savedCenter && savedZoom && viewer.viewport?.camera && provenance !== 'EMPTY_PROJECT') {
        viewer.viewport.camera.center = savedCenter;
        viewer.viewport.camera.zoom = savedZoom;
        viewer.draw();
      } else {
        viewer.zoom_to_board();
        initialFitDoneRef.current = provenance !== 'DEMO_FIXTURE' && provenance !== 'EMPTY_PROJECT';
      }
      projectOverlay();
    });

    return () => {
      active = false;
    };
  }, [sync.pcbText, sync.pcbSha256, provenance, projectOverlay]);

  // Toggle copper opacity when Layers button changes in shell
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !viewer.layers) return;
    try {
      viewer.track_opacity = layersVisible ? 1.0 : 0.25;
    } catch {
      /* ignore before initial load */
    }
  }, [layersVisible]);

  // Cross-ProbeBus incoming selection & DRC marker framing (<16ms)
  useEffect(() => {
    const unsubSel = globalCrossProbeBus.onSelection((ev) => {
      if (ev.source === 'pcb') return;
      const viewer = viewerRef.current;
      const doc = pcbDocRef.current;
      const kc = kcModuleRef.current;
      if (!viewer || !doc || !kc || !ev.entityIds.length) return;
      const targetRef = ev.entityIds[0];
      const fp = doc.find_footprint(targetRef);
      if (fp) {
        viewer.select(fp);
        if (viewer.viewport?.camera && fp.at?.position) {
          viewer.viewport.camera.center = new kc.Vec2(fp.at.position.x, fp.at.position.y);
          viewer.draw();
        }
        projectOverlay();
      }
    });

    const unsubDrc = globalCrossProbeBus.onDrcFocus((ev) => {
      const viewer = viewerRef.current;
      const kc = kcModuleRef.current;
      if (!viewer?.viewport?.camera || !kc) return;
      const cx = (ev.bboxNm[0] + ev.bboxNm[2]) / 2 / MM_TO_NM;
      const cy = (ev.bboxNm[1] + ev.bboxNm[3]) / 2 / MM_TO_NM;
      viewer.viewport.camera.center = new kc.Vec2(cx, cy);
      viewer.viewport.camera.zoom = Math.max(viewer.viewport.camera.zoom, 18);
      viewer.draw();
      projectOverlay();
    });

    return () => {
      unsubSel();
      unsubDrc();
    };
  }, [projectOverlay]);

  const toWorldMm = (clientX: number, clientY: number): { xMm: number; yMm: number } | null => {
    const canvas = canvasRef.current;
    const viewer = viewerRef.current;
    const kc = kcModuleRef.current;
    if (!canvas || !viewer?.viewport?.camera || !kc) return null;
    const rect = canvas.getBoundingClientRect();
    const w = viewer.viewport.camera.screen_to_world(new kc.Vec2(clientX - rect.left, clientY - rect.top));
    return { xMm: w.x, yMm: w.y };
  };

  const commitMove = async (refdes: string, xMm: number, yMm: number, rotDeg = 0) => {
    const xNm = Math.round(xMm * MM_TO_NM);
    const yNm = Math.round(yMm * MM_TO_NM);
    const rotMdeg = Math.round(rotDeg * 1000);
    setStatusNote(`Moved ${refdes} -> (${xNm} nm, ${yNm} nm)`);
    await globalKiCadSyncStore.dispatchOps(
      `Move ${refdes} in Pcb2DPanel`,
      [{ op: 'MOVE_COMPONENT', component_id: refdes, x_nm: xNm, y_nm: yNm, rot_mdeg: rotMdeg }],
      'human',
      refdes
    );
  };

  const handleToggleLock = async (targetRef: string) => {
    const item = fpItems.find((f: any) => f.refdes === targetRef);
    const nextLocked = item ? !item.locked : true;
    await globalKiCadSyncStore.dispatchOps(
      `${nextLocked ? 'Lock' : 'Unlock'} ${targetRef}`,
      [{ op: 'SET_LOCK', entity_id: targetRef, locked: nextLocked, reason: nextLocked ? 'human-panel-lock' : null }],
      'human',
      targetRef,
      'edit.lock_toggle'
    );
  };

  return { toWorldMm, commitMove, handleToggleLock };
}
