import React from 'react';
import { globalCrossProbeBus } from '@vajradhir/crossprobe-bus';
import { globalKiCadSyncStore } from '../../kicadSyncClient';
import { samplePiColormapHex } from '../../piHeatmapStore';
import { MM_TO_NM } from './pcbTypes';

export const Pcb2DOverlays: React.FC<{ ctx: Record<string, any> }> = ({ ctx }) => {
  const {
    pourFilled, piHeatmap, fpItems, probe, dragRefdes, dragPreviewMm, transientPreviews, sync,
    alignGuides, altRedline, routeStartMm, routeCursorMm, activeLayer, aiGhost, setAiGhost,
    spiceOverlay, ghostSegments, mcadThermal, drcScreenMarkers, ratsnestLines, activeHighlightNet, tool, setDragRefdes, setDragPreviewMm, routePreviewSvgPoints, lockedTraceOverlay, setLockedTraceOverlay,
    layersVisible, ratsnestVisible, lockRingsVisible, selectedRefdes, viewerRef, kcModuleRef, handleToggleLock, setStatusNote,
  } = ctx;
  return (
    <>
        {/* Synchronized Overlay Layer (World-to-Screen) */}
        <svg
          data-testid="pcb-interactive-overlay"
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            pointerEvents: 'none',
          }}
        >
          {/* Refilled Copper Pour Zone Indicator (B hotkey) */}
          {pourFilled && (
            <rect
              data-testid="pcb-pour-overlay"
              x={8}
              y={8}
              width="calc(100% - 16px)"
              height="calc(100% - 16px)"
              fill="rgba(59, 130, 246, 0.06)"
              stroke="#3B82F6"
              strokeWidth={1}
              strokeDasharray="6 4"
            />
          )}

          {/* Live Ratsnest across connected pads + Live Net Spotlight */}
          {ratsnestLines.map((rl: any, idx: number) => {
            const matchesNet = activeHighlightNet && rl.net.toLowerCase() === activeHighlightNet.toLowerCase();
            const dimmed = Boolean(activeHighlightNet) && !matchesNet;
            return (
              <line
                key={`rn-${idx}`}
                x1={rl.x1}
                y1={rl.y1}
                x2={rl.x2}
                y2={rl.y2}
                stroke={matchesNet ? '#38BDF8' : '#64748B'}
                strokeWidth={matchesNet ? 1.8 : 0.9}
                strokeDasharray="3 3"
                opacity={dimmed ? 0.25 : 0.85}
              />
            );
          })}

          {/* Footprint hit targets + Amber Human Lock Halos */}
          {fpItems.map((fp: any) => {
            const isSelected = fp.refdes === selectedRefdes;
            const matchesHighlight =
              !activeHighlightNet || fp.nets.some((n: any) => n.toLowerCase() === activeHighlightNet.toLowerCase());
            const x = fp.screenX - fp.screenW / 2;
            const y = fp.screenY - fp.screenH / 2;
            return (
              <g
                key={fp.uuid}
                opacity={matchesHighlight ? 1 : 0.25}
                style={{ pointerEvents: tool === 'select' || tool === 'drag' ? 'auto' : 'none', cursor: tool === 'drag' ? 'grab' : 'pointer' }}
              >
                {lockRingsVisible && fp.locked && (
                  <rect
                    data-testid={`pcb-lock-halo-${fp.refdes}`}
                    x={x - 5}
                    y={y - 5}
                    width={fp.screenW + 10}
                    height={fp.screenH + 10}
                    rx={4}
                    fill="none"
                    stroke="#FBBF24"
                    strokeWidth={2}
                    strokeDasharray="4 2"
                  />
                )}
                {isSelected && (
                  <rect
                    x={x - 2}
                    y={y - 2}
                    width={fp.screenW + 4}
                    height={fp.screenH + 4}
                    rx={3}
                    fill="rgba(56, 189, 248, 0.08)"
                    stroke="#38BDF8"
                    strokeWidth={1.75}
                  />
                )}
                <rect
                  data-testid={`pcb-hit-${fp.refdes}`}
                  x={x}
                  y={y}
                  width={fp.screenW}
                  height={fp.screenH}
                  fill="transparent"
                  onPointerDown={(e) => {
                    e.stopPropagation();
                    globalCrossProbeBus.select([fp.refdes], 'pcb');
                    if (tool === 'drag') {
                      if (fp.locked) {
                        void globalKiCadSyncStore.dispatchOps(
                          `Agent/Drag attempt on locked ${fp.refdes}`,
                          [{ op: 'MOVE_COMPONENT', component_id: fp.refdes, x_nm: Math.round(fp.worldXMm * MM_TO_NM), y_nm: Math.round(fp.worldYMm * MM_TO_NM) }],
                          'agent',
                          fp.refdes
                        );
                      } else {
                        setDragRefdes(fp.refdes);
                        setDragPreviewMm({ refdes: fp.refdes, xMm: fp.worldXMm, yMm: fp.worldYMm });
                      }
                    }
                  }}
                />
                <text
                  x={fp.screenX}
                  y={y - 6}
                  textAnchor="middle"
                  fill={fp.locked ? '#FBBF24' : isSelected ? '#38BDF8' : '#94A3B8'}
                  fontSize={10}
                  fontFamily="var(--vd-font-mono)"
                >
                  {fp.refdes}{fp.locked ? ' [LOCKED]' : ''}
                  {spiceOverlay.powerMw[fp.refdes] !== undefined ? ` (${spiceOverlay.powerMw[fp.refdes]}mW)` : ''}
                </text>
                {spiceOverlay.xrayEnabled && (() => {
                  const netKey = fp.nets.find((n: any) => n && n.toLowerCase() !== 'gnd');
                  const dcVal = netKey
                    ? Object.entries(spiceOverlay.dcNodes).find(([k]) => k.toLowerCase().includes(netKey.toLowerCase().replace(/[^a-z0-9]/g, '_')))?.[1]
                    : undefined;
                  const pMw = spiceOverlay.powerMw[fp.refdes];
                  const hot = pMw !== undefined && pMw > 100;
                  if (dcVal === undefined && pMw === undefined) return null;
                  return (
                    <g data-testid={`pcb-xray-${fp.refdes}`}>
                      {hot && (
                        <circle
                          cx={fp.screenX}
                          cy={fp.screenY}
                          r={Math.max(fp.screenW, fp.screenH) * 0.65}
                          fill="rgba(194, 75, 75, 0.16)"
                          stroke="#C24B4B"
                          strokeWidth={1.5}
                          strokeDasharray="3 2"
                        />
                      )}
                      {dcVal !== undefined && (
                        <text
                          x={fp.screenX}
                          y={fp.screenY + fp.screenH / 2 + 11}
                          textAnchor="middle"
                          fill="#479662"
                          fontSize={9}
                          fontFamily="var(--vd-font-mono)"
                        >
                          {Number(dcVal).toFixed(2)}V
                        </text>
                      )}
                    </g>
                  );
                })()}
              </g>
            );
          })}

          {/* Smart Alignment Guides during drag */}
          {alignGuides.length > 0 && viewerRef.current?.viewport?.camera && kcModuleRef.current && alignGuides.map((g: any, idx: number) => {
            const cam = viewerRef.current!.viewport.camera;
            const kc = kcModuleRef.current!;
            const p1 = g.axis === 'x'
              ? cam.world_to_screen(new kc.Vec2(g.posWorld, g.refStartWorld))
              : cam.world_to_screen(new kc.Vec2(g.refStartWorld, g.posWorld));
            const p2 = g.axis === 'x'
              ? cam.world_to_screen(new kc.Vec2(g.posWorld, g.refEndWorld))
              : cam.world_to_screen(new kc.Vec2(g.refEndWorld, g.posWorld));
            return (
              <g key={`align-${idx}`}>
                <line x1={p1.x} y1={p1.y} x2={p2.x} y2={p2.y} stroke="#38BDF8" strokeWidth={1.25} strokeDasharray="4 2" />
                <text x={(p1.x + p2.x) / 2} y={(p1.y + p2.y) / 2 - 4} fill="#38BDF8" fontSize={9} textAnchor="middle">
                  {g.label}
                </text>
              </g>
            );
          })}

          {/* Alt+Hover Redline Clearance / Measurement */}
          {altRedline && viewerRef.current?.viewport?.camera && kcModuleRef.current && (() => {
            const cam = viewerRef.current!.viewport.camera;
            const kc = kcModuleRef.current!;
            const p1 = cam.world_to_screen(new kc.Vec2(altRedline.x1, altRedline.y1));
            const p2 = cam.world_to_screen(new kc.Vec2(altRedline.x2, altRedline.y2));
            return (
              <g data-testid="pcb-alt-redline">
                <line x1={p1.x} y1={p1.y} x2={p2.x} y2={p2.y} stroke="#EF4444" strokeWidth={1.5} />
                <text x={(p1.x + p2.x) / 2} y={(p1.y + p2.y) / 2 - 5} fill="#FCA5A5" fontSize={10} textAnchor="middle" fontFamily="var(--vd-font-mono)">
                  {altRedline.distMm.toFixed(2)} mm (dX {altRedline.dxMm.toFixed(2)}, dY {altRedline.dyMm.toFixed(2)})
                </text>
              </g>
            );
          })()}

          {/* 45-degree rubberband trace preview */}
          {routePreviewSvgPoints && (
            <polyline
              points={`${routePreviewSvgPoints.p1.x},${routePreviewSvgPoints.p1.y} ${routePreviewSvgPoints.pMid.x},${routePreviewSvgPoints.pMid.y} ${routePreviewSvgPoints.p2.x},${routePreviewSvgPoints.p2.y}`}
              fill="none"
              stroke="#E05D44"
              strokeWidth={3}
              strokeDasharray="6 3"
            />
          )}

          {/* Drag Ghost Preview */}
          {dragPreviewMm && viewerRef.current?.viewport?.camera && kcModuleRef.current && (() => {
            const pt = viewerRef.current!.viewport.camera.world_to_screen(
              new kcModuleRef.current!.Vec2(dragPreviewMm.xMm, dragPreviewMm.yMm)
            );
            return (
              <g>
                <circle cx={pt.x} cy={pt.y} r={14} fill="rgba(56, 189, 248, 0.2)" stroke="#38BDF8" strokeWidth={2} strokeDasharray="4 2" />
                <text x={pt.x} y={pt.y - 18} textAnchor="middle" fill="#38BDF8" fontSize={10} fontFamily="var(--vd-font-mono)">
                  {dragPreviewMm.refdes}: {dragPreviewMm.xMm.toFixed(2)}, {dragPreviewMm.yMm.toFixed(2)} mm
                </text>
              </g>
            );
          })()}

          {/* Power Integrity 2.5D FEM Heatmap Overlay (P13 padne) */}
          {piHeatmap.enabled && piHeatmap.result && viewerRef.current?.viewport?.camera && kcModuleRef.current && (() => {
            const cam = viewerRef.current!.viewport.camera;
            const kc = kcModuleRef.current!;
            const hm = piHeatmap.result!.heatmap;
            const bn = piHeatmap.result!.worst_case?.bottleneck;
            const useJ = piHeatmap.metric === 'current_density_a_mm2';
            const denom = Math.max(1e-3, useJ ? hm.max_current_density_a_mm2 : hm.max_ir_drop_mv);
            const bnPt = bn ? cam.world_to_screen(new kc.Vec2(bn.x_mm, bn.y_mm)) : null;
            return (
              <g data-testid="pcb-pi-heatmap-overlay">
                {hm.segments.map((seg: any, idx: number) => {
                  const p1 = cam.world_to_screen(new kc.Vec2(seg.x1_mm, seg.y1_mm));
                  const p2 = cam.world_to_screen(new kc.Vec2(seg.x2_mm, seg.y2_mm));
                  const norm = Math.min(1, (useJ ? seg.current_density_a_mm2 : seg.ir_drop_mv) / denom);
                  const col = samplePiColormapHex(piHeatmap.colormap, norm);
                  return (
                    <line
                      key={`pi-seg-${idx}`}
                      x1={p1.x}
                      y1={p1.y}
                      x2={p2.x}
                      y2={p2.y}
                      stroke={col}
                      strokeWidth={Math.max(4, seg.width_mm * cam.zoom * 1.1)}
                      strokeLinecap="round"
                      opacity={0.9}
                    />
                  );
                })}
                {bn && bnPt && !piHeatmap.result!.passed && (
                  <g data-testid="pcb-pi-bottleneck-marker">
                    <circle cx={bnPt.x} cy={bnPt.y} r={12} fill="rgba(239, 68, 68, 0.2)" stroke="#EF4444" strokeWidth={2} strokeDasharray="3 2" />
                    <text x={bnPt.x} y={bnPt.y - 16} textAnchor="middle" fill="#FCA5A5" fontSize={9} fontFamily="var(--vd-font-mono)">
                      {bn.current_density_a_mm2.toFixed(0)} A/mm²
                    </text>
                  </g>
                )}
              </g>
            );
          })()}

          {/* Locked Trace Amber Indicator (P12) */}
          {lockedTraceOverlay && viewerRef.current?.viewport?.camera && kcModuleRef.current && (() => {
            const p1 = viewerRef.current!.viewport.camera.world_to_screen(
              new kcModuleRef.current!.Vec2(lockedTraceOverlay.x1_nm / MM_TO_NM, lockedTraceOverlay.y1_nm / MM_TO_NM)
            );
            const p2 = viewerRef.current!.viewport.camera.world_to_screen(
              new kcModuleRef.current!.Vec2(lockedTraceOverlay.x2_nm / MM_TO_NM, lockedTraceOverlay.y2_nm / MM_TO_NM)
            );
            return (
              <g data-testid="pcb-locked-trace-line">
                <line x1={p1.x} y1={p1.y} x2={p2.x} y2={p2.y} stroke="#F59E0B" strokeWidth={5} opacity={0.85} />
                <text x={(p1.x + p2.x) / 2} y={(p1.y + p2.y) / 2 - 6} textAnchor="middle" fill="#FBBF24" fontSize={9}>
                  [LOCKED] {lockedTraceOverlay.net_name}
                </text>
              </g>
            );
          })()}

          {/* Violet Ghost Route Preview (P12) */}
          {ghostSegments.length > 0 && viewerRef.current?.viewport?.camera && kcModuleRef.current && (
            <g data-testid="pcb-route-ghost-overlay">
              {ghostSegments.slice(0, 60).map((gs: any, idx: number) => {
                const p1 = viewerRef.current!.viewport.camera.world_to_screen(
                  new kcModuleRef.current!.Vec2(gs.x1_nm / MM_TO_NM, gs.y1_nm / MM_TO_NM)
                );
                const p2 = viewerRef.current!.viewport.camera.world_to_screen(
                  new kcModuleRef.current!.Vec2(gs.x2_nm / MM_TO_NM, gs.y2_nm / MM_TO_NM)
                );
                return (
                  <line
                    key={`ghost-seg-${idx}`}
                    x1={p1.x}
                    y1={p1.y}
                    x2={p2.x}
                    y2={p2.y}
                    stroke="#8B5CF6"
                    strokeWidth={2.5}
                    strokeDasharray="4 3"
                    opacity={0.9}
                  />
                );
              })}
            </g>
          )}

          {/* Violet AI Ghost Overlay */}
          {aiGhost && viewerRef.current?.viewport?.camera && kcModuleRef.current && (() => {
            const pt = viewerRef.current!.viewport.camera.world_to_screen(
              new kcModuleRef.current!.Vec2(aiGhost.targetXNm / MM_TO_NM, aiGhost.targetYNm / MM_TO_NM)
            );
            return (
              <g data-testid="pcb-ai-ghost">
                <rect
                  x={pt.x - 16}
                  y={pt.y - 12}
                  width={32}
                  height={24}
                  rx={4}
                  fill="rgba(139, 92, 246, 0.22)"
                  stroke="#8B5CF6"
                  strokeWidth={2}
                  strokeDasharray="4 3"
                />
                <text x={pt.x} y={pt.y - 16} textAnchor="middle" fill="#C4B5FD" fontSize={10} fontFamily="var(--vd-font-mono)">
                  AI Ghost: {aiGhost.refdes}
                </text>
              </g>
            );
          })()}

          {/* Clickable P1 DRC Markers */}
          {drcScreenMarkers.map((m: any) => (
            <g
              key={`drc-${m.idx}`}
              data-testid={`pcb-drc-marker-${m.idx}`}
              style={{ pointerEvents: 'auto', cursor: 'pointer' }}
              onClick={(e) => {
                e.stopPropagation();
                globalCrossProbeBus.focusDrc(
                  `drc-${m.idx}`,
                  [m.pos_nm.x_nm - 1_000_000, m.pos_nm.y_nm - 1_000_000, m.pos_nm.x_nm + 1_000_000, m.pos_nm.y_nm + 1_000_000],
                  'pcb'
                );
                setStatusNote(`DRC ${m.severity}: ${m.message}`);
              }}
            >
              <circle
                cx={m.sx}
                cy={m.sy}
                r={9}
                fill={m.severity === 'error' ? 'rgba(239, 68, 68, 0.28)' : 'rgba(245, 158, 11, 0.28)'}
                stroke={m.severity === 'error' ? '#EF4444' : '#F59E0B'}
                strokeWidth={2}
              />
              <text x={m.sx} y={m.sy + 3} textAnchor="middle" fill="#F8FAFC" fontSize={10} fontWeight={700}>
                !
              </text>
            </g>
          ))}
        </svg>

        {/* PI Heatmap Scale Bar & Hover Readout (P13) */}
        {piHeatmap.enabled && piHeatmap.result && (
          <div
            data-testid="pcb-pi-scale-bar"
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
              <span>{piHeatmap.metric === 'current_density_a_mm2' ? 'Current Density (A/mm²)' : 'IR Drop (mV)'}</span>
              <span style={{ color: 'var(--vd-text-secondary)' }}>
                0.0 — {(piHeatmap.metric === 'current_density_a_mm2'
                  ? piHeatmap.result.heatmap.max_current_density_a_mm2
                  : piHeatmap.result.heatmap.max_ir_drop_mv
                ).toFixed(1)} {piHeatmap.metric === 'current_density_a_mm2' ? 'A/mm²' : 'mV'}
              </span>
            </div>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: `repeat(${Math.max(1, piHeatmap.result.heatmap.color_stops.length)}, 1fr)`,
                height: 8,
                width: 210,
                borderRadius: 2,
                overflow: 'hidden',
              }}
            >
              {piHeatmap.result.heatmap.color_stops.map((cs: any, idx: number) => (
                <span key={`stop-${idx}`} style={{ backgroundColor: cs }} />
              ))}
            </div>
            <span data-testid="pcb-pi-hover-readout" style={{ color: '#93C5FD' }}>
              {piHeatmap.hoverSample
                ? `${piHeatmap.hoverSample.voltageV.toFixed(3)} V @ ${piHeatmap.hoverSample.currentDensityAMm2.toFixed(1)} A/mm² (${piHeatmap.hoverSample.net})`
                : `${(piHeatmap.result.worst_case?.min_delivered_v ?? 3.3).toFixed(3)} V @ ${(piHeatmap.result.worst_case?.peak_current_density_a_mm2 ?? 0).toFixed(1)} A/mm²`}
            </span>
          </div>
        )}

        {/* AI Ghost Accept/Reject floating pill */}
        {aiGhost && (
          <div
            data-testid="pcb-ai-ghost-card"
            className="vd-metric"
            style={{
              position: 'absolute',
              right: 10,
              bottom: 10,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: '6px 10px',
              backgroundColor: 'rgba(16, 20, 28, 0.94)',
              border: '1px solid #8B5CF6',
              borderRadius: 6,
              fontSize: 11,
            }}
          >
            <span style={{ color: '#C4B5FD' }}>{aiGhost.description}</span>
            <button
              type="button"
              className="vd-btn vd-btn-primary"
              style={{ minHeight: 22, padding: '2px 8px', fontSize: 11 }}
              onClick={async () => {
                const ghost = aiGhost;
                setAiGhost(null);
                await globalKiCadSyncStore.dispatchOps(
                  `Accept AI Ghost ${ghost.refdes}`,
                  [{ op: 'MOVE_COMPONENT', component_id: ghost.refdes, x_nm: ghost.targetXNm, y_nm: ghost.targetYNm }],
                  'human',
                  ghost.refdes
                );
              }}
            >
              Accept Ghost
            </button>
            <button
              type="button"
              className="vd-btn"
              style={{ minHeight: 22, padding: '2px 8px', fontSize: 11 }}
              onClick={() => setAiGhost(null)}
            >
              Reject
            </button>
          </div>
        )}
    </>
  );
};
