import React, { useState } from 'react';

export interface NaradProviderMeta {
  id: string;
  name: string;
  requires_key: boolean;
  local: boolean;
  default_model: string;
  base_url: string;
}

export const DEFAULT_NARAD_PROVIDERS: NaradProviderMeta[] = [
  { id: 'deterministic_offline', name: 'Offline Planner (Airgapped $0)', requires_key: false, local: true, default_model: 'vd-offline-ee-v1', base_url: '' },
  { id: 'ollama', name: 'Ollama (Local Loopback)', requires_key: false, local: true, default_model: 'qwen2.5-coder:7b', base_url: 'http://127.0.0.1:11434' },
  { id: 'openai', name: 'OpenAI (BYOK)', requires_key: true, local: false, default_model: 'gpt-4.1-mini', base_url: 'https://api.openai.com/v1' },
  { id: 'anthropic', name: 'Anthropic Claude (BYOK)', requires_key: true, local: false, default_model: 'claude-sonnet-4-5', base_url: 'https://api.anthropic.com/v1' },
  { id: 'gemini', name: 'Google Gemini (BYOK)', requires_key: true, local: false, default_model: 'gemini-2.5-flash', base_url: 'https://generativelanguage.googleapis.com/v1beta' },
  { id: 'openrouter', name: 'OpenRouter (BYOK)', requires_key: true, local: false, default_model: 'anthropic/claude-sonnet-4', base_url: 'https://openrouter.ai/api/v1' },
  { id: 'nous', name: 'Nous Research Portal (BYOK)', requires_key: true, local: false, default_model: 'Hermes-3-Llama-3.1-70B', base_url: 'https://inference-api.nousresearch.com/v1' },
  { id: 'nvidia_nim', name: 'NVIDIA NIM (BYOK)', requires_key: true, local: false, default_model: 'meta/llama-3.1-70b-instruct', base_url: 'https://integrate.api.nvidia.com/v1' },
  { id: 'custom', name: 'Custom OpenAI-Compatible Endpoint', requires_key: false, local: false, default_model: 'custom-model', base_url: 'http://127.0.0.1:8080/v1' },
];

export type DlpTier = 'NDA_AIRGAPPED' | 'PRIVATE_CLOUD_OK' | 'PUBLIC_OPEN';

export interface NaradLlmConfigBarProps {
  providers: NaradProviderMeta[];
  provider: string;
  model: string;
  baseUrl: string;
  dlpTier: DlpTier;
  vaultStatus: Record<string, { configured: boolean; masked: string }>;
  budgetSpentUsd: number;
  budgetCapUsd: number;
  drawerOpen: boolean;
  onToggleDrawer: () => void;
  onChangeProvider: (provider: string, nextModel: string, nextBaseUrl: string) => void;
  onChangeModel: (model: string) => void;
  onChangeBaseUrl: (baseUrl: string) => void;
  onCommitSettings: (patch: { provider?: string; model?: string; base_url?: string }) => void;
  onChangeDlpTier: (tier: DlpTier) => Promise<void>;
  onSaveApiKey: (provider: string, apiKey: string) => Promise<{ ok: boolean; message: string }>;
  onClearApiKey: (provider: string) => Promise<{ ok: boolean; message: string }>;
  onTestConnection: () => Promise<{ ok: boolean; message: string }>;
}

export const NaradLlmConfigBar: React.FC<NaradLlmConfigBarProps> = ({
  providers,
  provider,
  model,
  baseUrl,
  dlpTier,
  vaultStatus,
  budgetSpentUsd,
  budgetCapUsd,
  drawerOpen,
  onToggleDrawer,
  onChangeProvider,
  onChangeModel,
  onChangeBaseUrl,
  onCommitSettings,
  onChangeDlpTier,
  onSaveApiKey,
  onClearApiKey,
  onTestConnection,
}) => {
  const [apiKeyDraft, setApiKeyDraft] = useState('');
  const [statusMsg, setStatusMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);

  const catalog = providers.length > 0 ? providers : DEFAULT_NARAD_PROVIDERS;
  const activeMeta = catalog.find((p) => p.id === provider) || catalog[0];
  const keyInfo = vaultStatus[provider];
  const needsKey = Boolean(activeMeta?.requires_key);
  const keyReady = !needsKey || Boolean(keyInfo?.configured);
  const airgapConflict = dlpTier === 'NDA_AIRGAPPED' && !activeMeta?.local;

  return (
    <div
      data-testid="narad-llm-config-bar"
      style={{
        borderBottom: '1px solid var(--vd-border-subtle)',
        background: 'var(--vd-bg-elevated)',
        padding: '5px 10px',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
        fontSize: 'var(--vd-ui-size)',
      }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--vd-text-secondary)', fontSize: 11 }}>
            <span>AI Provider</span>
            <select
              aria-label="Narad AI Provider"
              data-testid="narad-llm-provider"
              className="vd-select vd-metric"
              value={provider}
              onChange={(e) => {
                const nextId = e.target.value;
                const nextMeta = catalog.find((p) => p.id === nextId) || catalog[0];
                setStatusMsg(null);
                onChangeProvider(nextId, nextMeta.default_model, nextMeta.base_url);
              }}
            >
              {catalog.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--vd-text-secondary)', fontSize: 11 }}>
            <span>Model</span>
            <input
              aria-label="Narad AI Model"
              data-testid="narad-llm-model"
              className="vd-input vd-metric"
              style={{ width: 168 }}
              value={model}
              onChange={(e) => onChangeModel(e.target.value)}
              onBlur={() => onCommitSettings({ model, base_url: baseUrl })}
            />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--vd-text-secondary)', fontSize: 11 }}>
            <span>DLP</span>
            <select
              aria-label="Narad DLP Egress Tier"
              data-testid="narad-dlp-tier"
              className="vd-select vd-metric"
              value={dlpTier}
              onChange={(e) => {
                void onChangeDlpTier(e.target.value as DlpTier);
              }}
            >
              <option value="NDA_AIRGAPPED">NDA_AIRGAPPED (Local Only)</option>
              <option value="PRIVATE_CLOUD_OK">PRIVATE_CLOUD_OK (BYOK Redacted)</option>
              <option value="PUBLIC_OPEN">PUBLIC_OPEN (Cloud Allowed)</option>
            </select>
          </label>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
          <span
            className="vd-pill vd-metric"
            data-testid="narad-key-status-pill"
            style={{
              color: keyReady ? 'var(--vd-pass)' : 'var(--signal-warn)',
              borderColor: keyReady ? 'var(--vd-border-subtle)' : 'var(--signal-warn)',
            }}
          >
            {needsKey ? (keyInfo?.configured ? `Key: ${keyInfo.masked}` : 'API Key Required') : activeMeta?.local ? 'Local / $0' : 'Custom Endpoint'}
          </span>

          {budgetCapUsd > 0 && (
            <span className="vd-pill vd-metric" title="Session LLM Spend / Cap">
              ${budgetSpentUsd.toFixed(3)} / ${budgetCapUsd.toFixed(2)}
            </span>
          )}

          <button
            type="button"
            data-testid="narad-llm-drawer-toggle"
            className={`vd-btn ${drawerOpen || !keyReady || airgapConflict ? 'vd-btn-primary' : ''}`}
            aria-expanded={drawerOpen}
            onClick={onToggleDrawer}
          >
            {drawerOpen ? 'Hide API Key & Endpoint ▴' : 'API Key & Endpoint ▾'}
          </button>
        </div>
      </div>

      {airgapConflict && (
        <div
          role="status"
          data-testid="narad-airgap-notice"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
            padding: '4px 8px',
            background: 'var(--vd-bg-panel)',
            border: '1px solid var(--signal-warn)',
            borderRadius: 2,
            color: 'var(--signal-warn)',
            fontSize: 11,
          }}
        >
          <span>
            Cloud provider <strong>{activeMeta?.name}</strong> is blocked while DLP is <code>NDA_AIRGAPPED</code>. Switch DLP to Private Cloud or use Ollama / Offline Planner.
          </span>
          <button
            type="button"
            data-testid="narad-enable-byok-dlp-btn"
            className="vd-btn"
            onClick={() => void onChangeDlpTier('PRIVATE_CLOUD_OK')}
          >
            Allow Private Cloud (BYOK)
          </button>
        </div>
      )}

      {drawerOpen && (
        <div
          data-testid="narad-llm-config-drawer"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            gap: 6,
            padding: '6px 8px',
            background: 'var(--vd-bg-canvas)',
            border: '1px solid var(--vd-border-subtle)',
            borderRadius: 2,
          }}
        >
          {(provider === 'custom' || provider === 'ollama') && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--vd-text-secondary)', fontSize: 11 }}>
              <span>Endpoint URL</span>
              <input
                aria-label="Custom LLM Endpoint URL"
                data-testid="narad-llm-baseurl"
                className="vd-input vd-metric"
                style={{ width: 220 }}
                value={baseUrl}
                onChange={(e) => onChangeBaseUrl(e.target.value)}
                onBlur={() => onCommitSettings({ model, base_url: baseUrl })}
              />
            </label>
          )}

          {provider !== 'deterministic_offline' && (
            <>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--vd-text-secondary)', fontSize: 11 }}>
                <span>API Key</span>
                <input
                  aria-label="BYOK API Key"
                  data-testid="narad-byok-key-input"
                  type="password"
                  placeholder={keyInfo?.configured ? `Stored (${keyInfo.masked})` : `Paste ${provider} API key`}
                  className="vd-input vd-metric"
                  style={{ width: 210 }}
                  value={apiKeyDraft}
                  onChange={(e) => setApiKeyDraft(e.target.value)}
                />
              </label>

              <button
                type="button"
                data-testid="narad-byok-save-btn"
                className="vd-btn vd-btn-primary"
                disabled={!apiKeyDraft.trim()}
                onClick={async () => {
                  const res = await onSaveApiKey(provider, apiKeyDraft);
                  if (res.ok) setApiKeyDraft('');
                  setStatusMsg({ ok: res.ok, text: res.message });
                }}
              >
                Save Key
              </button>

              {keyInfo?.configured && (
                <button
                  type="button"
                  data-testid="narad-byok-clear-btn"
                  className="vd-btn"
                  onClick={async () => {
                    const res = await onClearApiKey(provider);
                    setStatusMsg({ ok: res.ok, text: res.message });
                  }}
                >
                  Clear Key
                </button>
              )}
            </>
          )}

          <button
            type="button"
            data-testid="narad-byok-test-btn"
            className="vd-btn"
            disabled={testing}
            onClick={async () => {
              setTesting(true);
              try {
                const res = await onTestConnection();
                setStatusMsg({ ok: res.ok, text: res.message });
              } finally {
                setTesting(false);
              }
            }}
          >
            {testing ? 'Testing...' : 'Test Connection'}
          </button>

          {statusMsg && (
            <span
              data-testid="narad-byok-status"
              className="vd-metric"
              style={{ fontSize: 11, color: statusMsg.ok ? 'var(--vd-pass)' : 'var(--signal-error)' }}
            >
              {statusMsg.text}
            </span>
          )}
        </div>
      )}
    </div>
  );
};
