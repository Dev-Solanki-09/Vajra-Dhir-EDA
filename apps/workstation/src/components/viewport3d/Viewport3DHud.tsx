import React from 'react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { globalKiCadSyncStore } from '../../kicadSyncClient';
import { globalPiHeatmapStore } from '../../piHeatmapStore';
import { globalMcadThermalStore } from '../../mcadThermalStore';
import type { Tool3DMode } from './viewport3dTypes';

export const Viewport3DHud: React.FC<{ ctx: Record<string, any> }> = ({ ctx }) => {
  const {
    containerRef, meshPayload, stepDecodedCount, handleKeyDown, toolMode, setToolMode,
    cameraMode, setCameraMode, xray, setXray, showFr4, setShowFr4, showCopper, setShowCopper,
    showParts, setShowParts, mcad, piHeatmap, fetchBoardMesh, handleExportStep, stepExportStatus, actorKind, setActorKind,
    sync, probe, handleRotate90, handleFlipSide, handleToggleLock, aiGhost, setAiGhost,
    canvasRef, selectedRefdes, clashRefs, statusNote, entityCount, snapCamera, compMetaMapRef, handleCanvasPointerMove, handleCanvasClick, compAnchorsRef, orbitRef,
  } = ctx;
  return (
    <div
      ref={containerRef}
      data-testid="viewport-3d-panel"
      data-step-models-resolved={meshPayload?.step_models_resolved ?? 0}
      data-step-decoded-count={stepDecodedCount}
      tabIndex={0}
      onKeyDown={handleKeyDown}
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        minHeight: 380,
        gap: 6,
        outline: 'none',
      }}
    >
      {/* Top Blender-like 3D Toolbar */}
      <div
        className="vd-metric"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 5,
          padding: '6px 8px',
          backgroundColor: 'var(--vd-bg-panel)',
          border: '1px solid var(--vd-border-subtle)',
          borderRadius: 6,
          fontSize: 11,
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, alignItems: 'center' }}>
          {(['select', 'translate', 'rotate'] as Tool3DMode[]).map((m) => (
            <button
              key={m}
              type="button"
              className={`vd-btn ${toolMode === m ? 'vd-btn-primary' : ''}`}
              style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }}
              onClick={() => setToolMode(m)}
            >
              {m === 'select' ? 'Orbit/Select' : m === 'translate' ? 'Move (G)' : 'Rotate Gizmo'}
            </button>
          ))}
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => void handleRotate90()}>
            +90° (R)
          </button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => void handleFlipSide()}>
            Flip (F)
          </button>
          <button type="button" className="vd-btn vd-btn-lock" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => void handleToggleLock()}>
            Lock (L)
          </button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => setCameraMode((c: any) => (c === 'persp' ? 'ortho' : 'persp'))}>
            {cameraMode === 'persp' ? 'Persp' : 'Ortho'}
          </button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => snapCamera('iso')}>Iso</button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => snapCamera('top')}>Top</button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => snapCamera('bottom')}>Bottom</button>
          <button
            type="button"
            className={`vd-btn ${xray ? 'vd-btn-primary' : ''}`}
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }}
            onClick={() => setXray((x: boolean) => !x)}
          >
            X-Ray
          </button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => setShowFr4((v: boolean) => !v)}>
            FR4:{showFr4 ? 'On' : 'Off'}
          </button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => setShowCopper((v: boolean) => !v)}>
            Cu:{showCopper ? 'On' : 'Off'}
          </button>
          <button type="button" className="vd-btn" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => setShowParts((v: boolean) => !v)}>
            3D:{showParts ? 'On' : 'Off'}
          </button>
          <button
            type="button"
            className="vd-btn"
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11, borderColor: 'var(--vd-agent-pulse)' }}
            onClick={() => {
              const target = compMetaMapRef.current.get(selectedRefdes) ?? meshPayload?.components[0];
              if (target) setAiGhost({ refdes: target.refdes, xMm: target.x_mm + 2.5, yMm: target.y_mm + 1.5 });
            }}
          >
            AI 3D Ghost
          </button>
          <button
            type="button"
            data-testid="test-3d-lock-guard-btn"
            className="vd-btn"
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11, color: 'var(--vd-human-lock)' }}
            onClick={() => {
              const lockedComp = meshPayload?.components.find((c: any) => c.locked)?.refdes ?? 'J1';
              void globalKiCadSyncStore.dispatchOps(
                `3D Agent attempted mutation on locked ${lockedComp}`,
                [{ op: 'MOVE_COMPONENT', component_id: lockedComp, x_nm: 12_000_000, y_nm: 18_000_000 }],
                'agent',
                lockedComp
              );
            }}
          >
            Test 3D Lock Guard
          </button>
          <button type="button" className="vd-btn vd-btn-primary" style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }} onClick={() => void handleExportStep()}>
            Export STEP
          </button>
          <button
            type="button"
            data-testid="v3d-pi-heatmap-toggle"
            className={`vd-btn ${piHeatmap.enabled ? 'vd-btn-primary' : ''}`}
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }}
            disabled={piHeatmap.loading}
            onClick={() => void globalPiHeatmapStore.toggle(sync.pcbPath)}
          >
            {piHeatmap.loading ? 'Solving PI...' : piHeatmap.enabled ? 'PI Heatmap: On' : 'PI Heatmap'}
          </button>
          <button
            type="button"
            data-testid="v3d-enclosure-btn"
            className={`vd-btn ${mcad.showEnclosure ? 'vd-btn-primary' : ''}`}
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }}
            disabled={mcad.loadingEnclosure}
            onClick={() => {
              if (mcad.showEnclosure) {
                globalMcadThermalStore.toggleEnclosureOff();
              } else {
                void globalMcadThermalStore.generateEnclosure({ pcbPath: sync.pcbPath });
              }
            }}
          >
            {mcad.loadingEnclosure ? 'CadQuery...' : mcad.showEnclosure ? 'Enclosure: On' : 'Enclosure (CadQuery)'}
          </button>
          {mcad.showEnclosure && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 10 }}>
              Alpha
              <input
                data-testid="v3d-enclosure-opacity"
                type="range"
                min={0.1}
                max={0.9}
                step={0.05}
                value={mcad.enclosureOpacity}
                onChange={(e) => globalMcadThermalStore.setEnclosureOpacity(Number(e.target.value))}
                style={{ width: 52 }}
              />
            </label>
          )}
          <button
            type="button"
            data-testid="v3d-slice-toggle"
            className={`vd-btn ${mcad.sliceEnabled ? 'vd-btn-primary' : ''}`}
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }}
            onClick={() => globalMcadThermalStore.setSliceEnabled(!mcad.sliceEnabled)}
          >
            {mcad.sliceEnabled ? 'Slice: On' : 'Slice Plane'}
          </button>
          {mcad.sliceEnabled && (
            <input
              data-testid="v3d-slice-slider"
              aria-label="3D Cross-Section Slice Height mm"
              type="range"
              min={-4}
              max={14}
              step={0.5}
              value={mcad.sliceOffsetMm}
              onChange={(e) => globalMcadThermalStore.setSliceOffsetMm(Number(e.target.value))}
              style={{ width: 64 }}
            />
          )}
          <button
            type="button"
            data-testid="v3d-thermal-btn"
            className={`vd-btn ${mcad.showThermal ? 'vd-btn-primary' : ''}`}
            style={{ minHeight: 22, padding: '2px 7px', fontSize: 11 }}
            disabled={mcad.loadingThermal}
            onClick={() => {
              if (mcad.showThermal) {
                globalMcadThermalStore.toggleThermalOff();
              } else {
                void globalMcadThermalStore.solveThermal({ pcbPath: sync.pcbPath });
              }
            }}
          >
            {mcad.loadingThermal ? 'ElmerFEM...' : mcad.showThermal ? 'Thermal FEM: On' : 'Thermal FEM'}
          </button>
          <select
            aria-label="3D Actor Mode"
            value={actorKind}
            onChange={(e) => setActorKind(e.target.value as 'human' | 'agent')}
            style={{
              backgroundColor: 'var(--vd-bg-canvas)',
              color: 'var(--vd-text-primary)',
              border: '1px solid var(--vd-border-subtle)',
              borderRadius: 4,
              padding: '2px 4px',
              fontSize: 11,
            }}
          >
            <option value="human">Actor: Human</option>
            <option value="agent">Actor: Agent</option>
          </select>
        </div>

        <span style={{ color: 'var(--vd-text-secondary)' }}>
          STEP: {stepDecodedCount}/{meshPayload?.step_models_resolved ?? 0} · {stepExportStatus}
        </span>
      </div>

      {/* Fail-closed KERNEL_LOCK_VIOLATION Toast */}
      {sync.lockViolation && (
        <div
          data-testid="viewport3d-lock-violation-toast"
          role="alert"
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '6px 10px',
            borderRadius: 6,
            backgroundColor: 'rgba(239, 68, 68, 0.14)',
            border: '1px solid var(--vd-human-lock)',
            fontSize: 12,
          }}
        >
          <span>
            <strong style={{ color: 'var(--vd-human-lock)' }}>KERNEL_LOCK_VIOLATION</strong> ·{' '}
            <code>{sync.lockViolation.entityRef}</code> locked ({sync.lockViolation.actorKind} blocked)
          </span>
          <button type="button" className="vd-btn" style={{ minHeight: 20, padding: '1px 6px', fontSize: 11 }} onClick={() => globalKiCadSyncStore.clearLockViolation()}>
            Dismiss
          </button>
        </div>
      )}

      {/* Three.js Canvas + Selectable Component Badges */}
      <div
        style={{
          position: 'relative',
          flex: 1,
          minHeight: 300,
          backgroundColor: '#0B0E14',
          border: '1px solid var(--vd-border-subtle)',
          borderRadius: 6,
          overflow: 'hidden',
        }}
      >
        <canvas
          ref={canvasRef}
          data-testid="viewport-3d-canvas"
          aria-label="Three.js OCCT 3D PCB Assembly Viewport"
          onPointerMove={handleCanvasPointerMove}
          onClick={handleCanvasClick}
          style={{ width: '100%', height: '100%', display: 'block' }}
        />

        {piHeatmap.enabled && piHeatmap.result && (
          <div
            data-testid="v3d-pi-scale-bar"
            className="vd-metric"
            style={{
              position: 'absolute',
              left: 10,
              bottom: 10,
              display: 'flex',
              flexDirection: 'column',
              gap: 3,
              padding: '6px 10px',
              backgroundColor: 'rgba(11, 14, 20, 0.92)',
              border: '1px solid var(--vd-border-subtle)',
              borderRadius: 6,
              fontSize: 10,
              pointerEvents: 'none',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, color: 'var(--vd-text-primary)' }}>
              <span data-testid="v3d-pi-status">
                3D PI {piHeatmap.result.passed ? 'PASS' : 'BOTTLENECK'} · ΔV {(piHeatmap.result.worst_case?.max_ir_drop_mv ?? 0).toFixed(1)}mV
              </span>
              <span style={{ color: 'var(--vd-text-secondary)' }}>
                0.0 — {(piHeatmap.metric === 'current_density_a_mm2'
                  ? piHeatmap.result.heatmap.max_current_density_a_mm2
                  : piHeatmap.result.heatmap.max_ir_drop_mv
                ).toFixed(1)} {piHeatmap.metric === 'current_density_a_mm2' ? 'A/mm²' : 'mV'}
              </span>
            </div>
            <div
              style={{
                height: 8,
                width: 210,
                borderRadius: 4,
                background: `linear-gradient(90deg, ${piHeatmap.result.heatmap.color_stops.join(', ')})`,
              }}
            />
            <span data-testid="v3d-pi-hover-readout" style={{ color: '#93C5FD' }}>
              {piHeatmap.hoverSample
                ? `${piHeatmap.hoverSample.voltageV.toFixed(3)} V @ ${piHeatmap.hoverSample.currentDensityAMm2.toFixed(1)} A/mm²`
                : `${(piHeatmap.result.worst_case?.min_delivered_v ?? 3.3).toFixed(3)} V @ ${(piHeatmap.result.worst_case?.peak_current_density_a_mm2 ?? 0).toFixed(1)} A/mm²`}
            </span>
          </div>
        )}

        {/* P14 CadQuery Enclosure Clash & ElmerFEM Thermal HUD */}
        {(mcad.showEnclosure || mcad.showThermal) && (
          <div
            data-testid="v3d-thermal-scale-bar"
            className="vd-metric"
            style={{
              position: 'absolute',
              right: 10,
              bottom: 10,
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
              padding: '6px 10px',
              backgroundColor: 'rgba(11, 14, 20, 0.92)',
              border: `1px solid ${mcad.clash && !mcad.clash.passed ? '#EF4444' : 'var(--vd-border-subtle)'}`,
              borderRadius: 6,
              fontSize: 10,
              pointerEvents: 'none',
            }}
          >
            {mcad.showEnclosure && mcad.clash && (
              <span
                data-testid="v3d-mcad-status"
                style={{ color: mcad.clash.passed ? '#6ee7b7' : '#FCA5A5' }}
              >
                {mcad.clash.passed
                  ? `MCAD CLASH: 0.0 mm³ (PASS · lid ${mcad.enclosure?.params.lid_height_mm.toFixed(1)}mm)`
                  : `MCAD CLASH: ${mcad.clash.clash_mm3.toFixed(2)} mm³ (${mcad.clash.clashing_refdes.join(', ')})`}
              </span>
            )}
            {mcad.showThermal && mcad.thermal && (
              <>
                <span
                  data-testid="v3d-thermal-status"
                  style={{ color: mcad.thermal.passed ? '#FDBA74' : '#FCA5A5' }}
                >
                  ElmerFEM {mcad.thermal.min_temp_c.toFixed(1)}°C — {mcad.thermal.max_temp_c.toFixed(1)}°C (Tj max {mcad.thermal.peak_junction_temp_c.toFixed(1)}°C)
                </span>
                <div
                  style={{
                    height: 8,
                    width: 210,
                    borderRadius: 4,
                    background: `linear-gradient(90deg, ${mcad.thermal.color_stops.join(', ')})`,
                  }}
                />
              </>
            )}
          </div>
        )}

        {/* Compact Floating Part Selection & Clash HUD */}
        <div
          className="vd-metric"
          style={{
            position: 'absolute',
            left: 10,
            top: 10,
            display: 'flex',
            flexWrap: 'wrap',
            gap: 4,
            maxWidth: 420,
            pointerEvents: 'auto',
          }}
        >
          {(meshPayload?.components ?? []).slice(0, 12).map((c: any) => {
            const active = c.refdes === selectedRefdes;
            const hasClash = clashRefs.has(c.refdes);
            return (
              <button
                key={c.uuid}
                type="button"
                data-testid={`v3d-chip-${c.refdes}`}
                className={`vd-btn ${active ? 'vd-btn-primary' : ''}`}
                style={{
                  minHeight: 20,
                  padding: '1px 6px',
                  fontSize: 10,
                  borderColor: hasClash ? '#EF4444' : c.locked ? '#FBBF24' : undefined,
                  color: hasClash ? '#FCA5A5' : c.locked ? '#FBBF24' : undefined,
                }}
                onClick={() => {
                  globalCrossProbeBus.select([c.refdes], '3d');
                  const target = compAnchorsRef.current.get(c.refdes);
                  if (target && orbitRef.current) {
                    orbitRef.current.target.set(target.position.x, target.position.y, target.position.z);
                    orbitRef.current.update();
                  }
                }}
              >
                {c.refdes}{c.locked ? ' [LOCK]' : ''}
              </button>
            );
          })}
        </div>
      </div>

      {/* Bottom 3D Readout */}
      <div
        className="vd-metric"
        style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--vd-text-secondary)', padding: '2px 4px' }}
      >
        <span>{statusNote}</span>
        <span>
          Selected: {selectedRefdes} · Parts: {meshPayload?.components.length ?? 0} · Clashes: {clashRefs.size}
        </span>
      </div>
    </div>
  );
};
