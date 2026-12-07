import React from 'react';

export interface StatusBarProps {
  cursorRef?: React.RefObject<HTMLSpanElement | null>;
  gridMm?: number;
  dlpTier?: string;
  revId?: number;
  gateStatus?: string;
}

export const StatusBar: React.FC<StatusBarProps> = ({
  cursorRef,
  gridMm = 0.5,
  dlpTier = 'NDA_AIRGAPPED',
  revId = 1,
  gateStatus = 'G4_VIRTUAL_LAB',
}) => (
  <footer
    style={{
      height: 22,
      minHeight: 22,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      padding: '0 8px',
      background: 'var(--bg-chrome)',
      borderTop: '1px solid var(--border-hairline)',
      fontFamily: 'var(--vd-font-mono)',
      fontSize: '11px',
      color: 'var(--text-secondary)',
      zIndex: 'var(--z-sticky, 20)',
    }}
  >
    <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
      <span ref={cursorRef}>X: 0.000 mm  Y: 0.000 mm</span>
      <span>Grid: {gridMm.toFixed(2)} mm</span>
    </div>
    <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
      <span style={{ color: 'var(--vd-dlp-airgap)' }}>{dlpTier}</span>
      <span>{gateStatus}</span>
      <span>rev #{revId}</span>
    </div>
  </footer>
);
