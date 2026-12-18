import React from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';

export interface BodeWaveformProps {
  signal?: string;
  phaseMarginDeg?: number;
  gainMarginDb?: number;
  samples?: number[];
}

/**
 * BodeWaveformApp (ui://vajra/bode-and-waveform)
 * Displays SMPS loop stability margins (>= 45 deg / >= 10 dB) and transient waveform preview.
 */
export const BodeWaveformApp: React.FC<BodeWaveformProps> = ({
  signal = 'VOUT_3V3',
  phaseMarginDeg = 54.2,
  gainMarginDb = 13.8,
  samples = [0, 1.2, 2.5, 3.1, 3.32, 3.29, 3.3, 3.3],
}) => {
  useApp({ appInfo: { name: 'bode-and-waveform', version: '2.0.0' }, capabilities: {} });
  const pmOk = phaseMarginDeg >= 45;
  const gmOk = gainMarginDb >= 10;
  const maxVal = Math.max(1, ...samples.map((v) => Math.abs(v)));
  const points = samples
    .map((v, i) => `${(i / Math.max(1, samples.length - 1)) * 280},${70 - (v / maxVal) * 56}`)
    .join(' ');

  return (
    <div data-testid="app-bode-waveform" style={{ height: '100%', background: '#0b0c10', color: '#e2e8f0', padding: 14 }}>
      <h3 style={{ margin: '0 0 8px', color: '#38bdf8' }}>Bode & Waveform — {signal}</h3>
      <div style={{ display: 'flex', gap: 12, marginBottom: 10, fontFamily: 'monospace', fontSize: 12 }}>
        <span style={{ color: pmOk ? '#22c55e' : '#ef4444' }}>PM: {phaseMarginDeg.toFixed(1)}°</span>
        <span style={{ color: gmOk ? '#22c55e' : '#ef4444' }}>GM: {gainMarginDb.toFixed(1)} dB</span>
      </div>
      <svg width="100%" viewBox="0 0 280 80" style={{ background: '#141b29', borderRadius: 6, border: '1px solid #1f2430' }}>
        <polyline fill="none" stroke="#38bdf8" strokeWidth="2" points={points} />
      </svg>
    </div>
  );
};
