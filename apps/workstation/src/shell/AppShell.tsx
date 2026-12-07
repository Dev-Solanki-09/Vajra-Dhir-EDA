import React, { useEffect } from 'react';
import { TopBar, type PersonaId, type WorkspaceMode } from './TopBar';
import { StatusBar } from './StatusBar';

export const LAYOUT_STORAGE_KEY = 'vd.layout.v7';

export interface AppShellProps {
  mode: WorkspaceMode;
  onModeChange: (m: WorkspaceMode) => void;
  persona: PersonaId;
  onPersonaChange: (p: PersonaId) => void;
  revId: number;
  naradBadgeCount?: number;
  staleArtifacts?: string[];
  dlpTier?: string;
  gateStatus?: string;
  cursorRef?: React.RefObject<HTMLSpanElement | null>;
  hideChrome?: boolean;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({
  mode,
  onModeChange,
  persona,
  onPersonaChange,
  revId,
  naradBadgeCount = 0,
  staleArtifacts = [],
  dlpTier = 'NDA_AIRGAPPED',
  gateStatus = 'G4_VIRTUAL_LAB',
  cursorRef,
  hideChrome = false,
  children,
}) => {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'a') {
        e.preventDefault();
        onModeChange(mode === 'studio' ? 'narad' : 'studio');
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mode, onModeChange]);

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        width: '100vw',
        height: '100vh',
        background: 'var(--bg-app-frame)',
        color: 'var(--text-primary)',
        overflow: 'hidden',
      }}
    >
      {!hideChrome && (
        <TopBar
          mode={mode}
          onModeChange={onModeChange}
          persona={persona}
          onPersonaChange={onPersonaChange}
          revId={revId}
          naradBadgeCount={naradBadgeCount}
          staleArtifacts={staleArtifacts}
        />
      )}
      <main style={{ flex: 1, minHeight: 0, overflow: 'hidden', position: 'relative' }}>
        {children}
      </main>
      {!hideChrome && (
        <StatusBar
          cursorRef={cursorRef}
          dlpTier={dlpTier}
          revId={revId}
          gateStatus={gateStatus}
        />
      )}
    </div>
  );
};
