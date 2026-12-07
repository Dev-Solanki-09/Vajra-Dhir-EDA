import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { globalKiCadSyncStore, useKiCadSync } from '../kicadSyncClient';
import { globalStepWorkerClient } from '../workers/stepClient';
import { globalPiHeatmapStore, lookupPiSampleAtWorldMm, samplePiColormapRgb, usePiHeatmap } from '../piHeatmapStore';
import { globalMcadThermalStore, useMcadThermal } from '../mcadThermalStore';
import { useDesignStore } from '../store/useDesignStore';
import { useSettingsStore } from '../store/useSettingsStore';
import {
  acquireProjectWebGLRenderer,
  releaseCanvasReference,
  scheduleOnDemandRender,
} from '../engines/threeRendererPool';

import { MM_TO_NM, aabbOverlap2D, disposeObjectTree, type Board3DMeshPayload, type Component3DMeta, type Tool3DMode } from './viewport3d/viewport3dTypes';
import { useViewport3DMeshes } from './viewport3d/useViewport3DMeshes';
import { Viewport3DHud } from './viewport3d/Viewport3DHud';
export type { Component3DMeta, Board3DMeshPayload };
export const Viewport3DPanel: React.FC = () => {
  const sync = useKiCadSync();
  const probe = useSyncExternalStore(
    globalCrossProbeBus.subscribeSnapshot,
    globalCrossProbeBus.getSnapshot
  );

  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const sceneRef = useRef<THREE.Scene | null>(null);
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null);
  const perspCamRef = useRef<THREE.PerspectiveCamera | null>(null);
  const orthoCamRef = useRef<THREE.OrthographicCamera | null>(null);
  const activeCamRef = useRef<THREE.PerspectiveCamera | THREE.OrthographicCamera | null>(null);
  const orbitRef = useRef<OrbitControls | null>(null);
  const transformRef = useRef<TransformControls | null>(null);
  const boardRootRef = useRef<THREE.Group | null>(null);
  const fr4MeshRef = useRef<THREE.Mesh | null>(null);
  const copperGroupRef = useRef<THREE.Group | null>(null);
  const viaGroupRef = useRef<THREE.Group | null>(null);
  const partsGroupRef = useRef<THREE.Group | null>(null);
  const markersGroupRef = useRef<THREE.Group | null>(null);
  const ghostGroupRef = useRef<THREE.Group | null>(null);
  const enclosureGroupRef = useRef<THREE.Group | null>(null);
  const thermalGroupRef = useRef<THREE.Group | null>(null);
  const compAnchorsRef = useRef<Map<string, THREE.Group>>(new Map());
  const compMetaMapRef = useRef<Map<string, Component3DMeta>>(new Map());
  const camInitializedRef = useRef(false);

  const [meshPayload, setMeshPayload] = useState<Board3DMeshPayload | null>(null);
  const [toolMode, setToolMode] = useState<Tool3DMode>('select');
  const [cameraMode, setCameraMode] = useState<'persp' | 'ortho'>('persp');
  const [xray, setXray] = useState(false);
  const [showFr4, setShowFr4] = useState(true);
  const [showCopper, setShowCopper] = useState(true);
  const [showParts, setShowParts] = useState(true);
  const [actorKind, setActorKind] = useState<'human' | 'agent'>('human');
  const [stepDecodedCount, setStepDecodedCount] = useState(0);
  const [stepExportStatus, setStepExportStatus] = useState('OCCT Worker Ready');
  const [statusNote, setStatusNote] = useState('Blender Orbit · MMB/LMB · G Move · R Rotate · F Flip · L Lock');
  const [aiGhost, setAiGhost] = useState<{ refdes: string; xMm: number; yMm: number } | null>(null);
  const piHeatmap = usePiHeatmap();
  const mcad = useMcadThermal();
  const entitiesByRefdes = useDesignStore((s) => s.entitiesByRefdes);
  const transientPreviews = useDesignStore((s) => s.transientPreviews);
  const solderMaskColor = useSettingsStore((s) => s.projectSettings.solderMaskColor);
  const entityCount = Object.keys(entitiesByRefdes).length;

  const selectedRefdes = probe.selection.entityIds[0] ?? 'J1';
  const actorKindRef = useRef(actorKind);
  actorKindRef.current = actorKind;

  const toolModeRef = useRef(toolMode);
  toolModeRef.current = toolMode;

  const clashRefs = useMemo(() => {
    const out = new Set<string>();
    const comps = meshPayload?.components ?? [];
    for (let i = 0; i < comps.length; i++) {
      for (let j = i + 1; j < comps.length; j++) {
        if (comps[i].side === comps[j].side && aabbOverlap2D(comps[i].bbox_mm, comps[j].bbox_mm)) {
          out.add(comps[i].refdes);
          out.add(comps[j].refdes);
        }
      }
    }
    const mcadSet = new Set(mcad.showEnclosure ? (mcad.clash?.clashing_refdes ?? []) : []);
    for (const r of mcadSet) out.add(r);
    return out;
  }, [meshPayload, mcad.showEnclosure, mcad.clash]);

  // Fetch /api/v1/3d/board-mesh whenever P1 revision changes
  const fetchBoardMesh = useCallback(async () => {
    try {
      const qs = sync.pcbPath ? `?pcb_path=${encodeURIComponent(sync.pcbPath)}` : '';
      const res = await fetch(`/api/v1/3d/board-mesh${qs}`);
      if (!res.ok) return;
      const data = (await res.json()) as Board3DMeshPayload;
      setMeshPayload(data);
    } catch {
      /* daemon offline */
    }
  }, [sync.pcbPath]);

  useEffect(() => {
    void fetchBoardMesh();
  }, [fetchBoardMesh, sync.pcbPath, entityCount]);

  useEffect(() => {
    if (sync.lastEventType === 'mcad:updated') {
      void globalMcadThermalStore.syncFromStatus();
    }
  }, [sync.lastEventType, sync.wsEventSeq]);

  // Snap camera helper (keeps +X right, +Y up, +Z down identically aligned with KiCanvas 2D)
  const snapCamera = useCallback((view: 'iso' | 'top' | 'bottom') => {
    const orbit = orbitRef.current;
    const persp = perspCamRef.current;
    const ortho = orthoCamRef.current;
    const active = activeCamRef.current;
    const b = meshPayload?.board ?? { origin_x_mm: 0, origin_y_mm: 0, width_mm: 60, height_mm: 40, thickness_mm: 1.6 };
    const cx = b.origin_x_mm + b.width_mm / 2;
    const cz = b.origin_y_mm + b.height_mm / 2;
    if (!orbit || !persp || !ortho || !active) return;

    orbit.target.set(cx, 0, cz);
    const dist = Math.max(b.width_mm, b.height_mm) * 1.15;
    if (view === 'iso') {
      persp.position.set(cx + dist * 0.45, dist * 0.65, cz + dist * 0.65);
      ortho.position.copy(persp.position);
    } else if (view === 'top') {
      persp.position.set(cx, dist, cz + 0.01);
      ortho.position.copy(persp.position);
    } else {
      persp.position.set(cx, -dist, cz + 0.01);
      ortho.position.copy(persp.position);
    }
    persp.lookAt(orbit.target);
    ortho.lookAt(orbit.target);
    orbit.update();
  }, [meshPayload?.board]);

  // Initialize Three.js WebGLRenderer, Lights, OrbitControls, and TransformControls
  useEffect(() => {
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = acquireProjectWebGLRenderer(canvas);
    } catch (err) {
      setStatusNote(err instanceof Error ? `WebGL unavailable: ${err.message}` : 'WebGL unavailable');
      return;
    }

    const onContextLost = (ev: Event) => {
      ev.preventDefault();
      setStatusNote('WebGL context paused cleanly (waiting for GPU restore)');
    };
    const onContextRestored = () => {
      if (activeCamRef.current) renderer.render(scene, activeCamRef.current);
      setStatusNote('WebGL context restored');
    };
    canvas.addEventListener('webglcontextlost', onContextLost);
    canvas.addEventListener('webglcontextrestored', onContextRestored);
    const width = Math.max(container.clientWidth, 320);
    const height = Math.max(container.clientHeight, 260);
    renderer.setSize(width, height, false);
    rendererRef.current = renderer;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#0B0E14');
    sceneRef.current = scene;

    const persp = new THREE.PerspectiveCamera(42, width / height, 0.1, 1000);
    persp.position.set(30, 48, 65);
    perspCamRef.current = persp;

    const aspect = width / height;
    const frustum = 45;
    const ortho = new THREE.OrthographicCamera(
      (-frustum * aspect) / 2,
      (frustum * aspect) / 2,
      frustum / 2,
      -frustum / 2,
      -500,
      500
    );
    ortho.position.copy(persp.position);
    orthoCamRef.current = ortho;
    activeCamRef.current = persp;

    const ambient = new THREE.AmbientLight(0xdbeafe, 0.85);
    const keyLight = new THREE.DirectionalLight(0xffffff, 1.35);
    keyLight.position.set(60, 90, 50);
    const fillLight = new THREE.DirectionalLight(0x93c5fd, 0.55);
    fillLight.position.set(-40, -50, -30);
    scene.add(ambient, keyLight, fillLight);

    const grid = new THREE.GridHelper(160, 32, 0x1e293b, 0x151a24);
    grid.position.set(30, -1.2, 20);
    scene.add(grid);

    const boardRoot = new THREE.Group();
    const copperGroup = new THREE.Group();
    const viaGroup = new THREE.Group();
    const partsGroup = new THREE.Group();
    const markersGroup = new THREE.Group();
    const ghostGroup = new THREE.Group();
    const enclosureGroup = new THREE.Group();
    const thermalGroup = new THREE.Group();
    boardRoot.add(copperGroup, viaGroup, partsGroup, markersGroup, ghostGroup, enclosureGroup, thermalGroup);
    scene.add(boardRoot);

    boardRootRef.current = boardRoot;
    copperGroupRef.current = copperGroup;
    viaGroupRef.current = viaGroup;
    partsGroupRef.current = partsGroup;
    markersGroupRef.current = markersGroup;
    ghostGroupRef.current = ghostGroup;
    enclosureGroupRef.current = enclosureGroup;
    thermalGroupRef.current = thermalGroup;

    const orbit = new OrbitControls(persp, canvas);
    orbit.enableDamping = true;
    orbit.dampingFactor = 0.08;
    orbit.target.set(30, 0, 20);
    orbit.update();
    orbitRef.current = orbit;

    const tc = new TransformControls(persp, canvas);
    tc.addEventListener('objectChange', () => {
      if (!tc.object || !tc.dragging) return;
      const ref = tc.object.userData?.refdes as string | undefined;
      const meta = ref ? compMetaMapRef.current.get(ref) : undefined;
      if (!ref || !meta) return;
      useDesignStore.getState().setTransientPreview({
        refdes: ref,
        x_nm: Math.round(tc.object.position.x * MM_TO_NM),
        y_nm: Math.round(tc.object.position.z * MM_TO_NM),
        rot_mdeg: Math.round(((tc.object.rotation.y * 180) / Math.PI) * 1000),
        side: meta.side,
        sourcePaneId: 'viewport3d',
        timestamp: performance.now(),
      });
    });
    tc.addEventListener('dragging-changed', (event) => {
      orbit.enabled = !event.value;
      if (!event.value && tc.object) {
        const ref = tc.object.userData?.refdes as string | undefined;
        const meta = ref ? compMetaMapRef.current.get(ref) : undefined;
        if (!ref || !meta) return;

        const nextXNm = Math.round(tc.object.position.x * MM_TO_NM);
        const nextYNm = Math.round(tc.object.position.z * MM_TO_NM);
        const nextRotMdeg = Math.round(((tc.object.rotation.y * 180) / Math.PI) * 1000);
        const effActor = meta.locked ? 'agent' : actorKindRef.current;

        void useDesignStore
          .getState()
          .commitTx(
            'viewport3d',
            [
              {
                op: 'MOVE_COMPONENT',
                component_id: ref,
                refdes: ref,
                x_nm: nextXNm,
                y_nm: nextYNm,
                rot_mdeg: nextRotMdeg,
                side: meta.side,
              },
            ],
            `3D transform ${ref}`,
            effActor
          )
          .then((res) => {
            useDesignStore.getState().clearTransientPreview(ref);
            if (!res.applied) {
              // Restore exact locked coordinates on KERNEL_LOCK_VIOLATION
              tc.object?.position.set(meta.x_mm, tc.object.position.y, meta.y_mm);
              tc.object?.rotation.set(0, (meta.rot_deg * Math.PI) / 180, 0);
              setStatusNote(`${res.error_code ?? 'LOCKED'}: ${ref} restored`);
            } else {
              setStatusNote(`Synced rev ${res.rev_id ?? '?'}: 3D ${ref} -> (${nextXNm} nm, ${nextYNm} nm)`);
            }
          });
      }
    });
    scene.add(tc.getHelper());
    transformRef.current = tc;

    const renderNow = () => {
      if (activeCamRef.current && rendererRef.current && sceneRef.current) {
        rendererRef.current.render(sceneRef.current, activeCamRef.current);
      }
    };
    const requestRender = () => scheduleOnDemandRender(renderNow);

    const resizeObserver = new ResizeObserver(() => {
      const w = Math.max(container.clientWidth, 240);
      const h = Math.max(container.clientHeight, 200);
      renderer.setSize(w, h, false);
      persp.aspect = w / h;
      persp.updateProjectionMatrix();
      const asp = w / h;
      ortho.left = (-frustum * asp) / 2;
      ortho.right = (frustum * asp) / 2;
      ortho.updateProjectionMatrix();
      requestRender();
    });
    resizeObserver.observe(container);

    const onOrbitChange = () => requestRender();
    orbit.addEventListener('change', onOrbitChange);
    const onTcChange = () => requestRender();
    tc.addEventListener('change', onTcChange);
    requestRender();

    return () => {
      orbit.removeEventListener('change', onOrbitChange);
      tc.removeEventListener('change', onTcChange);
      canvas.removeEventListener('webglcontextlost', onContextLost);
      canvas.removeEventListener('webglcontextrestored', onContextRestored);
      resizeObserver.disconnect();
      tc.detach();
      tc.dispose();
      orbit.dispose();
      disposeObjectTree(boardRoot);
      releaseCanvasReference(canvas);
      rendererRef.current = null;
    };
  }, []);

  // Switch between Perspective and Orthographic camera cleanly
  useEffect(() => {
    const orbit = orbitRef.current;
    const tc = transformRef.current;
    const persp = perspCamRef.current;
    const ortho = orthoCamRef.current;
    if (!orbit || !tc || !persp || !ortho) return;

    const nextCam = cameraMode === 'ortho' ? ortho : persp;
    const prevCam = activeCamRef.current;
    if (prevCam && prevCam !== nextCam) {
      nextCam.position.copy(prevCam.position);
      nextCam.lookAt(orbit.target);
    }
    activeCamRef.current = nextCam;
    orbit.object = nextCam;
    tc.camera = nextCam;
    orbit.update();
  }, [cameraMode]);

  useViewport3DMeshes({
    meshPayload, boardRootRef, fr4MeshRef, copperGroupRef, viaGroupRef, partsGroupRef,
    markersGroupRef, ghostGroupRef, enclosureGroupRef, thermalGroupRef, compAnchorsRef,
    compMetaMapRef, camInitializedRef, perspCamRef, orthoCamRef, orbitRef, xray,
    setStepDecodedCount, sync, probe, transientPreviews, mcad, transformRef, toolMode, selectedRefdes, aiGhost, setStepExportStatus, rendererRef, sceneRef, activeCamRef, showFr4, showCopper, showParts, clashRefs, snapCamera, piHeatmap, entitiesByRefdes, solderMaskColor,
  });
  useEffect(() => {
    return globalCrossProbeBus.onSelection((ev) => {
      if (ev.source === '3d' || !ev.entityIds.length) return;
      const target = compAnchorsRef.current.get(ev.entityIds[0]);
      const orbit = orbitRef.current;
      if (target && orbit) {
        orbit.target.set(target.position.x, target.position.y, target.position.z);
        orbit.update();
      }
    });
  }, []);

  const handleCanvasPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!piHeatmap.enabled || !piHeatmap.result) return;
    const canvas = canvasRef.current;
    const activeCam = activeCamRef.current;
    const copperGroup = copperGroupRef.current;
    if (!canvas || !activeCam || !copperGroup) return;
    const rect = canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, activeCam);
    const hits = raycaster.intersectObjects(copperGroup.children, true);
    if (hits.length > 0) {
      const pt = hits[0].point;
      globalPiHeatmapStore.setHoverSample(lookupPiSampleAtWorldMm(piHeatmap.result, pt.x, pt.z));
    }
  };

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    const partsGroup = partsGroupRef.current;
    const activeCam = activeCamRef.current;
    if (!canvas || !partsGroup || !activeCam) return;

    const rect = canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, activeCam);
    const hits = raycaster.intersectObjects(partsGroup.children, true);
    if (hits.length > 0) {
      const hit = hits[0];
      let refdes: string | undefined = hit.object.userData?.refdes;
      if (!refdes && hit.instanceId !== undefined && Array.isArray(hit.object.userData?.instancedRefs)) {
        refdes = hit.object.userData.instancedRefs[hit.instanceId];
      }
      if (!refdes && hit.object.parent?.userData?.refdes) {
        refdes = hit.object.parent.userData.refdes;
      }
      if (refdes) {
        globalCrossProbeBus.select([refdes], '3d');
        setStatusNote(`3D selected ${refdes} (CrossProbe synced <16 ms)`);
      }
    }
  };

  const handleRotate90 = async () => {
    const meta = compMetaMapRef.current.get(selectedRefdes);
    if (!meta) return;
    const effActor = meta.locked ? 'agent' : actorKind;
    const nextRotMdeg = ((meta.rot_mdeg ?? 0) + 90_000) % 360_000;
    await globalKiCadSyncStore.dispatchOps(
      `3D Rotate ${selectedRefdes} +90 deg`,
      [{ op: 'ROTATE_COMPONENT', component_id: selectedRefdes, rot_mdeg: nextRotMdeg }],
      effActor,
      selectedRefdes
    );
  };

  const handleFlipSide = async () => {
    const meta = compMetaMapRef.current.get(selectedRefdes);
    if (!meta) return;
    const effActor = meta.locked ? 'agent' : actorKind;
    const nextSide = meta.side === 'top' ? 'bottom' : 'top';
    await globalKiCadSyncStore.dispatchOps(
      `3D Flip ${selectedRefdes} -> ${nextSide}`,
      [{ op: 'MOVE_COMPONENT', component_id: selectedRefdes, x_nm: meta.x_nm, y_nm: meta.y_nm, rot_mdeg: meta.rot_mdeg, side: nextSide }],
      effActor,
      selectedRefdes
    );
  };

  const handleToggleLock = async () => {
    const meta = compMetaMapRef.current.get(selectedRefdes);
    const nextLocked = meta ? !meta.locked : true;
    await globalKiCadSyncStore.dispatchOps(
      `3D Lock ${selectedRefdes}=${nextLocked}`,
      [{ op: 'SET_LOCK', entity_id: selectedRefdes, locked: nextLocked, reason: nextLocked ? '3d-human-lock' : null }],
      'human',
      selectedRefdes
    );
  };

  const handleExportStep = async () => {
    try {
      const res = await fetch('/api/v1/kicad/export/step', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(sync.pcbPath ? { pcb_path: sync.pcbPath, subst_models: true } : { subst_models: true }),
      });
      const data = await res.json();
      if (res.ok && data.cas_artifact) {
        setStepExportStatus(`STEP CAS: ${String(data.cas_artifact.sha256).slice(0, 12)}`);
      }
    } catch {
      setStepExportStatus('STEP export offline');
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const k = e.key.toLowerCase();
    if (k === 'g') {
      e.preventDefault();
      setToolMode((m) => (m === 'translate' ? 'select' : 'translate'));
    } else if (k === 'r') {
      e.preventDefault();
      void handleRotate90();
    } else if (k === 'f') {
      e.preventDefault();
      void handleFlipSide();
    } else if (k === 'l') {
      e.preventDefault();
      void handleToggleLock();
    }
  };

  return (
    <Viewport3DHud ctx={{
      containerRef, meshPayload, stepDecodedCount, handleKeyDown, toolMode, setToolMode,
      cameraMode, setCameraMode, xray, setXray, showFr4, setShowFr4, showCopper, setShowCopper,
      showParts, setShowParts, mcad, piHeatmap, fetchBoardMesh, handleExportStep, stepExportStatus, actorKind, setActorKind,
      sync, probe, handleRotate90, handleFlipSide, handleToggleLock, aiGhost, setAiGhost,
      canvasRef, selectedRefdes, clashRefs, statusNote, entityCount, snapCamera, compMetaMapRef, handleCanvasPointerMove, handleCanvasClick, compAnchorsRef, orbitRef,
    }} />
  );
};
