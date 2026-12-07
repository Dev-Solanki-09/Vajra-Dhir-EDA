import React, { useState } from 'react';

export type WorkspaceMode = 'studio' | 'narad';
export type PersonaId = 'schematic' | 'layout' | 'physics' | 'firmware' | 'release' | 'narad';

export interface TopBarProps {
  mode: WorkspaceMode;
  onModeChange: (mode: WorkspaceMode) => void;
  persona: PersonaId;
  onPersonaChange: (p: PersonaId) => void;
  revId: number;
  naradBadgeCount: number;
  staleArtifacts?: string[];
  onMenuAction?: (menu: string, action: string) => void;
}

const MENUS = ['File', 'Edit', 'View', 'Design', 'Simulate', 'Tools', 'Help'] as const;
const PERSONAS: { id: PersonaId; label: string }[] = [
  { id: 'schematic', label: 'Schematic' },
  { id: 'layout', label: 'Layout' },
  { id: 'physics', label: 'Physics' },
  { id: 'firmware', label: 'Firmware' },
  { id: 'release', label: 'Release' },
  { id: 'narad', label: 'Narad' },
];

export const TopBar: React.FC<TopBarProps> = ({
  mode,
  onModeChange,
  persona,
  onPersonaChange,
  revId,
  naradBadgeCount,
  staleArtifacts = [],
  onMenuAction,
}) => {
  const [dagOpen, setDagOpen] = useState(false);

  return (
    <header
      style={{
        height: 32,
        minHeight: 32,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 8px',
        background: 'var(--bg-chrome)',
        borderBottom: '1px solid var(--border-hairline)',
        fontSize: 'var(--vd-ui-size)',
        color: 'var(--text-primary)',
        zIndex: 'var(--z-topbar, 60)',
        userSelect: 'none',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <strong style={{ fontWeight: 600, letterSpacing: '0.02em', marginRight: 6 }}>
          Vajra-Dhīr
        </strong>
        {MENUS.map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => onMenuAction?.(m, 'open')}
            style={{
              background: 'transparent',
              border: 'none',
              color: 'var(--text-secondary)',
              padding: '2px 6px',
              cursor: 'pointer',
              fontSize: 'var(--vd-ui-size)',
            }}
          >
            {m}
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
        {PERSONAS.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => onPersonaChange(p.id)}
            style={{
              height: 22,
              padding: '0 8px',
              border: '1px solid ' + (persona === p.id ? 'var(--accent-focus)' : 'var(--border-hairline)'),
              background: persona === p.id ? 'var(--bg-active-row)' : 'var(--bg-panel)',
              color: persona === p.id ? 'var(--text-primary)' : 'var(--text-secondary)',
              cursor: 'pointer',
              fontSize: '11px',
            }}
          >
            {p.label}
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 8, position: 'relative' }}>
        <div
          role="group"
          aria-label="Workspace Mode Switcher"
          style={{
            display: 'inline-flex',
            border: '1px solid var(--border-strong)',
            background: 'var(--bg-panel)',
          }}
        >
          <button
            type="button"
            onClick={() => onModeChange('studio')}
            style={{
              height: 22,
              padding: '0 8px',
              border: 'none',
              background: mode === 'studio' ? 'var(--accent-focus)' : 'transparent',
              color: mode === 'studio' ? '#ffffff' : 'var(--text-secondary)',
              cursor: 'pointer',
              fontSize: '11px',
            }}
          >
            Studio
          </button>
          <button
            type="button"
            onClick={() => onModeChange('narad')}
            title="Switch to Narad Mission Control (Ctrl+Shift+A)"
            style={{
              height: 22,
              padding: '0 8px',
              border: 'none',
              borderLeft: '1px solid var(--border-hairline)',
              background: mode === 'narad' ? 'var(--signal-ghost)' : 'transparent',
              color: mode === 'narad' ? '#ffffff' : 'var(--text-primary)',
              cursor: 'pointer',
              fontSize: '11px',
            }}
          >
            ◆ Narad ({naradBadgeCount})
          </button>
        </div>

        <button
          type="button"
          onClick={() => setDagOpen((v) => !v)}
          style={{
            height: 22,
            padding: '0 8px',
            border: '1px solid var(--border-hairline)',
            background: staleArtifacts.length > 0 ? 'var(--bg-active-row)' : 'var(--bg-panel)',
            color: staleArtifacts.length > 0 ? 'var(--signal-warn)' : 'var(--signal-pass)',
            cursor: 'pointer',
            fontFamily: 'var(--vd-font-mono)',
            fontSize: '11px',
          }}
        >
          rev #{revId} · DAG ▾
        </button>

        {dagOpen && (
          <div
            style={{
              position: 'absolute',
              top: '100%',
              right: 0,
              marginTop: 4,
              width: 240,
              padding: 8,
              background: 'var(--vd-bg-popover)',
              border: '1px solid var(--vd-border-strong)',
              zIndex: 'var(--z-popover, 80)',
            }}
          >
            <div style={{ fontWeight: 600, marginBottom: 4 }}>Artifact Freshness (rev #{revId})</div>
            {staleArtifacts.length === 0 ? (
              <div style={{ color: 'var(--signal-pass)', fontSize: 11 }}>All downstream stages FRESH</div>
            ) : (
              <ul style={{ margin: 0, paddingLeft: 16, color: 'var(--signal-warn)', fontSize: 11 }}>
                {staleArtifacts.map((a) => (
                  <li key={a}>{a} (STALE)</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </header>
  );
};
