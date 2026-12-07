import React from 'react';

export interface FeedItem {
  id: string;
  agent: string;
  kind: 'info' | 'tool' | 'approval' | 'violet_ghost' | 'error';
  summary: string;
  timestamp: string;
}

export const ThreadFeed: React.FC<{ items: FeedItem[] }> = ({ items }) => (
  <div
    style={{
      flex: 1,
      minHeight: 0,
      overflow: 'auto',
      padding: 10,
      display: 'flex',
      flexDirection: 'column',
      gap: 8,
    }}
  >
    {items.length === 0 ? (
      <div style={{ color: 'var(--text-muted)', fontSize: 'var(--vd-ui-size)' }}>
        Narad v0.0.1 ready. Issue a hardware engineering directive or fork a parallel worktree.
      </div>
    ) : (
      items.map((item) => {
        const borderCol =
          item.kind === 'violet_ghost'
            ? 'var(--signal-ghost)'
            : item.kind === 'approval'
              ? 'var(--signal-warn)'
              : item.kind === 'error'
                ? 'var(--signal-error)'
                : 'var(--border-hairline)';
        return (
          <div
            key={item.id}
            style={{
              border: `1px solid ${borderCol}`,
              background: 'var(--bg-panel)',
              padding: 8,
              fontSize: 'var(--vd-ui-size)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4, fontSize: 11 }}>
              <strong style={{ color: 'var(--text-primary)' }}>{item.agent}</strong>
              <span style={{ color: 'var(--text-muted)', fontFamily: 'var(--vd-font-mono)' }}>{item.timestamp}</span>
            </div>
            <div style={{ color: 'var(--text-secondary)', whiteSpace: 'pre-wrap' }}>{item.summary}</div>
          </div>
        );
      })
    )}
  </div>
);
