import React from 'react';

export const WorktreeMergeBar: React.FC<{
  activeThreadId: string;
  onMerge: () => void;
  onDiscard: () => void;
  busy?: boolean;
}> = ({ activeThreadId, onMerge, onDiscard, busy = false }) => (
  <div
    style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      padding: '6px 8px',
      borderBottom: '1px solid var(--border-hairline)',
      background: 'var(--bg-chrome)',
      fontSize: 11,
    }}
  >
    <span style={{ fontFamily: 'var(--vd-font-mono)', color: 'var(--text-secondary)' }}>
      worktree: {activeThreadId}
    </span>
    <div style={{ display: 'flex', gap: 6 }}>
      <button
        type="button"
        disabled={busy}
        onClick={onDiscard}
        style={{
          height: 22,
          padding: '0 8px',
          border: '1px solid var(--border-strong)',
          background: 'var(--bg-panel)',
          color: 'var(--text-secondary)',
          cursor: 'pointer',
          fontSize: 11,
        }}
      >
        Discard
      </button>
      <button
        type="button"
        disabled={busy}
        onClick={onMerge}
        style={{
          height: 22,
          padding: '0 10px',
          border: '1px solid var(--signal-pass)',
          background: 'var(--bg-elevated)',
          color: 'var(--text-primary)',
          cursor: 'pointer',
          fontSize: 11,
        }}
      >
        hw-merge (Preserve Locks)
      </button>
    </div>
  </div>
);
