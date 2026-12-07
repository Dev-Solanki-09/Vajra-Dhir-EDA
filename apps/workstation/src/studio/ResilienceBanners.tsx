import React from 'react';

export interface ResilienceBannersProps {
  daemonConnected: boolean;
  dlpTier: string;
  staleCount: number;
  unsavedChanges: boolean;
  onRetryDaemon?: () => void;
  onRebuildStale?: () => void;
  onSave?: () => void;
}

export const ResilienceBanners: React.FC<ResilienceBannersProps> = ({
  daemonConnected,
  dlpTier,
  staleCount,
  unsavedChanges,
  onRetryDaemon,
  onRebuildStale,
  onSave,
}) => {
  if (daemonConnected && dlpTier !== 'NDA_AIRGAPPED' && staleCount === 0 && !unsavedChanges) {
    return null;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', fontSize: 11 }}>
      {!daemonConnected && (
        <div
          role="alert"
          style={{
            padding: '4px 10px',
            background: 'var(--bg-active-row)',
            borderBottom: '1px solid var(--signal-error)',
            color: 'var(--signal-error)',
            display: 'flex',
            justifyContent: 'space-between',
          }}
        >
          <span>Daemon Disconnected — HW-IR mutations paused fail-closed.</span>
          {onRetryDaemon && (
            <button type="button" onClick={onRetryDaemon} style={{ background: 'transparent', border: '1px solid var(--signal-error)', color: 'inherit', cursor: 'pointer', fontSize: 10.5 }}>
              Reconnect
            </button>
          )}
        </div>
      )}
      {dlpTier === 'NDA_AIRGAPPED' && (
        <div
          style={{
            padding: '2px 10px',
            background: 'var(--bg-chrome)',
            borderBottom: '1px solid var(--border-hairline)',
            color: 'var(--vd-dlp-airgap)',
          }}
        >
          Airgap Active (NDA_AIRGAPPED): External LLM/telemetry TCP blocked; local Ollama 127.0.0.1:11434 only.
        </div>
      )}
      {staleCount > 0 && (
        <div
          style={{
            padding: '3px 10px',
            background: 'var(--bg-panel)',
            borderBottom: '1px solid var(--signal-warn)',
            color: 'var(--signal-warn)',
            display: 'flex',
            justifyContent: 'space-between',
          }}
        >
          <span>{staleCount} downstream verification artifact(s) marked STALE_INVALIDATED.</span>
          {onRebuildStale && (
            <button type="button" onClick={onRebuildStale} style={{ background: 'transparent', border: '1px solid var(--signal-warn)', color: 'inherit', cursor: 'pointer', fontSize: 10.5 }}>
              Re-verify
            </button>
          )}
        </div>
      )}
      {unsavedChanges && (
        <div
          style={{
            padding: '3px 10px',
            background: 'var(--bg-panel)',
            borderBottom: '1px solid var(--border-strong)',
            color: 'var(--text-secondary)',
            display: 'flex',
            justifyContent: 'space-between',
          }}
        >
          <span>Unsaved workspace edits pending commit.</span>
          {onSave && (
            <button type="button" onClick={onSave} style={{ background: 'transparent', border: '1px solid var(--border-strong)', color: 'inherit', cursor: 'pointer', fontSize: 10.5 }}>
              Commit Now
            </button>
          )}
        </div>
      )}
    </div>
  );
};
