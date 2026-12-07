import React, { useEffect, useState } from 'react';

export interface PackStatus {
  id: string;
  label: string;
  installed: boolean;
  version?: string;
}

export const EnvironmentPacksView: React.FC<{ daemonBaseUrl?: string }> = ({ daemonBaseUrl = '' }) => {
  const [packs, setPacks] = useState<PackStatus[]>([
    { id: 'kicad-cli', label: 'KiCad 10 CLI (Channel C)', installed: false },
    { id: 'ngspice-wasm', label: 'eecircuit-engine ngspice WASM', installed: true, version: 'MIT' },
    { id: 'renode', label: 'Renode Co-Sim Engine', installed: false },
    { id: 'ollama', label: 'Local Ollama (127.0.0.1:11434)', installed: false },
  ]);

  useEffect(() => {
    void (async () => {
      try {
        const res = await fetch(`${daemonBaseUrl}/api/doctor`);
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data.tools)) {
            setPacks(
              data.tools.map((t: { id?: string; name?: string; installed?: boolean; version?: string }) => ({
                id: String(t.id || t.name || 'tool'),
                label: String(t.name || t.id || 'Tool'),
                installed: Boolean(t.installed),
                version: t.version,
              }))
            );
          }
        }
      } catch {
        // fallback static state when daemon offline
      }
    })();
  }, [daemonBaseUrl]);

  return (
    <div style={{ padding: 8, border: '1px solid var(--border-hairline)', background: 'var(--bg-panel)', fontSize: 11 }}>
      <div style={{ fontWeight: 600, marginBottom: 6 }}>Environment Resource Packs</div>
      {packs.map((p) => (
        <div
          key={p.id}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            padding: '4px 0',
            borderBottom: '1px solid var(--border-hairline)',
          }}
        >
          <span>{p.label}</span>
          <span style={{ color: p.installed ? 'var(--signal-pass)' : 'var(--signal-warn)', fontFamily: 'var(--vd-font-mono)' }}>
            {p.installed ? `READY ${p.version || ''}` : 'OPTIONAL / OFFLINE'}
          </span>
        </div>
      ))}
    </div>
  );
};
