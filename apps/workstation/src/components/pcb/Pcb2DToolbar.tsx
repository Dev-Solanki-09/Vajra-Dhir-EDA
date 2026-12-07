import React from 'react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { globalKiCadSyncStore } from '../../kicadSyncClient';
import { globalPiHeatmapStore } from '../../piHeatmapStore';
import { globalMcadThermalStore } from '../../mcadThermalStore';
import { MM_TO_NM, type PcbTool } from './pcbTypes';
import { globalSpiceOverlayStore } from '../../spiceSimStore';

export const Pcb2DToolbar: React.FC<{ ctx: Record<string, any> }> = ({ ctx }) => {
  const {
    tool, setTool, setRouteStartMm, setRouteCursorMm, activeLayer, setActiveLayer,
    pourFilled, setPourFilled, routeBusy, setRouteBusy, routeSummary, setRouteSummary,
    sync, piHeatmap, mcadThermal, backendLabel, setStatusNote, setGhostSegments, handleSpawnAiGhost, fpItems, viewerRef, handleRotate, selectedRefdes, handleToggleLock, handleTestAgentLockViolation, projectOverlay, spiceOverlay, setLockedTraceOverlay,
  } = ctx;
  return (
    <>
      {/* Top interactive KiCanvas toolbar */}
      <div
        className="vd-metric"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 6,
          padding: '6px 8px',
          backgroundColor: 'var(--vd-bg-panel)',
          border: '1px solid var(--vd-border-subtle)',
          borderRadius: 6,
          fontSize: 11,
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, alignItems: 'center' }}>
          {([
            { id: 'select', label: 'Select' },
            { id: 'drag', label: 'Drag (G)' },
            { id: 'route', label: 'Route 45° (X)' },
            { id: 'via', label: 'Via (V)' },
          ] as Array<{ id: PcbTool; label: string }>).map((btn) => (
            <button
              key={btn.id}
              type="button"
              className={`vd-btn ${tool === btn.id ? 'vd-btn-primary' : ''}`}
              style={{ minHeight: 24, padding: '2px 8px', fontSize: 11 }}
              onClick={() => setTool(btn.id)}
            >
              {btn.label}
            </button>
          ))}
          <button
            type="button"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11, color: activeLayer === 'F.Cu' ? '#F87171' : '#60A5FA' }}
            onClick={() => setActiveLayer((l: any) => (l === 'F.Cu' ? 'B.Cu' : 'F.Cu'))}
          >
            Layer: {activeLayer}
          </button>
          <button
            type="button"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11 }}
            onClick={() => void handleRotate(selectedRefdes)}
          >
            Rotate +90° (R)
          </button>
          <button
            type="button"
            className="vd-btn vd-btn-lock"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11 }}
            onClick={() => void handleToggleLock(selectedRefdes)}
          >
            Lock Toggle (L)
          </button>
          <button
            type="button"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11, borderColor: 'var(--vd-agent-pulse)' }}
            onClick={handleSpawnAiGhost}
          >
            AI Suggest
          </button>
          <button
            type="button"
            data-testid="test-agent-lock-guard-btn"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11, color: 'var(--vd-human-lock)' }}
            onClick={() => void handleTestAgentLockViolation()}
          >
            Test Lock Guard
          </button>
          <button
            type="button"
            data-testid="run-kicad-drc-btn"
            className="vd-btn vd-btn-primary"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11 }}
            onClick={() => void globalKiCadSyncStore.runDrc()}
          >
            Run DRC
          </button>
          <button
            type="button"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11 }}
            onClick={() => {
              viewerRef.current?.zoom_to_board();
              projectOverlay();
            }}
          >
            Fit
          </button>
          {(['vout_3v3', 'sw_node', 'v_mcu_3v3', 'vin_12v'] as const).map((net) => {
            const vDc = spiceOverlay.dcNodes[net];
            const isProbed = spiceOverlay.activeProbeNet === net;
            return (
              <button
                key={net}
                type="button"
                data-testid={`pcb-probe-net-${net}`}
                className={isProbed ? 'vd-btn vd-btn-primary' : 'vd-btn'}
                style={{ minHeight: 24, padding: '2px 6px', fontSize: 10 }}
                onClick={() => {
                  globalSpiceOverlayStore.update({ activeProbeNet: net });
                  globalCrossProbeBus.highlightNet(net, 'pcb', '#F59E0B');
                  setStatusNote(`SPICE Probe -> v(${net})${vDc !== undefined ? ` (${vDc.toFixed(2)}V)` : ''}`);
                }}
              >
                Probe {net}
                {vDc !== undefined ? ` ${vDc.toFixed(2)}V` : ''}
              </button>
            );
          })}
          <button
            type="button"
            data-testid="pcb-lock-trace-btn"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 6px', fontSize: 10, color: '#FBBF24' }}
            disabled={routeBusy}
            onClick={() => {
              setRouteBusy(true);
              void fetch('/api/v1/route/lock-trace', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ locked: true }),
              })
                .then((r) => r.json())
                .then((d) => {
                  if (d.ok) {
                    setLockedTraceOverlay(d);
                    setRouteSummary(`Locked trace ${d.net_name} · SHA ${String(d.sha256).slice(0, 10)}`);
                  }
                })
                .catch(() => {})
                .finally(() => setRouteBusy(false));
            }}
          >
            Lock Trace
          </button>
          <button
            type="button"
            data-testid="pcb-autoroute-preview-btn"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 6px', fontSize: 10, color: '#C4B5FD' }}
            disabled={routeBusy}
            onClick={() => {
              setRouteBusy(true);
              void fetch('/api/v1/route/auto', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ reroute_unlocked: true, preview_only: true, run_drc: false }),
              })
                .then((r) => r.json())
                .then((d) => {
                  if (d.ok) {
                    setGhostSegments(Array.isArray(d.ghost_segments) ? d.ghost_segments : []);
                    setRouteSummary(`Ghost Route: ${d.new_segments_count ?? 0} segs (${d.wirelength_mm ?? 0}mm) · Locks verified: ${d.locked_traces_verified ?? 0}`);
                  }
                })
                .catch(() => {})
                .finally(() => setRouteBusy(false));
            }}
          >
            Preview Route
          </button>
          <button
            type="button"
            data-testid="pcb-autoroute-btn"
            className="vd-btn vd-btn-primary"
            style={{ minHeight: 24, padding: '2px 6px', fontSize: 10 }}
            disabled={routeBusy}
            onClick={() => {
              setRouteBusy(true);
              void fetch('/api/v1/route/auto', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ reroute_unlocked: true, preview_only: false, run_drc: false }),
              })
                .then((r) => r.json())
                .then(async (d) => {
                  if (d.ok) {
                    setGhostSegments([]);
                    setRouteSummary(`Routed ${d.total_segments ?? 0} segs (${d.wirelength_mm ?? 0}mm, ${d.parasitic_mohm ?? 0}mOhm) · Locks Verified: ${d.locked_traces_verified ?? 0}`);
                    await globalKiCadSyncStore.fetchFiles();
                  } else {
                    setRouteSummary(`Route error: ${d.error ?? 'failed'}`);
                  }
                })
                .catch(() => {})
                .finally(() => setRouteBusy(false));
            }}
          >
            Auto-Route (KRT)
          </button>
          {routeBusy && (
            <button
              type="button"
              data-testid="pcb-autoroute-cancel-btn"
              className="vd-btn"
              style={{ minHeight: 24, padding: '2px 6px', fontSize: 10, color: '#ef4444' }}
              onClick={() => {
                void fetch('/api/v1/route/cancel', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
                setRouteBusy(false);
                setRouteSummary('Autorouting cancelled');
              }}
            >
              Cancel
            </button>
          )}
          {routeSummary && (
            <span data-testid="pcb-autoroute-status" style={{ fontSize: 10, color: '#6ee7b7' }}>
              {routeSummary}
            </span>
          )}
          <button
            type="button"
            data-testid="pcb-pi-heatmap-toggle"
            className={`vd-btn ${piHeatmap.enabled ? 'vd-btn-primary' : ''}`}
            style={{ minHeight: 24, padding: '2px 6px', fontSize: 10 }}
            disabled={piHeatmap.loading}
            onClick={() => void globalPiHeatmapStore.toggle(sync.pcbPath)}
          >
            {piHeatmap.loading ? 'Solving PI...' : piHeatmap.enabled ? 'PI Heatmap: On' : 'PI Heatmap'}
          </button>
          {piHeatmap.enabled && (
            <select
              data-testid="pcb-pi-metric-select"
              aria-label="Power Integrity Metric"
              value={piHeatmap.metric}
              onChange={(e) => {
                const m = e.target.value as 'ir_drop_mv' | 'current_density_a_mm2';
                globalPiHeatmapStore.setMetric(m);
              }}
              style={{
                backgroundColor: 'var(--vd-bg-canvas)',
                color: 'var(--vd-text-primary)',
                border: '1px solid var(--vd-border-subtle)',
                borderRadius: 4,
                padding: '1px 4px',
                fontSize: 10,
              }}
            >
              <option value="current_density_a_mm2">J (A/mm²)</option>
              <option value="ir_drop_mv">IR Drop (mV)</option>
            </select>
          )}
          {piHeatmap.enabled && piHeatmap.result?.worst_case && !piHeatmap.result.passed && (
            <button
              type="button"
              data-testid="pcb-pi-widen-btn"
              className="vd-btn"
              style={{ minHeight: 24, padding: '2px 6px', fontSize: 10, color: '#FBBF24', borderColor: '#FBBF24' }}
              disabled={piHeatmap.loading}
              onClick={() => void globalPiHeatmapStore.repairBottleneck({ pcbPath: sync.pcbPath })}
            >
              Widen Bottleneck ({piHeatmap.result.worst_case.bottleneck?.suggested_width_mm ?? 1.9}mm)
            </button>
          )}
          {piHeatmap.enabled && piHeatmap.result?.worst_case && (
            <span
              data-testid="pcb-pi-status"
              style={{
                fontSize: 10,
                color: piHeatmap.result.passed ? '#6ee7b7' : '#fca5a5',
              }}
            >
              PI {piHeatmap.result.passed ? 'PASS' : 'BOTTLENECK'} · ΔV {piHeatmap.result.worst_case.max_ir_drop_mv.toFixed(1)}mV · J {piHeatmap.result.worst_case.peak_current_density_a_mm2.toFixed(1)}A/mm² · Vmin {piHeatmap.result.worst_case.min_delivered_v.toFixed(3)}V
            </span>
          )}
          {mcadThermal.showEnclosure && mcadThermal.clash && !mcadThermal.clash.passed && (
            <span data-testid="pcb-mcad-clash-badge" style={{ fontSize: 10, color: '#FCA5A5' }}>
              3D Clash: {mcadThermal.clash.clashing_refdes.join(', ')} ({mcadThermal.clash.clash_mm3.toFixed(1)}mm³)
            </span>
          )}
        </div>

        <div style={{ display: 'flex', gap: 10, color: 'var(--vd-text-secondary)' }}>
          <span>KiCanvas {backendLabel}</span>
          <span style={{ color: sync.wsConnected ? 'var(--vd-pass)' : 'var(--vd-text-secondary)' }}>
            {sync.wsConnected ? 'WS Live' : 'Poll 3s'} · rev {sync.revision}
          </span>
          <span>{sync.drcSummary}</span>
        </div>
      </div>

      {/* Fail-closed KERNEL_LOCK_VIOLATION Toast + Ghost Diff Card */}
      {sync.lockViolation && (
        <div
          data-testid="kernel-lock-violation-toast"
          role="alert"
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 10,
            padding: '8px 12px',
            borderRadius: 6,
            backgroundColor: 'rgba(239, 68, 68, 0.14)',
            border: '1px solid var(--vd-human-lock)',
            fontSize: 12,
          }}
        >
          <div>
            <strong style={{ color: 'var(--vd-human-lock)' }}>KERNEL_LOCK_VIOLATION</strong>{' '}
            <span>
              Blocked non-human mutation on locked <code>{sync.lockViolation.entityRef}</code> — rendered as ghost proposal only.
            </span>
          </div>
          <button
            type="button"
            className="vd-btn"
            style={{ minHeight: 24, padding: '2px 8px', fontSize: 11 }}
            onClick={() => globalKiCadSyncStore.clearLockViolation()}
          >
            Dismiss
          </button>
        </div>
      )}

    </>
  );
};
