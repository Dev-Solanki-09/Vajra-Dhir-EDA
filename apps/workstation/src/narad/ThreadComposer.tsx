import React, { useState } from 'react';

export interface ThreadComposerProps {
  onSendDirective: (prompt: string) => void;
  onOpenInStudio: () => void;
  busy?: boolean;
  activeProviderLabel?: string;
}

export const ThreadComposer: React.FC<ThreadComposerProps> = ({
  onSendDirective,
  onOpenInStudio,
  busy = false,
  activeProviderLabel = 'Offline Planner',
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
        aria-label="Narad Engineering Directive"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            submit();
          }
        }}
        placeholder={`Steer Narad via ${activeProviderLabel} (Ctrl+Enter to send)...`}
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
          className="vd-btn"
        >
          Open in Studio ↗
        </button>
        <button
          type="button"
          data-testid="narad-send-directive-btn"
          disabled={busy || !text.trim()}
          onClick={submit}
          className="vd-btn vd-btn-primary"
        >
          {busy ? 'Running AI...' : 'Send to Narad'}
        </button>
      </div>
    </div>
  );
};
