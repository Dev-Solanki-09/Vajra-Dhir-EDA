import React, { useState, useEffect, useCallback } from 'react';
import { MissionSidebar, type WorktreeItem } from './MissionSidebar';
import { ThreadFeed, type FeedItem } from './ThreadFeed';
import { ThreadComposer } from './ThreadComposer';
import { ReviewWorkbench } from './ReviewWorkbench';
import type { NaradArtifact } from './ArtifactsViewer';
import {
  DEFAULT_NARAD_PROVIDERS,
  NaradLlmConfigBar,
  type DlpTier,
  type NaradProviderMeta,
} from './NaradLlmConfigBar';
import { useSettingsStore } from '../store/useSettingsStore';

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

  const settingsDlp = useSettingsStore((s) => s.settings.agent.dlpMode);
  const updateSettings = useSettingsStore((s) => s.updateSettings);
  const [providers, setProviders] = useState<NaradProviderMeta[]>(DEFAULT_NARAD_PROVIDERS);
  const [provider, setProvider] = useState('deterministic_offline');
  const [model, setModel] = useState('vd-offline-ee-v1');
  const [baseUrl, setBaseUrl] = useState('');
  const [dlpTier, setDlpTier] = useState<DlpTier>(settingsDlp);
  const [vaultStatus, setVaultStatus] = useState<Record<string, { configured: boolean; masked: string }>>({});
  const [budgetSpentUsd, setBudgetSpentUsd] = useState(0);
  const [budgetCapUsd, setBudgetCapUsd] = useState(5);
  const [llmDrawerOpen, setLlmDrawerOpen] = useState(false);

  const refreshProviders = useCallback(async () => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/agent/providers`);
      if (!r.ok) return;
      const d = await r.json();
      if (Array.isArray(d.providers) && d.providers.length > 0) setProviders(d.providers);
      if (d.vault_status) setVaultStatus(d.vault_status);
      if (d.settings?.provider) setProvider(String(d.settings.provider));
      if (d.settings?.model) setModel(String(d.settings.model));
      if (d.settings?.base_url !== undefined) setBaseUrl(String(d.settings.base_url));
      if (d.dlp?.tier) {
        const t = String(d.dlp.tier) as DlpTier;
        setDlpTier(t);
      }
      if (d.budget) {
        setBudgetSpentUsd(Number(d.budget.spent_usd || 0));
        setBudgetCapUsd(Number(d.budget.max_session_usd || 5));
      }
    } catch {
      // Offline / daemon unreachable fallback keeps defaults interactive
    }
  }, [daemonBaseUrl]);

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
    void refreshProviders();
  }, [refreshArtifacts, refreshProviders]);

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

  const commitAgentSettings = async (patch: { provider?: string; model?: string; base_url?: string }) => {
    try {
      await fetch(`${daemonBaseUrl}/api/v1/agent/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
    } catch {
      // Ignore transient daemon disconnect
    }
  };

  const handleChangeDlpTier = async (tier: DlpTier) => {
    setDlpTier(tier);
    void updateSettings({ agent: { dlpMode: tier } });
    try {
      await fetch(`${daemonBaseUrl}/api/v1/agent/policy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tier }),
      });
    } catch {
      // Ignored cleanly offline
    }
  };

  const handleSaveApiKey = async (provId: string, apiKey: string) => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/agent/vault`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: provId, api_key: apiKey }),
      });
      const d = await r.json();
      if (r.ok) {
        setVaultStatus((prev) => ({
          ...prev,
          [provId]: { configured: Boolean(d.configured), masked: String(d.masked || '') },
        }));
        return { ok: true, message: `Saved to ${d.backend || 'vault'} (${d.masked || 'configured'})` };
      }
      return { ok: false, message: String(d.error || 'Failed to save key') };
    } catch {
      return { ok: false, message: 'Daemon unavailable; cannot reach secure key vault.' };
    }
  };

  const handleClearApiKey = async (provId: string) => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/agent/vault`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: provId, clear: true }),
      });
      if (r.ok) {
        setVaultStatus((prev) => ({ ...prev, [provId]: { configured: false, masked: '' } }));
        return { ok: true, message: `Cleared stored API key for ${provId}.` };
      }
      return { ok: false, message: 'Failed to clear API key.' };
    } catch {
      return { ok: false, message: 'Daemon unavailable; cannot clear key.' };
    }
  };

  const handleTestConnection = async () => {
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/agent/test-connection`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider,
          model,
          base_url: baseUrl,
          dlp_tier: dlpTier,
        }),
      });
      const d = await r.json();
      return { ok: Boolean(d.ok), message: String(d.message || (d.ok ? 'Connected' : 'Blocked')) };
    } catch {
      return { ok: false, message: 'Daemon unreachable for connection test.' };
    }
  };

  const handleSendDirective = async (prompt: string) => {
    setBusy(true);
    setFeed((prev) => [...prev, { id: `${Date.now()}-u`, agent: 'Engineer', kind: 'info', summary: prompt, timestamp: new Date().toISOString() }]);
    try {
      const r = await fetch(`${daemonBaseUrl}/api/v1/narad/directive`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          thread_id: activeThreadId,
          provider,
          model,
          base_url: baseUrl,
        }),
      });
      const d = await r.json();
      if (r.ok && d.ok) {
        const costLabel = Number(d.cost_usd || 0) > 0 ? ` · $${Number(d.cost_usd).toFixed(4)}` : '';
        const tokLabel = Number(d.output_tokens || 0) > 0 ? ` (${d.input_tokens}->${d.output_tokens} tok${costLabel})` : '';
        setFeed((prev) => [
          ...prev,
          {
            id: `${Date.now()}-a`,
            agent: `Narad [${d.provider}:${d.model}]${tokLabel}`,
            kind: 'info',
            summary: String(d.reply || 'Directive completed.'),
            timestamp: new Date().toISOString(),
          },
        ]);
        await Promise.all([refreshArtifacts(), refreshProviders()]);
      } else {
        if (d.error_code === 'API_KEY_MISSING' || d.error_code === 'NDA_AIRGAP_VIOLATION') {
          setLlmDrawerOpen(true);
        }
        setFeed((prev) => [
          ...prev,
          {
            id: `${Date.now()}-e`,
            agent: `Narad [${d.error_code || 'ERROR'}]`,
            kind: 'error',
            summary: String(d.error || 'Failed to run Narad LLM directive.'),
            timestamp: new Date().toISOString(),
          },
        ]);
      }
    } catch {
      setFeed((prev) => [
        ...prev,
        {
          id: `${Date.now()}-e`,
          agent: 'Narad',
          kind: 'error',
          summary: 'Daemon unavailable for Narad directive execution.',
          timestamp: new Date().toISOString(),
        },
      ]);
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
        <NaradLlmConfigBar
          providers={providers}
          provider={provider}
          model={model}
          baseUrl={baseUrl}
          dlpTier={dlpTier}
          vaultStatus={vaultStatus}
          budgetSpentUsd={budgetSpentUsd}
          budgetCapUsd={budgetCapUsd}
          drawerOpen={llmDrawerOpen}
          onToggleDrawer={() => setLlmDrawerOpen((o) => !o)}
          onChangeProvider={(nextProv, nextModel, nextBase) => {
            setProvider(nextProv);
            setModel(nextModel);
            setBaseUrl(nextBase);
            void commitAgentSettings({ provider: nextProv, model: nextModel, base_url: nextBase });
          }}
          onChangeModel={setModel}
          onChangeBaseUrl={setBaseUrl}
          onCommitSettings={(patch) => void commitAgentSettings(patch)}
          onChangeDlpTier={handleChangeDlpTier}
          onSaveApiKey={handleSaveApiKey}
          onClearApiKey={handleClearApiKey}
          onTestConnection={handleTestConnection}
        />
        <ThreadFeed items={feed} />
        <ThreadComposer
          onSendDirective={handleSendDirective}
          onOpenInStudio={onOpenInStudio}
          busy={busy}
          activeProviderLabel={providers.find((p) => p.id === provider)?.name || provider}
        />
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
