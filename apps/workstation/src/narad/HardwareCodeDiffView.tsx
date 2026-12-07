import React, { useState } from 'react';

export interface BomDiffRow {
  refdes: string;
  before: string;
  after: string;
}

export const HardwareCodeDiffView: React.FC<{
  codeDiffText?: string;
  bomDiff?: BomDiffRow[];
  violetGhosts?: { refdes: string; status: string }[];
}> = ({ codeDiffText = '', bomDiff = [], violetGhosts = [] }) => {
  const [subtab, setSubtab] = useState<'code' | 'visual' | 'bom'>('code');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: 8, gap: 8 }}>
      <div style={{ display: 'flex', gap: 4 }}>
        {(['code', 'visual', 'bom'] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setSubtab(t)}
            style={{
              height: 22,
              padding: '0 8px',
              border: '1px solid ' + (subtab === t ? 'var(--accent-focus)' : 'var(--border-hairline)'),
              background: subtab === t ? 'var(--bg-active-row)' : 'var(--bg-panel)',
              color: 'var(--text-primary)',
              cursor: 'pointer',
              fontSize: 11,
            }}
          >
            {t === 'code' ? 'Code / .ato Diff' : t === 'visual' ? 'Visual 2D/3D Delta' : 'BOM Diff'}
          </button>
        ))}
      </div>

      {subtab === 'code' && (
        <pre
          style={{
            flex: 1,
            margin: 0,
            padding: 8,
            background: 'var(--bg-app-frame)',
            border: '1px solid var(--border-hairline)',
            fontFamily: 'var(--vd-font-mono)',
            fontSize: 11,
            overflow: 'auto',
          }}
        >
          {codeDiffText || '// No uncommitted hardware diff in active worktree.'}
        </pre>
      )}

      {subtab === 'visual' && (
        <div style={{ flex: 1, padding: 8, border: '1px solid var(--border-hairline)', background: 'var(--bg-panel)', fontSize: 11 }}>
          <div style={{ marginBottom: 6, fontWeight: 600 }}>Violet Ghost Lock Conflicts ({violetGhosts.length})</div>
          {violetGhosts.length === 0 ? (
            <div style={{ color: 'var(--signal-pass)' }}>0 locked=1 collisions</div>
          ) : (
            violetGhosts.map((g) => (
              <div key={g.refdes} style={{ color: 'var(--signal-ghost)', fontFamily: 'var(--vd-font-mono)' }}>
                {g.refdes}: {g.status}
              </div>
            ))
          )}
        </div>
      )}

      {subtab === 'bom' && (
        <div style={{ flex: 1, overflow: 'auto', border: '1px solid var(--border-hairline)', padding: 8, fontSize: 11 }}>
          {bomDiff.length === 0 ? (
            <div style={{ color: 'var(--text-muted)' }}>No BOM changes in current diff.</div>
          ) : (
            bomDiff.map((row) => (
              <div key={row.refdes} style={{ fontFamily: 'var(--vd-font-mono)', marginBottom: 4 }}>
                {row.refdes}: {row.before} -&gt; {row.after}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
};
