import React, { useState } from 'react';

export interface RepairSuggestion {
  refdes: string;
  legacy_footprint: string;
  suggested_vault_footprint: string;
  suggested_value: string;
  confidence: number;
}

export interface ForeignImportResult {
  ok: boolean;
  format: string;
  kicad_pcb_path: string;
  imported_components: number;
  imported_nets: number;
  drc: { passed: boolean; violations: Array<{ code: string; message: string }> };
  repair_report: {
    unmapped_footprints: RepairSuggestion[];
    drc_error_count: number;
    requires_repair: boolean;
  };
}

interface MigrationRepairModalProps {
  open: boolean;
  onClose: () => void;
  onImported?: (res: ForeignImportResult) => void;
}

export const MigrationRepairModal: React.FC<MigrationRepairModalProps> = ({
  open,
  onClose,
  onImported,
}) => {
  const [sourcePath, setSourcePath] = useState('');
  const [format, setFormat] = useState<'auto' | 'kicad' | 'altium' | 'eagle' | 'easyeda' | 'horizon' | 'ipc2581' | 'odbpp'>('auto');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ForeignImportResult | null>(null);
  const [accepted, setAccepted] = useState<Record<string, boolean>>({});

  if (!open) return null;

  const runImport = async () => {
    if (!sourcePath.trim()) {
      setError('Enter a foreign project or board file path.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const resp = await fetch('/api/v1/import/foreign', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source_path: sourcePath.trim(), format }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        setError(data.message || data.error || 'Import failed');
      } else {
        setResult(data as ForeignImportResult);
        onImported?.(data as ForeignImportResult);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Network error during foreign import');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-label="Foreign EDA Migration & Repair"
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(7, 9, 13, 0.78)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1200,
      }}
    >
      <div
        style={{
          width: 640,
          maxWidth: '94vw',
          maxHeight: '86vh',
          overflowY: 'auto',
          background: '#12161E',
          border: '1px solid var(--vd-border-subtle, #2A3241)',
          borderRadius: 8,
          padding: 16,
          color: '#E5E7EB',
          display: 'grid',
          gap: 12,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <strong style={{ fontSize: 15 }}>Universal Foreign EDA Migration &amp; Vault Repair</strong>
          <button type="button" className="vd-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 160px auto', gap: 8 }}>
          <input
            type="text"
            className="vd-input"
            placeholder="Path to .kicad_pcb, .PcbDoc, .brd, .epro, board.json, IPC-2581..."
            value={sourcePath}
            onChange={(e) => setSourcePath(e.target.value)}
          />
          <select
            className="vd-select"
            value={format}
            onChange={(e) => setFormat(e.target.value as typeof format)}
          >
            <option value="auto">Auto-Detect</option>
            <option value="kicad">KiCad 6-9</option>
            <option value="altium">Altium (.PcbDoc/.SchDoc)</option>
            <option value="eagle">Eagle (.brd/.sch)</option>
            <option value="easyeda">EasyEDA (.epro/.json)</option>
            <option value="horizon">Horizon EDA</option>
            <option value="ipc2581">IPC-2581C</option>
            <option value="odbpp">ODB++</option>
          </select>
          <button type="button" className="vd-btn vd-btn-primary" disabled={busy} onClick={() => void runImport()}>
            {busy ? 'Importing...' : 'Import & Audit'}
          </button>
        </div>

        {error && (
          <div role="alert" style={{ color: '#EF4444', fontSize: 12 }}>
            {error}
          </div>
        )}

        {result && (
          <div style={{ display: 'grid', gap: 10, fontSize: 12 }}>
            <div style={{ display: 'flex', gap: 16, fontFamily: 'var(--vd-font-mono)' }}>
              <span>Format: {result.format.toUpperCase()}</span>
              <span>Components: {result.imported_components}</span>
              <span>Nets: {result.imported_nets}</span>
              <span style={{ color: result.drc.passed ? '#2DD4BF' : '#F59E0B' }}>
                Post-Import vd-drc: {result.repair_report.drc_error_count} finding(s)
              </span>
            </div>

            {result.repair_report.unmapped_footprints.length > 0 && (
              <div style={{ border: '1px solid #2A3241', borderRadius: 6, padding: 8, display: 'grid', gap: 6 }}>
                <strong>PartVault Footprint Repair Suggestions ({result.repair_report.unmapped_footprints.length})</strong>
                {result.repair_report.unmapped_footprints.map((u) => (
                  <div key={u.refdes} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span style={{ fontFamily: 'var(--vd-font-mono)' }}>
                      {u.refdes}: {u.legacy_footprint || 'Unknown'} -&gt; {u.suggested_vault_footprint} ({Math.round(u.confidence * 100)}%)
                    </span>
                    <button
                      type="button"
                      className="vd-btn"
                      onClick={() => setAccepted((prev) => ({ ...prev, [u.refdes]: true }))}
                    >
                      {accepted[u.refdes] ? 'Accepted' : 'Apply Repair'}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
