import React from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';

export interface HotspotInspectorProps {
  refdes?: string;
  peakTjC?: number;
  ambientC?: number;
  thermalViaCount?: number;
}

/**
 * HotspotInspectorApp (ui://vajra/hotspot-inspector)
 * Inspects thermal hotspots, junction rise, and stitching thermal-via array density.
 */
export const HotspotInspectorApp: React.FC<HotspotInspectorProps> = ({
  refdes = 'U2',
  peakTjC = 67.3,
  ambientC = 25.0,
  thermalViaCount = 9,
}) => {
  useApp({ appInfo: { name: 'hotspot-inspector', version: '2.0.0' }, capabilities: {} });
  const deltaT = peakTjC - ambientC;
  const severity = peakTjC > 105 ? '#ef4444' : peakTjC > 85 ? '#f59e0b' : '#22c55e';

  return (
    <div data-testid="app-hotspot-inspector" style={{ height: '100%', background: '#0b0c10', color: '#e2e8f0', padding: 14 }}>
      <h3 style={{ margin: '0 0 8px', color: '#f59e0b' }}>Thermal Hotspot — {refdes}</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, fontFamily: 'monospace' }}>
        <div style={{ background: '#141b29', padding: 10, borderRadius: 6, border: `1px solid ${severity}` }}>
          <div style={{ fontSize: 10, color: '#94a3b8' }}>Peak Tj</div>
          <div style={{ fontSize: 16, color: severity }}>{peakTjC.toFixed(1)}°C</div>
        </div>
        <div style={{ background: '#141b29', padding: 10, borderRadius: 6, border: '1px solid #1f2430' }}>
          <div style={{ fontSize: 10, color: '#94a3b8' }}>ΔT Rise</div>
          <div style={{ fontSize: 16 }}>{deltaT.toFixed(1)} K</div>
        </div>
        <div style={{ background: '#141b29', padding: 10, borderRadius: 6, border: '1px solid #1f2430' }}>
          <div style={{ fontSize: 10, color: '#94a3b8' }}>Thermal Vias</div>
          <div style={{ fontSize: 16 }}>{thermalViaCount}</div>
        </div>
      </div>
    </div>
  );
};
