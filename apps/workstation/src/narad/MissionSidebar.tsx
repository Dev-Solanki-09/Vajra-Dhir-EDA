import React from 'react';

export interface WorktreeItem {
  threadId: string;
  dbPath: string;
  status: 'active' | 'merged' | 'conflict';
}

export interface MissionSidebarProps {
  threads: { id: string; title: string; unread: number }[];
  activeThreadId: string;
  onSelectThread: (id: string) => void;
  worktrees: WorktreeItem[];
  onCreateWorktree: () => void;
  skillsCount: number;
  memoryCount: number;
}

export const MissionSidebar: React.FC<MissionSidebarProps> = ({
  threads,
  activeThreadId,
  onSelectThread,
  worktrees,
  onCreateWorktree,
  skillsCount,
  memoryCount,
}) => (
  <aside
    style={{
      width: 240,
      minWidth: 220,
      borderRight: '1px solid var(--border-hairline)',
      background: 'var(--bg-panel)',
      display: 'flex',
      flexDirection: 'column',
      overflow: 'auto',
      padding: 8,
      gap: 12,
      fontSize: 'var(--vd-ui-size)',
    }}
  >
    <section>
      <div style={{ fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6, fontSize: 10.5, textTransform: 'uppercase' }}>
        Inbox Threads
      </div>
      {threads.map((t) => (
        <button
          key={t.id}
          type="button"
          onClick={() => onSelectThread(t.id)}
          style={{
            display: 'flex',
            width: '100%',
            justifyContent: 'space-between',
            padding: '5px 6px',
            border: '1px solid ' + (t.id === activeThreadId ? 'var(--accent-focus)' : 'transparent'),
            background: t.id === activeThreadId ? 'var(--bg-active-row)' : 'transparent',
            color: 'var(--text-primary)',
            cursor: 'pointer',
            textAlign: 'left',
          }}
        >
          <span>{t.title}</span>
          {t.unread > 0 && <span style={{ color: 'var(--signal-ghost)' }}>({t.unread})</span>}
        </button>
      ))}
    </section>

    <section>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
        <span style={{ fontWeight: 600, color: 'var(--text-secondary)', fontSize: 10.5, textTransform: 'uppercase' }}>
          Parallel Worktrees
        </span>
        <button
          type="button"
          onClick={onCreateWorktree}
          style={{
            height: 20,
            padding: '0 6px',
            border: '1px solid var(--border-strong)',
            background: 'var(--bg-elevated)',
            color: 'var(--text-primary)',
            cursor: 'pointer',
            fontSize: 11,
          }}
        >
          + Fork
        </button>
      </div>
      {worktrees.length === 0 ? (
        <div style={{ color: 'var(--text-muted)', fontSize: 11 }}>No active .vd-worktrees</div>
      ) : (
        worktrees.map((w) => (
          <div
            key={w.threadId}
            style={{
              padding: '4px 6px',
              border: '1px solid var(--border-hairline)',
              marginBottom: 4,
              fontFamily: 'var(--vd-font-mono)',
              fontSize: 11,
            }}
          >
            <div>{w.threadId}</div>
            <div style={{ color: w.status === 'conflict' ? 'var(--signal-ghost)' : 'var(--signal-pass)' }}>
              {w.status}
            </div>
          </div>
        ))
      )}
    </section>

    <section style={{ borderTop: '1px solid var(--border-hairline)', paddingTop: 8 }}>
      <div style={{ fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 4, fontSize: 10.5, textTransform: 'uppercase' }}>
        Narad Core v0.0.1
      </div>
      <div style={{ color: 'var(--text-secondary)', fontSize: 11 }}>Skills: {skillsCount} (Approval Gated)</div>
      <div style={{ color: 'var(--text-secondary)', fontSize: 11 }}>Memory FTS5: {memoryCount} entries</div>
    </section>
  </aside>
);
