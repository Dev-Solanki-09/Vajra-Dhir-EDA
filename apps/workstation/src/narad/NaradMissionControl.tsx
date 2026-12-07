import React, { useState, useEffect, useCallback } from 'react';
import { MissionSidebar, type WorktreeItem } from './MissionSidebar';
import { ThreadFeed, type FeedItem } from './ThreadFeed';
import { ThreadComposer } from './ThreadComposer';
import { ReviewWorkbench } from './ReviewWorkbench';
import type { NaradArtifact } from './ArtifactsViewer';

export interface NaradMissionControlProps {
  daemonBaseUrl?: string;
  onOpenInStudio: () => void;
  livePreviewSlot?: React.ReactNode;
}

export const NaradMissionControl: React.FC<NaradMissionControlProps> = ({
  daemonBaseUrl = '',
  onOpenInStudio,
  livePreviewSlot,
}) => {
  const [activeThreadId, setActiveThreadId] = useState('thr-main');
  const [threads] = useState([{ id: 'thr-main', title: 'Active Hardware Thread', unread: 0 }]);
  const [worktrees, setWorktrees] = useState<WorktreeItem[]>([]);
  const [artifacts, setArtifacts] = useState<NaradArtifact[]>([]);
  const [feed, setFeed] = useState<FeedItem[]>([]);
  const [violetGhosts, setVioletGhosts] = useState<{ refdes: string; status: string }[]>([]);
  const [busy, setBusy] = useState(false);

  const refreshArtifacts = useCallback(async () => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/narad/artifacts`);
      if (r.ok) {
        const d = await r.json();
        if (Array.isArray(d.artifacts)) setArtifacts(d.artifacts);
      }
    } catch {
      // Offline/daemon unreachable handled by resilience banner
    }
  }, [daemonBaseUrl]);

  useEffect(() => {
    void refreshArtifacts();
  }, [refreshArtifacts]);

  const handleCreateWorktree = async () => {
    const tid = `thr-${Date.now().toString(36)}`;
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/narad/worktree/create`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ thread_id: tid }),
      });
      if (r.ok) {
        const d = await r.json();
        setWorktrees((prev) => [...prev, { threadId: d.thread_id, dbPath: d.db_path, status: 'active' }]);
        setActiveThreadId(d.thread_id);
        setFeed((prev) => [
          ...prev,
          { id: `${Date.now()}`, agent: 'Narad-Worktree', kind: 'tool', summary: `Forked isolated worktree ${d.thread_id}`, timestamp: new Date().toISOString() },
        ]);
      }
    } catch {
      setFeed((prev) => [...prev, { id: `${Date.now()}`, agent: 'Narad', kind: 'error', summary: 'Failed to fork worktree', timestamp: new Date().toISOString() }]);
    }
  };

  const handleMergeWorktree = async () => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/narad/worktree/merge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ thread_id: activeThreadId }),
      });
      const d = await r.json();
      if (Array.isArray(d.violet_ghosts) && d.violet_ghosts.length > 0) {
        setVioletGhosts(d.violet_ghosts);
        setFeed((prev) => [
          ...prev,
          { id: `${Date.now()}`, agent: 'Narad-Merge', kind: 'violet_ghost', summary: `Violet Ghost preserved ${d.violet_ghosts.length} locked=1 entity(ies)`, timestamp: new Date().toISOString() },
        ]);
      } else if (r.ok) {
        setFeed((prev) => [
          ...prev,
          { id: `${Date.now()}`, agent: 'Narad-Merge', kind: 'info', summary: `Merged ${d.merged_count ?? 0} change(s) into main HW-IR`, timestamp: new Date().toISOString() },
        ]);
      }
    } catch {
      setFeed((prev) => [...prev, { id: `${Date.now()}`, agent: 'Narad', kind: 'error', summary: 'hw-merge request failed', timestamp: new Date().toISOString() }]);
    }
  };

  const handleAddComment = async (artifactId: string, anchor: string, comment: string) => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/narad/artifact/comment`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ artifact_id: artifactId, anchor, author: 'engineer', comment }),
      });
      if (r.ok) {
        await refreshArtifacts();
      }
    } catch {
      // ignore transient
    }
  };

  const handleSendDirective = async (prompt: string) => {
    setBusy(true);
    setFeed((prev) => [...prev, { id: `${Date.now()}-u`, agent: 'Engineer', kind: 'info', summary: prompt, timestamp: new Date().toISOString() }]);
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/narad/artifact`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: `Plan: ${prompt.slice(0, 40)}`, kind: 'plan', content: `Directive: ${prompt}` }),
      });
      if (r.ok) {
        await refreshArtifacts();
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: 'flex', width: '100%', height: '100%', minHeight: 0, background: 'var(--bg-app-frame)' }}>
      <MissionSidebar
        threads={threads}
        activeThreadId={activeThreadId}
        onSelectThread={setActiveThreadId}
        worktrees={worktrees}
        onCreateWorktree={handleCreateWorktree}
        skillsCount={24}
        memoryCount={0}
      />
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
        <ThreadFeed items={feed} />
        <ThreadComposer onSendDirective={handleSendDirective} onOpenInStudio={onOpenInStudio} busy={busy} />
      </div>
      <ReviewWorkbench
        activeThreadId={activeThreadId}
        artifacts={artifacts}
        onAddComment={handleAddComment}
        onMergeWorktree={handleMergeWorktree}
        onDiscardWorktree={() => setWorktrees((prev) => prev.filter((w) => w.threadId !== activeThreadId))}
        violetGhosts={violetGhosts}
        livePreviewSlot={livePreviewSlot}
      />
    </div>
  );
};
