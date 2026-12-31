import React, { useState } from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';

export interface VioletGhostDiffProps {
  proposalId?: string;
  refdes?: string;
  dxNm?: number;
  dyNm?: number;
  summary?: string;
  onDecision?: (decision: 'approve' | 'reject') => void;
}

/**
 * VioletGhostDiffApp (ui://vajra/violet-ghost-diff)
 * Presents proposed mutations touching locked=1 hardware entities for explicit human review.
 */
export const VioletGhostDiffApp: React.FC<VioletGhostDiffProps> = ({
  proposalId = 'ghost-pending',
  refdes = 'U1',
  dxNm = 0,
  dyNm = 0,
  summary = 'Proposed relocation on human-locked component',
  onDecision,
}) => {
  const { app } = useApp({ appInfo: { name: 'violet-ghost-diff', version: '2.0.0' }, capabilities: {} });
  const [status, setStatus] = useState<'pending' | 'approve' | 'reject'>('pending');

  const decide = (choice: 'approve' | 'reject') => {
    setStatus(choice);
    onDecision?.(choice);
    void app?.sendMessage?.({ role: 'user', content: [{ type: 'text', text: `${choice}:${proposalId}` }] });
  };

  return (
    <div data-testid="app-violet-ghost-diff" style={{ height: '100%', background: '#0b0c10', color: '#e2e8f0', padding: 14 }}>
      <h3 style={{ margin: '0 0 8px', color: '#a855f7' }}>Violet Ghost Proposal — {refdes} (locked=1)</h3>
      <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 10 }}>{summary}</div>
      <div style={{ padding: 10, background: '#141b29', border: '1px solid #a855f7', borderRadius: 6, marginBottom: 12, fontFamily: 'monospace' }}>
        <div>proposalId: {proposalId}</div>
        <div>delta_nm: ({dxNm}, {dyNm})</div>
        <div>status: {status}</div>
      </div>
      <div style={{ display: 'flex', gap: 8 }}>
        <button type="button" onClick={() => decide('approve')} style={{ background: '#22c55e', color: '#0b0c10', border: 0, padding: '6px 12px', borderRadius: 4, cursor: 'pointer' }}>
          Approve
        </button>
        <button type="button" onClick={() => decide('reject')} style={{ background: '#ef4444', color: '#fff', border: 0, padding: '6px 12px', borderRadius: 4, cursor: 'pointer' }}>
          Reject
        </button>
      </div>
    </div>
  );
};
