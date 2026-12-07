import React, { useState, useRef } from 'react';
import { AppShell } from '../shell/AppShell';
import type { PersonaId, WorkspaceMode } from '../shell/TopBar';
import { NaradMissionControl } from '../narad/NaradMissionControl';
import { ResilienceBanners } from './ResilienceBanners';
import { WorkstationShell } from '../components/WorkstationShell';
import { useDesignStore } from '../store/useDesignStore';

export const StudioWorkspace: React.FC = () => {
  const [mode, setMode] = useState<WorkspaceMode>('studio');
  const [persona, setPersona] = useState<PersonaId>('layout');
  const cursorRef = useRef<HTMLSpanElement | null>(null);
  const revId = useDesignStore((s) => s.revId);
  const stageFreshness = useDesignStore((s) => s.stageFreshness);
  const staleArtifacts = Object.entries(stageFreshness)
    .filter(([, v]) => v === 'STALE' || v === 'FAILED')
    .map(([k]) => k);

  return (
    <AppShell
      mode={mode}
      onModeChange={setMode}
      persona={persona}
      onPersonaChange={(p) => {
        setPersona(p);
        if (p === 'narad') setMode('narad');
        else setMode('studio');
      }}
      revId={revId}
      naradBadgeCount={0}
      staleArtifacts={staleArtifacts}
      cursorRef={cursorRef}
    >
      <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100%', minHeight: 0 }}>
        <ResilienceBanners
          daemonConnected
          dlpTier="NDA_AIRGAPPED"
          staleCount={staleArtifacts.length}
          unsavedChanges={false}
        />
        <div style={{ flex: 1, minHeight: 0, display: mode === 'studio' ? 'block' : 'none' }}>
          <WorkstationShell />
        </div>
        {mode === 'narad' && (
          <div style={{ flex: 1, minHeight: 0 }}>
            <NaradMissionControl onOpenInStudio={() => setMode('studio')} />
          </div>
        )}
      </div>
    </AppShell>
  );
};
