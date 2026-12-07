import React from 'react';
import { InlineComments, type ArtifactComment } from './InlineComments';

export interface NaradArtifact {
  artifact_id: string;
  title: string;
  kind: string;
  content: string;
  comments: ArtifactComment[];
}

export const ArtifactsViewer: React.FC<{
  artifacts: NaradArtifact[];
  onAddComment: (artifactId: string, anchor: string, comment: string) => void;
}> = ({ artifacts, onAddComment }) => (
  <div style={{ padding: 10, overflow: 'auto', height: '100%' }}>
    {artifacts.length === 0 ? (
      <div style={{ color: 'var(--text-muted)', fontSize: 11 }}>
        No structured Narad artifacts yet. Run a Narad plan or verification task to generate artifacts.
      </div>
    ) : (
      artifacts.map((art) => (
        <div
          key={art.artifact_id}
          style={{
            border: '1px solid var(--border-hairline)',
            background: 'var(--bg-panel)',
            padding: 8,
            marginBottom: 10,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
            <strong style={{ fontSize: 12 }}>{art.title}</strong>
            <span style={{ fontFamily: 'var(--vd-font-mono)', fontSize: 10.5, color: 'var(--text-muted)' }}>
              {art.kind}
            </span>
          </div>
          <pre
            style={{
              margin: 0,
              padding: 6,
              background: 'var(--bg-app-frame)',
              fontFamily: 'var(--vd-font-mono)',
              fontSize: 11,
              whiteSpace: 'pre-wrap',
            }}
          >
            {art.content}
          </pre>
          <InlineComments
            comments={art.comments || []}
            onAddComment={(anchor, comment) => onAddComment(art.artifact_id, anchor, comment)}
          />
        </div>
      ))
    )}
  </div>
);
