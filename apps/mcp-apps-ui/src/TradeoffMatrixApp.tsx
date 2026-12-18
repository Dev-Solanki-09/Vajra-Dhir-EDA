import React, { useState } from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';

export interface TradeoffCandidate {
  id: string;
  label: string;
  costUsd: number;
  peakTjC: number;
  areaMm2: number;
}

export interface TradeoffMatrixProps {
  objective?: string;
  candidates?: TradeoffCandidate[];
}

/**
 * TradeoffMatrixApp (ui://vajra/tradeoff-matrix)
 * Side-by-side Pareto tradeoff matrix for cost, peak Tj, and board area.
 */
export const TradeoffMatrixApp: React.FC<TradeoffMatrixProps> = ({
  objective = 'Cost vs Thermal vs Area',
  candidates = [
    { id: 'A', label: 'Compact Low-Cost', costUsd: 3.85, peakTjC: 74.2, areaMm2: 450 },
    { id: 'B', label: 'Balanced Baseline', costUsd: 4.3, peakTjC: 67.3, areaMm2: 520 },
    { id: 'C', label: 'Thermal Margin+', costUsd: 5.2, peakTjC: 52.1, areaMm2: 680 },
  ],
}) => {
  useApp({ appInfo: { name: 'tradeoff-matrix', version: '2.0.0' }, capabilities: {} });
  const [chosen, setChosen] = useState(candidates[1]?.id ?? candidates[0]?.id ?? '');

  return (
    <div data-testid="app-tradeoff-matrix" style={{ height: '100%', background: '#0b0c10', color: '#e2e8f0', padding: 14 }}>
      <h3 style={{ margin: '0 0 8px', color: '#38bdf8' }}>Tradeoff Matrix — {objective}</h3>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontFamily: 'monospace', fontSize: 12 }}>
        <thead>
          <tr style={{ color: '#94a3b8', borderBottom: '1px solid #1f2430', textAlign: 'left' }}>
            <th style={{ padding: 6 }}>Design</th>
            <th style={{ padding: 6 }}>Cost</th>
            <th style={{ padding: 6 }}>Peak Tj</th>
            <th style={{ padding: 6 }}>Area</th>
          </tr>
        </thead>
        <tbody>
          {candidates.map((c) => (
            <tr
              key={c.id}
              onClick={() => setChosen(c.id)}
              style={{
                cursor: 'pointer',
                background: chosen === c.id ? '#141b29' : 'transparent',
                borderBottom: '1px solid #1f2430',
              }}
            >
              <td style={{ padding: 6, color: chosen === c.id ? '#38bdf8' : '#e2e8f0' }}>{c.label}</td>
              <td style={{ padding: 6 }}>${c.costUsd.toFixed(2)}</td>
              <td style={{ padding: 6 }}>{c.peakTjC.toFixed(1)}°C</td>
              <td style={{ padding: 6 }}>{c.areaMm2} mm²</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
