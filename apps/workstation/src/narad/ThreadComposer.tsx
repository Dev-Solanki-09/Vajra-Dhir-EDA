import React, { useState } from 'react';

export interface ThreadComposerProps {
  onSendDirective: (prompt: string) => void;
  onOpenInStudio: () => void;
  busy?: boolean;
}

export const ThreadComposer: React.FC<ThreadComposerProps> = ({
  onSendDirective,
  onOpenInStudio,
  busy = false,
}) => {
  const [text, setText] = useState('');

  const submit = () => {
    const clean = text.trim();
    if (!clean || busy) return;
    onSendDirective(clean);
    setText('');
  };

  return (
    <div
      style={{
        borderTop: '1px solid var(--border-hairline)',
        background: 'var(--bg-chrome)',
        padding: 8,
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
      }}
    >
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            submit();
          }
        }}
        placeholder="Steer Narad mid-loop or issue engineering directive (Ctrl+Enter to send)..."
        rows={3}
        style={{
          width: '100%',
          resize: 'none',
          background: 'var(--bg-panel)',
          color: 'var(--text-primary)',
          border: '1px solid var(--border-strong)',
          padding: 6,
          fontFamily: 'var(--vd-font-ui)',
          fontSize: 'var(--vd-ui-size)',
        }}
      />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <button
          type="button"
          onClick={onOpenInStudio}
          style={{
            height: 22,
            padding: '0 8px',
            border: '1px solid var(--border-strong)',
            background: 'var(--bg-panel)',
            color: 'var(--text-primary)',
            cursor: 'pointer',
            fontSize: 11,
          }}
        >
          Open in Studio ↗
        </button>
        <button
          type="button"
          disabled={busy || !text.trim()}
          onClick={submit}
          style={{
            height: 22,
            padding: '0 12px',
            border: '1px solid var(--accent-focus)',
            background: 'var(--accent-focus)',
            color: '#ffffff',
            cursor: busy ? 'wait' : 'pointer',
            fontSize: 11,
          }}
        >
          {busy ? 'Running...' : 'Steer / Run'}
        </button>
      </div>
    </div>
  );
};
