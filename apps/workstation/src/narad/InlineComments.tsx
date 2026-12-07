import React, { useState } from 'react';

export interface ArtifactComment {
  comment_id: string;
  anchor: string;
  author: string;
  comment: string;
  resolved?: boolean;
  created_at_utc?: string;
}

export const InlineComments: React.FC<{
  comments: ArtifactComment[];
  onAddComment: (anchor: string, comment: string) => void;
}> = ({ comments, onAddComment }) => {
  const [anchor, setAnchor] = useState('line:1');
  const [text, setText] = useState('');

  const submit = () => {
    const clean = text.trim();
    if (!clean) return;
    onAddComment(anchor.trim() || 'doc', clean);
    setText('');
  };

  return (
    <div style={{ borderTop: '1px solid var(--border-hairline)', paddingTop: 8, marginTop: 8 }}>
      <div style={{ fontWeight: 600, fontSize: 11, color: 'var(--text-secondary)', marginBottom: 6 }}>
        Inline Comments ({comments.length})
      </div>
      {comments.map((c) => (
        <div
          key={c.comment_id}
          style={{
            padding: '5px 6px',
            borderLeft: '2px solid var(--accent-focus)',
            background: 'var(--bg-chrome)',
            marginBottom: 4,
            fontSize: 11,
          }}
        >
          <div style={{ color: 'var(--text-muted)', fontFamily: 'var(--vd-font-mono)' }}>
            [{c.anchor}] {c.author}
          </div>
          <div style={{ color: 'var(--text-primary)' }}>{c.comment}</div>
        </div>
      ))}
      <div style={{ display: 'flex', gap: 4, marginTop: 6 }}>
        <input
          value={anchor}
          onChange={(e) => setAnchor(e.target.value)}
          placeholder="anchor"
          style={{
            width: 72,
            background: 'var(--bg-panel)',
            color: 'var(--text-primary)',
            border: '1px solid var(--border-strong)',
            padding: '2px 5px',
            fontSize: 11,
          }}
        />
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Add inline comment to steer next turn..."
          style={{
            flex: 1,
            background: 'var(--bg-panel)',
            color: 'var(--text-primary)',
            border: '1px solid var(--border-strong)',
            padding: '2px 5px',
            fontSize: 11,
          }}
        />
        <button
          type="button"
          onClick={submit}
          style={{
            height: 22,
            padding: '0 8px',
            border: '1px solid var(--accent-focus)',
            background: 'var(--bg-elevated)',
            color: 'var(--text-primary)',
            cursor: 'pointer',
            fontSize: 11,
          }}
        >
          Comment
        </button>
      </div>
    </div>
  );
};
