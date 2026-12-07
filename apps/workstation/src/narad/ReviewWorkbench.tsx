import React, { useState } from 'react';
import { ArtifactsViewer, type NaradArtifact } from './ArtifactsViewer';
import { HardwareCodeDiffView, type BomDiffRow } from './HardwareCodeDiffView';
import { WorktreeMergeBar } from './WorktreeMergeBar';

export type ReviewTabId = 'artifacts' | 'diff' | 'preview' | 'verification' | 'trace';

export interface ReviewWorkbenchProps {
  activeThreadId: string;
  artifacts: NaradArtifact[];
  onAddComment: (artifactId: string, anchor: string, comment: string) => void;
  onMergeWorktree: () => void;
  onDiscardWorktree: () => void;
  codeDiffText?: string;
  bomDiff?: BomDiffRow[];
  violetGhosts?: { refdes: string; status: string }[];
  livePreviewSlot?: React.ReactNode;
  verificationSummary?: { ercPassed?: boolean; drcPassed?: boolean; findings?: string[] };
  traceLines?: string[];
}

const TABS: { id: ReviewTabId; label: string }[] = [
  { id: 'artifacts', label: 'Artifacts' },
  { id: 'diff', label: 'Changes & Diff' },
  { id: 'preview', label: 'Live Preview' },
  { id: 'verification', label: 'Verification' },
  { id: 'trace', label: 'Trace & Terminal' },
];

export const ReviewWorkbench: React.FC<ReviewWorkbenchProps> = ({
  activeThreadId,
  artifacts,
  onAddComment,
  onMergeWorktree,
  onDiscardWorktree,
  codeDiffText,
  bomDiff,
  violetGhosts = [],
  livePreviewSlot,
  verificationSummary,
  traceLines = [],
}) => {
  const [tab, setTab] = useState<ReviewTabId>('artifacts');

  return (
    <section
      style={{
        width: 440,
        minWidth: 360,
        borderLeft: '1px solid var(--border-hairline)',
        background: 'var(--bg-panel)',
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
      }}
    >
      <WorktreeMergeBar
        activeThreadId={activeThreadId}
        onMerge={onMergeWorktree}
        onDiscard={onDiscardWorktree}
      />

      <div
        role="tablist"
        style={{
          display: 'flex',
          borderBottom: '1px solid var(--border-hairline)',
          background: 'var(--bg-chrome)',
        }}
      >
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            style={{
              flex: 1,
              height: 26,
              border: 'none',
              borderBottom: tab === t.id ? '2px solid var(--accent-focus)' : '2px solid transparent',
              background: tab === t.id ? 'var(--bg-panel)' : 'transparent',
              color: tab === t.id ? 'var(--text-primary)' : 'var(--text-secondary)',
              cursor: 'pointer',
              fontSize: 11,
            }}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>
        {tab === 'artifacts' && (
          <ArtifactsViewer artifacts={artifacts} onAddComment={onAddComment} />
        )}
        {tab === 'diff' && (
          <HardwareCodeDiffView
            codeDiffText={codeDiffText}
            bomDiff={bomDiff}
            violetGhosts={violetGhosts}
          />
        )}
        {tab === 'preview' && (
          <div style={{ height: '100%', padding: 8 }}>
            {livePreviewSlot || (
              <div style={{ color: 'var(--text-muted)', fontSize: 11 }}>
                Shared WebGL/2D Live Preview ready.
              </div>
            )}
          </div>
        )}
        {tab === 'verification' && (
          <div style={{ padding: 10, fontSize: 11, overflow: 'auto', height: '100%' }}>
            <div style={{ marginBottom: 6 }}>
              ERC: <strong style={{ color: verificationSummary?.ercPassed ? 'var(--signal-pass)' : 'var(--signal-warn)' }}>
                {verificationSummary?.ercPassed ? 'PASS' : 'PENDING'}
              </strong>{' '}
              | DRC:{' '}
              <strong style={{ color: verificationSummary?.drcPassed ? 'var(--signal-pass)' : 'var(--signal-warn)' }}>
                {verificationSummary?.drcPassed ? 'PASS' : 'PENDING'}
              </strong>
            </div>
            {(verificationSummary?.findings || []).map((f, idx) => (
              <div key={idx} style={{ padding: '4px 0', borderBottom: '1px solid var(--border-hairline)' }}>
                {f}
              </div>
            ))}
          </div>
        )}
        {tab === 'trace' && (
          <pre
            style={{
              margin: 0,
              padding: 8,
              height: '100%',
              overflow: 'auto',
              background: 'var(--bg-app-frame)',
              fontFamily: 'var(--vd-font-mono)',
              fontSize: 11,
            }}
          >
            {traceLines.length > 0 ? traceLines.join('\n') : '[narad-trace] Waiting for tool execution...'}
          </pre>
        )}
      </div>
    </section>
  );
};
