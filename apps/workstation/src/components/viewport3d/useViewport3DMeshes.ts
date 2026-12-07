import { useEffect } from 'react';
import * as THREE from 'three';
import { scheduleOnDemandRender } from '../../engines/threeRendererPool';
import { globalStepWorkerClient } from '../../workers/stepClient';
import { lookupPiSampleAtWorldMm, samplePiColormapRgb } from '../../piHeatmapStore';
import { MM_TO_NM, aabbOverlap2D, disposeObjectTree, type Board3DMeshPayload, type Component3DMeta } from './viewport3dTypes';

export function useViewport3DMeshes(ctx: Record<string, any>) {
  const {
    meshPayload, boardRootRef, fr4MeshRef, copperGroupRef, viaGroupRef, partsGroupRef,
    markersGroupRef, ghostGroupRef, enclosureGroupRef, thermalGroupRef, compAnchorsRef,
    compMetaMapRef, camInitializedRef, perspCamRef, orthoCamRef, orbitRef, xray,
    setStepDecodedCount, sync, probe, transientPreviews, mcad, transformRef, toolMode, selectedRefdes, aiGhost, setStepExportStatus, rendererRef, sceneRef, activeCamRef, showFr4, showCopper, showParts, clashRefs, snapCamera, piHeatmap, entitiesByRefdes, solderMaskColor,
  } = ctx;
  // Build / rebuild 3D Board Substrate, Copper, Vias, STEP Instances & DRC Markers from payload
  useEffect(() => {
    const copperGroup = copperGroupRef.current;
    const viaGroup = viaGroupRef.current;
    const partsGroup = partsGroupRef.current;
    const boardRoot = boardRootRef.current;
    if (!meshPayload || !boardRoot || !copperGroup || !viaGroup || !partsGroup) return;

    let cancelled = false;
    const th = meshPayload.board.thickness_mm || 1.6;
    const bw = meshPayload.board.width_mm || 60;
    const bh = meshPayload.board.height_mm || 40;
    const ox = meshPayload.board.origin_x_mm || 0;
    const oy = meshPayload.board.origin_y_mm || 0;

    if (!camInitializedRef.current) {
      camInitializedRef.current = true;
      snapCamera('iso');
    }

    // Clear previous board geometry cleanly
    if (fr4MeshRef.current) {
      boardRoot.remove(fr4MeshRef.current);
      disposeObjectTree(fr4MeshRef.current);
      fr4MeshRef.current = null;
    }
    disposeObjectTree(copperGroup);
    copperGroup.clear();
    disposeObjectTree(viaGroup);
    viaGroup.clear();
    disposeObjectTree(partsGroup);
    partsGroup.clear();
    compAnchorsRef.current.clear();
    compMetaMapRef.current.clear();
    transformRef.current?.detach();

    // 1. FR4 Board Substrate
    const maskHexMap: Record<string, string> = {
      Green: '#103B2E',
      'Matte Black': '#1B1C20',
      Blue: '#133463',
      Red: '#6B171D',
      White: '#C8CCD4',
    };
    const fr4Geo = new THREE.BoxGeometry(bw, th, bh);
    const fr4Mat = new THREE.MeshStandardMaterial({
      color: maskHexMap[solderMaskColor] || '#103B2E',
      roughness: 0.72,
      metalness: 0.08,
      transparent: xray,
      opacity: xray ? 0.32 : 1.0,
      depthWrite: !xray,
    });
    const fr4Mesh = new THREE.Mesh(fr4Geo, fr4Mat);
    fr4Mesh.position.set(ox + bw / 2, 0, oy + bh / 2);
    fr4Mesh.visible = showFr4;
    boardRoot.add(fr4Mesh);
    fr4MeshRef.current = fr4Mesh;

    // 2. Copper Traces & Pads (with optional P13 2.5D FEM Viridis/Inferno Heatmap vertex coloring)
    copperGroup.visible = showCopper;
    const fCuMat = new THREE.MeshStandardMaterial({ color: '#E05D44', metalness: 0.75, roughness: 0.35 });
    const bCuMat = new THREE.MeshStandardMaterial({ color: '#3B82F6', metalness: 0.75, roughness: 0.35 });
    const padMat = new THREE.MeshStandardMaterial({ color: '#D0A020', metalness: 0.85, roughness: 0.25 });
    const piActive = Boolean(piHeatmap.enabled && piHeatmap.result?.heatmap);
    const piHm = piActive ? piHeatmap.result!.heatmap : null;
    const useJ = piHeatmap.metric === 'current_density_a_mm2';
    const piDenom = piHm ? Math.max(1e-3, useJ ? piHm.max_current_density_a_mm2 : piHm.max_ir_drop_mv) : 1;

    for (const seg of meshPayload.copper_segments) {
      const dx = seg.x2_mm - seg.x1_mm;
      const dz = seg.y2_mm - seg.y1_mm;
      const len = Math.hypot(dx, dz);
      if (len < 0.001) continue;
      const geo = new THREE.BoxGeometry(len + seg.width_mm * 0.4, 0.04, Math.max(seg.width_mm, 0.12));
      let mat: THREE.MeshStandardMaterial;
      const matchedPi = piHm?.segments.find(
        (ps: any) =>
          ps.layer === seg.layer &&
          ((Math.hypot(ps.x1_mm - seg.x1_mm, ps.y1_mm - seg.y1_mm) < 0.05 &&
            Math.hypot(ps.x2_mm - seg.x2_mm, ps.y2_mm - seg.y2_mm) < 0.05) ||
            (Math.hypot(ps.x1_mm - seg.x2_mm, ps.y1_mm - seg.y2_mm) < 0.05 &&
              Math.hypot(ps.x2_mm - seg.x1_mm, ps.y2_mm - seg.y1_mm) < 0.05))
      );
      if (piActive && matchedPi) {
        const nomV = piHeatmap.result?.worst_case?.nominal_v || 3.3;
        const tStart = useJ
          ? Math.min(1, matchedPi.current_density_a_mm2 / piDenom)
          : Math.min(1, Math.max(0, (nomV - matchedPi.v_start) * 1000) / piDenom);
        const tEnd = useJ
          ? Math.min(1, matchedPi.current_density_a_mm2 / piDenom)
          : Math.min(1, Math.max(0, (nomV - matchedPi.v_end) * 1000) / piDenom);
        const rgb0 = samplePiColormapRgb(piHeatmap.colormap, tStart);
        const rgb1 = samplePiColormapRgb(piHeatmap.colormap, tEnd);
        const posAttr = geo.attributes.position;
        const colors = new Float32Array(posAttr.count * 3);
        for (let vi = 0; vi < posAttr.count; vi++) {
          const c = posAttr.getX(vi) >= 0 ? rgb1 : rgb0;
          colors[vi * 3] = c[0];
          colors[vi * 3 + 1] = c[1];
          colors[vi * 3 + 2] = c[2];
        }
        geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
        mat = new THREE.MeshStandardMaterial({ vertexColors: true, metalness: 0.3, roughness: 0.35 });
      } else {
        mat = seg.layer === 'B.Cu' ? bCuMat.clone() : fCuMat.clone();
      }
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(
        (seg.x1_mm + seg.x2_mm) / 2,
        seg.layer === 'B.Cu' ? -th / 2 - 0.025 : th / 2 + 0.025,
        (seg.y1_mm + seg.y2_mm) / 2
      );
      mesh.rotation.y = -Math.atan2(dz, dx);
      mesh.userData = { net: seg.net, isPiHeatmapColored: Boolean(piActive && matchedPi) };
      copperGroup.add(mesh);
    }

    for (const pad of meshPayload.pads) {
      const pGeo =
        pad.shape === 'circle'
          ? new THREE.CylinderGeometry(pad.sx_mm / 2, pad.sx_mm / 2, 0.05, 16)
          : new THREE.BoxGeometry(pad.sx_mm, 0.05, pad.sy_mm);
      const matchedPad = piHm?.pads.find((pp: any) => pp.refdes === pad.refdes && pp.pad === pad.number);
      const pMat = matchedPad
        ? new THREE.MeshStandardMaterial({
            color: new THREE.Color(...samplePiColormapRgb(piHeatmap.colormap, matchedPad.norm_ir_drop)),
            metalness: 0.4,
            roughness: 0.3,
          })
        : padMat.clone();
      const pMesh = new THREE.Mesh(pGeo, pMat);
      const ySurf = pad.type === 'thru_hole' ? 0 : pad.layer === 'B.Cu' ? -th / 2 - 0.03 : th / 2 + 0.03;
      if (pad.type === 'thru_hole') {
        pMesh.scale.y = (th + 0.12) / 0.05;
      }
      pMesh.position.set(pad.x_mm, ySurf, pad.y_mm);
      if (pad.shape !== 'circle') {
        pMesh.rotation.y = (pad.rot_deg * Math.PI) / 180;
      }
      pMesh.userData = { refdes: pad.refdes, padNumber: pad.number };
      copperGroup.add(pMesh);
    }

    // 3. Plated Vias
    const viaMat = new THREE.MeshStandardMaterial({ color: '#FBBF24', metalness: 0.88, roughness: 0.22 });
    for (const v of meshPayload.vias) {
      const vGeo = new THREE.CylinderGeometry(v.size_mm / 2, v.size_mm / 2, th + 0.12, 16);
      const matchedVia = piHm?.vias.find((pv: any) => Math.hypot(pv.x_mm - v.x_mm, pv.y_mm - v.y_mm) < 0.05);
      const vMesh = new THREE.Mesh(
        vGeo,
        matchedVia
          ? new THREE.MeshStandardMaterial({
              color: new THREE.Color(...samplePiColormapRgb(piHeatmap.colormap, matchedVia.norm_current_density)),
              metalness: 0.5,
              roughness: 0.25,
            })
          : viaMat.clone()
      );
      vMesh.position.set(v.x_mm, 0, v.y_mm);
      viaGroup.add(vMesh);
    }

    // 3b. P13 PI Bottleneck 3D Beacon Ring when bottleneck exists
    const bn = piActive ? piHeatmap.result?.worst_case?.bottleneck : null;
    if (bn && !piHeatmap.result?.passed) {
      const bnRingGeo = new THREE.RingGeometry(0.9, 1.4, 24);
      bnRingGeo.rotateX(-Math.PI / 2);
      const bnRingMat = new THREE.MeshBasicMaterial({ color: '#EF4444', side: THREE.DoubleSide });
      const bnRing = new THREE.Mesh(bnRingGeo, bnRingMat);
      bnRing.position.set(bn.x_mm, bn.layer === 'B.Cu' ? -th / 2 - 0.09 : th / 2 + 0.09, bn.y_mm);
      bnRing.userData = { isPiBottleneck: true };
      copperGroup.add(bnRing);
    }

    // 4. Component Anchors + STEP Asset Grouping for InstancedMesh Optimization
    partsGroup.visible = showParts;
    const stepGroups = new Map<string, { url: string; comps: Component3DMeta[] }>();

    for (const comp of meshPayload.components) {
      compMetaMapRef.current.set(comp.refdes, comp);

      const anchor = new THREE.Group();
      anchor.position.set(comp.x_mm, comp.side === 'bottom' ? -th / 2 : th / 2, comp.y_mm);
      anchor.rotation.y = (comp.rot_deg * Math.PI) / 180;
      if (comp.side === 'bottom') {
        anchor.rotation.z = Math.PI;
      }
      anchor.userData = { refdes: comp.refdes, hwirUuid: comp.hwir_uuid };

      // Bounding-box / Lock Halo Ring in 3D space
      const [bwC, bhC, bThick] = comp.body_size_mm;
      const isSelected = comp.refdes === selectedRefdes;
      const isClash = clashRefs.has(comp.refdes);
      if (comp.locked || isSelected || isClash) {
        const ringGeo = new THREE.RingGeometry(
          Math.max(bwC, bhC) * 0.55,
          Math.max(bwC, bhC) * 0.65,
          24
        );
        ringGeo.rotateX(-Math.PI / 2);
        const ringColor = isClash ? '#EF4444' : isSelected ? '#38BDF8' : '#FBBF24';
        const ringMat = new THREE.MeshBasicMaterial({ color: ringColor, side: THREE.DoubleSide });
        const ring = new THREE.Mesh(ringGeo, ringMat);
        ring.position.y = 0.04;
        ring.userData = { refdes: comp.refdes, isHalo: true };
        anchor.add(ring);
      }

      // Placeholder prism (replaced automatically once occt-import-js Worker returns STEP triangles)
      const bodyGeo = new THREE.BoxGeometry(Math.max(bwC * 0.72, 1.0), bThick, Math.max(bhC * 0.72, 0.8));
      const thermalComp = mcad.showThermal
        ? mcad.thermal?.components.find((tc: any) => tc.refdes === comp.refdes)
        : undefined;
      const bodyMat = new THREE.MeshStandardMaterial({
        color: isClash
          ? '#EF4444'
          : thermalComp
          ? thermalComp.color
          : comp.locked
          ? '#92400E'
          : '#334155',
        emissive: isClash ? new THREE.Color('#7F1D1D') : new THREE.Color('#000000'),
        roughness: 0.45,
        metalness: 0.2,
      });
      const bodyMesh = new THREE.Mesh(bodyGeo, bodyMat);
      bodyMesh.position.y = bThick / 2;
      bodyMesh.userData = { refdes: comp.refdes, isFallbackBody: true };
      anchor.add(bodyMesh);

      partsGroup.add(anchor);
      compAnchorsRef.current.set(comp.refdes, anchor);

      if (comp.step_sha256 && comp.step_url) {
        const existing = stepGroups.get(comp.step_sha256);
        if (existing) {
          existing.comps.push(comp);
        } else {
          stepGroups.set(comp.step_sha256, { url: comp.step_url, comps: [comp] });
        }
      }
    }

    // 5. Decode unique STEP hashes in isolated OCCT Web Worker & render with THREE.InstancedMesh
    void Promise.all(
      Array.from(stepGroups.entries()).map(async ([sha, info]) => {
        try {
          const decoded = await globalStepWorkerClient.loadStepByUrl(info.url, sha);
          if (cancelled) return;

          // Attach to each component (using InstancedMesh when >= 2 repeated instances)
          for (const meshBuf of decoded.meshes) {
            const geom = new THREE.BufferGeometry();
            geom.setAttribute('position', new THREE.BufferAttribute(meshBuf.positions, 3));
            if (meshBuf.normals.length === meshBuf.positions.length) {
              geom.setAttribute('normal', new THREE.BufferAttribute(meshBuf.normals, 3));
            }
            geom.setIndex(new THREE.BufferAttribute(meshBuf.indices, 1));
            geom.computeVertexNormals();
            // KiCad .3dshapes STEP Z-up -> Three.js Y-up exact right-handed -90 deg X rotation
            geom.rotateX(-Math.PI / 2);

            const col = new THREE.Color(meshBuf.color[0], meshBuf.color[1], meshBuf.color[2]);
            const mat = new THREE.MeshStandardMaterial({
              color: col,
              metalness: 0.3,
              roughness: 0.45,
            });

            if (info.comps.length > 1) {
              const inst = new THREE.InstancedMesh(geom, mat, info.comps.length);
              const dummy = new THREE.Object3D();
              info.comps.forEach((c, idx) => {
                dummy.position.set(c.x_mm, c.side === 'bottom' ? -th / 2 : th / 2, c.y_mm);
                dummy.rotation.set(0, (c.rot_deg * Math.PI) / 180, c.side === 'bottom' ? Math.PI : 0);
                const sx = c.step_scale?.[0] ?? 1;
                const sy = c.step_scale?.[2] ?? 1;
                const sz = c.step_scale?.[1] ?? 1;
                dummy.scale.set(sx, sy, sz);
                dummy.updateMatrix();
                inst.setMatrixAt(idx, dummy.matrix);

                // Hide fallback prism once real STEP mesh is active
                const anchor = compAnchorsRef.current.get(c.refdes);
                anchor?.children.forEach((ch: any) => {
                  if (ch.userData?.isFallbackBody) ch.visible = false;
                });
              });
              inst.instanceMatrix.needsUpdate = true;
              inst.userData = { instancedRefs: info.comps.map((c) => c.refdes) };
              partsGroup.add(inst);
            } else {
              const singleComp = info.comps[0];
              const anchor = compAnchorsRef.current.get(singleComp.refdes);
              if (anchor) {
                anchor.children.forEach((ch: any) => {
                  if (ch.userData?.isFallbackBody) ch.visible = false;
                });
                const subMesh = new THREE.Mesh(geom, mat);
                subMesh.userData = { refdes: singleComp.refdes, isStepMesh: true };
                anchor.add(subMesh);
              }
            }
          }
          setStepDecodedCount(globalStepWorkerClient.getCachedCount());
          if (rendererRef.current && sceneRef.current && activeCamRef.current) {
            scheduleOnDemandRender(() => {
              if (rendererRef.current && sceneRef.current && activeCamRef.current) {
                rendererRef.current.render(sceneRef.current, activeCamRef.current);
              }
            });
          }
        } catch (err) {
          setStepExportStatus(err instanceof Error ? `STEP err: ${err.message}` : 'STEP decode error');
        }
      })
    );

    if (rendererRef.current && sceneRef.current && activeCamRef.current) {
      scheduleOnDemandRender(() => {
        if (rendererRef.current && sceneRef.current && activeCamRef.current) {
          rendererRef.current.render(sceneRef.current, activeCamRef.current);
        }
      });
    }

    return () => {
      cancelled = true;
    };
  }, [meshPayload, xray, showFr4, showCopper, showParts, clashRefs, snapCamera, piHeatmap.enabled, piHeatmap.result, piHeatmap.metric, piHeatmap.colormap, mcad.showThermal, mcad.thermal]);

  // In-place selection halo highlight (0 full-scene rebuilds on click/crossprobe)
  useEffect(() => {
    for (const [refdes, anchor] of compAnchorsRef.current.entries()) {
      anchor.children.forEach((ch: any) => {
        if (ch.userData?.isHalo && ch instanceof THREE.Mesh && ch.material instanceof THREE.MeshBasicMaterial) {
          const isSel = refdes === selectedRefdes;
          const isClash = clashRefs.has(refdes);
          const meta = compMetaMapRef.current.get(refdes);
          ch.material.color.set(isClash ? '#EF4444' : isSel ? '#38BDF8' : meta?.locked ? '#FBBF24' : '#334155');
        }
      });
    }
    if (rendererRef.current && sceneRef.current && activeCamRef.current) {
      scheduleOnDemandRender(() => {
        if (rendererRef.current && sceneRef.current && activeCamRef.current) {
          rendererRef.current.render(sceneRef.current, activeCamRef.current);
        }
      });
    }
  }, [selectedRefdes, clashRefs]);

  // In-place uuid -> mesh patching (0 full-scene rebuilds on move/rotate/flip or solder mask color change)
  useEffect(() => {
    const th = meshPayload?.board.thickness_mm ?? 1.6;
    for (const [refdes, anchor] of compAnchorsRef.current.entries()) {
      const prev = transientPreviews[refdes];
      const ent = entitiesByRefdes[refdes];
      if (!prev && !ent) continue;
      const xMm = (prev ? prev.x_nm : ent.x_nm) / MM_TO_NM;
      const yMm = (prev ? prev.y_nm : ent.y_nm) / MM_TO_NM;
      const rotDeg = ((prev ? prev.rot_mdeg : ent.rot_mdeg) || 0) / 1000;
      const side = prev ? prev.side : ent.side;
      anchor.position.set(xMm, side === 'bottom' ? -th / 2 : th / 2, yMm);
      anchor.rotation.set(0, (rotDeg * Math.PI) / 180, side === 'bottom' ? Math.PI : 0);
      anchor.userData.lastXMm = xMm;
      anchor.userData.lastYMm = yMm;
      const meta = compMetaMapRef.current.get(refdes);
      if (meta) {
        meta.x_mm = xMm;
        meta.y_mm = yMm;
        meta.rot_deg = rotDeg;
        meta.side = side === 'bottom' ? 'bottom' : 'top';
      }
    }
    const fr4 = fr4MeshRef.current;
    if (fr4 && fr4.material instanceof THREE.MeshStandardMaterial) {
      const maskHexMap: Record<string, string> = {
        Green: '#103B2E',
        'Matte Black': '#1B1C20',
        Blue: '#133463',
        Red: '#6B171D',
        White: '#C8CCD4',
      };
      fr4.material.color.set(maskHexMap[solderMaskColor] || '#103B2E');
    }
    if (rendererRef.current && sceneRef.current && activeCamRef.current) {
      scheduleOnDemandRender(() => {
        if (rendererRef.current && sceneRef.current && activeCamRef.current) {
          rendererRef.current.render(sceneRef.current, activeCamRef.current);
        }
      });
    }
  }, [entitiesByRefdes, transientPreviews, solderMaskColor, meshPayload?.board.thickness_mm]);

  // Render P14 CadQuery Parametric Enclosure, Clash Intersections, 3D Cross-Section Slicing Plane, & ElmerFEM Thermal Surface
  useEffect(() => {
    const renderer = rendererRef.current;
    const encGroup = enclosureGroupRef.current;
    const thermGroup = thermalGroupRef.current;
    if (!renderer || !encGroup || !thermGroup) return;

    renderer.clippingPlanes = mcad.sliceEnabled
      ? [new THREE.Plane(new THREE.Vector3(0, -1, 0), mcad.sliceOffsetMm)]
      : [];

    disposeObjectTree(encGroup);
    encGroup.clear();
    if (mcad.showEnclosure && mcad.enclosure) {
      for (const w of mcad.enclosure.walls) {
        const sx = Math.max(0.2, w.max_mm[0] - w.min_mm[0]);
        const sy = Math.max(0.2, w.max_mm[1] - w.min_mm[1]);
        const sz = Math.max(0.2, w.max_mm[2] - w.min_mm[2]);
        const cx = (w.min_mm[0] + w.max_mm[0]) * 0.5;
        const cy = (w.min_mm[1] + w.max_mm[1]) * 0.5;
        const cz = (w.min_mm[2] + w.max_mm[2]) * 0.5;
        // PCB (x, y, z) -> Three.js (x, z, y)
        const geo = new THREE.BoxGeometry(sx, sz, sy);
        const hasClash = Boolean(mcad.clash && !mcad.clash.passed && w.kind === 'lid');
        const mat = new THREE.MeshStandardMaterial({
          color: hasClash ? '#F87171' : w.kind === 'standoff' ? '#64748B' : '#38BDF8',
          transparent: true,
          opacity: w.kind === 'standoff' ? Math.min(0.8, mcad.enclosureOpacity + 0.25) : mcad.enclosureOpacity,
          roughness: 0.4,
          metalness: 0.15,
          depthWrite: false,
          side: THREE.DoubleSide,
        });
        const box = new THREE.Mesh(geo, mat);
        box.position.set(cx, cz, cy);
        box.userData = { enclosurePart: w.id };
        encGroup.add(box);
      }

      if (mcad.clash && !mcad.clash.passed) {
        for (const cl of mcad.clash.clashes) {
          const b = cl.overlap_box_mm;
          const sx = Math.max(0.3, b[3] - b[0]);
          const sy = Math.max(0.3, b[4] - b[1]);
          const sz = Math.max(0.3, b[5] - b[2]);
          const cGeo = new THREE.BoxGeometry(sx, sz, sy);
          const cMat = new THREE.MeshBasicMaterial({
            color: '#EF4444',
            transparent: true,
            opacity: 0.72,
          });
          const cMesh = new THREE.Mesh(cGeo, cMat);
          cMesh.position.set((b[0] + b[3]) * 0.5, (b[2] + b[5]) * 0.5, (b[1] + b[4]) * 0.5);
          cMesh.userData = { clashRef: cl.refdes };
          encGroup.add(cMesh);
        }
      }
    }

    disposeObjectTree(thermGroup);
    thermGroup.clear();
    if (mcad.showThermal && mcad.thermal && mcad.thermal.surface_grid.length > 0 && meshPayload?.board) {
      const th = meshPayload.board.thickness_mm || 1.6;
      const bw = meshPayload.board.width_mm || 60;
      const bh = meshPayload.board.height_mm || 40;
      const ox = meshPayload.board.origin_x_mm || 0;
      const oy = meshPayload.board.origin_y_mm || 0;
      const nx = mcad.thermal.grid_cols;
      const ny = mcad.thermal.grid_rows;
      const planeGeo = new THREE.PlaneGeometry(bw, bh, Math.max(1, nx - 1), Math.max(1, ny - 1));
      planeGeo.rotateX(-Math.PI / 2);
      const posAttr = planeGeo.attributes.position;
      const colors = new Float32Array(posAttr.count * 3);
      const grid = mcad.thermal.surface_grid;
      for (let iy = 0; iy < ny; iy++) {
        for (let ix = 0; ix < nx; ix++) {
          const src = grid[iy * nx + ix];
          const vIdx = iy * nx + ix;
          if (vIdx < posAttr.count && src) {
            const col = new THREE.Color(src.color);
            colors[vIdx * 3] = col.r;
            colors[vIdx * 3 + 1] = col.g;
            colors[vIdx * 3 + 2] = col.b;
          }
        }
      }
      planeGeo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
      const tMat = new THREE.MeshBasicMaterial({
        vertexColors: true,
        transparent: true,
        opacity: 0.78,
        side: THREE.DoubleSide,
      });
      const tMesh = new THREE.Mesh(planeGeo, tMat);
      tMesh.position.set(ox + bw / 2, th / 2 + 0.06, oy + bh / 2);
      thermGroup.add(tMesh);
    }
  }, [
    mcad.showEnclosure,
    mcad.enclosure,
    mcad.enclosureOpacity,
    mcad.clash,
    mcad.sliceEnabled,
    mcad.sliceOffsetMm,
    mcad.showThermal,
    mcad.thermal,
    meshPayload?.board,
  ]);

  // Attach TransformControls dynamically to currently selected anchor
  useEffect(() => {
    const tc = transformRef.current;
    if (!tc) return;
    if (toolMode === 'select') {
      tc.detach();
      return;
    }
    const targetAnchor = compAnchorsRef.current.get(selectedRefdes);
    if (!targetAnchor) {
      tc.detach();
      return;
    }
    tc.attach(targetAnchor);
    if (toolMode === 'translate') {
      tc.setMode('translate');
      tc.showX = true;
      tc.showY = false; // Constrain strictly to PCB plane!
      tc.showZ = true;
    } else {
      tc.setMode('rotate');
      tc.showX = false;
      tc.showY = true; // Rotate around board normal only!
      tc.showZ = false;
    }
  }, [toolMode, selectedRefdes, meshPayload]);

  // Render DRC Markers + Violet AI Ghost in 3D space
  useEffect(() => {
    const markersGroup = markersGroupRef.current;
    const ghostGroup = ghostGroupRef.current;
    if (!markersGroup || !ghostGroup) return;
    const th = meshPayload?.board.thickness_mm ?? 1.6;

    disposeObjectTree(markersGroup);
    markersGroup.clear();
    sync.drcFindings.forEach((f: any, idx: number) => {
      const geo = new THREE.SphereGeometry(0.65, 16, 12);
      const mat = new THREE.MeshBasicMaterial({
        color: f.severity === 'error' ? '#EF4444' : '#F59E0B',
      });
      const marker = new THREE.Mesh(geo, mat);
      marker.position.set(f.pos_nm.x_nm / MM_TO_NM, th / 2 + 1.2, f.pos_nm.y_nm / MM_TO_NM);
      marker.userData = { drcIndex: idx };
      markersGroup.add(marker);
    });

    disposeObjectTree(ghostGroup);
    ghostGroup.clear();
    if (aiGhost) {
      const gGeo = new THREE.BoxGeometry(3.2, 1.4, 2.2);
      const gMat = new THREE.MeshBasicMaterial({
        color: '#8B5CF6',
        transparent: true,
        opacity: 0.45,
        wireframe: false,
      });
      const gMesh = new THREE.Mesh(gGeo, gMat);
      gMesh.position.set(aiGhost.xMm, th / 2 + 0.7, aiGhost.yMm);
      ghostGroup.add(gMesh);
    }
  }, [sync.drcFindings, aiGhost, meshPayload?.board.thickness_mm]);

  // Cross-ProbeBus incoming selection from Schematic/PCB/Tree (<16ms focus)
}
