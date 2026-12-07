import React, { useEffect, useState } from 'react';

export interface BoardTemplateItem {
  board_id: string;
  name: string;
  family: string;
  summary: string;
  outline_mm: [number, number];
  pin_count: number;
  firmware_target: string;
}

export const BoardMarketplaceModal: React.FC<{
  open: boolean;
  onClose: () => void;
  daemonBaseUrl?: string;
  onImported?: (boardId: string, refdes: string) => void;
}> = ({ open, onClose, daemonBaseUrl = '', onImported }) => {
  const [boards, setBoards] = useState<BoardTemplateItem[]>([]);
  const [query, setQuery] = useState('');
  const [family, setFamily] = useState('');
  const [status, setStatus] = useState('');

  useEffect(() => {
    if (!open) return;
    void (async () => {
      try {
        const res = await fetch(`${daemonBaseUrl}/api/v1/board-packs/catalog`);
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data.boards)) setBoards(data.boards);
        }
      } catch {
        setStatus('Daemon offline');
      }
    })();
  }, [open, daemonBaseUrl]);

  if (!open) return null;

  const filtered = boards.filter((b) => {
    if (family && b.family !== family) return false;
    if (!query.trim()) return true;
    const q = query.trim().toLowerCase();
    return b.name.toLowerCase().includes(q) || b.board_id.toLowerCase().includes(q) || b.summary.toLowerCase().includes(q);
  });

  const handleImport = async (boardId: string) => {
    setStatus(`Importing ${boardId}...`);
    try {
      const res = await fetch(`${daemonBaseUrl}/api/v1/board-packs/import`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ board_id: boardId }),
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        setStatus(`Imported ${data.name} (${data.pins_imported} pins)`);
        onImported?.(boardId, data.refdes);
      } else {
        setStatus(data.error || `HTTP ${res.status}`);
      }
    } catch {
      setStatus('Import failed (daemon offline)');
    }
  };

  return (
    <div
      role="dialog"
      aria-label="SBC & MCU Board Templates Marketplace"
      style={{
        position: 'fixed',
        inset: 0,
        background: 'var(--vd-bg-backdrop)',
        display: 'grid',
        placeItems: 'center',
        zIndex: 'var(--z-modal, 100)',
      }}
    >
      <div
        style={{
          width: 720,
          maxWidth: '94vw',
          maxHeight: '84vh',
          display: 'flex',
          flexDirection: 'column',
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-strong)',
          color: 'var(--text-primary)',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '8px 12px',
            background: 'var(--bg-chrome)',
            borderBottom: '1px solid var(--border-hairline)',
          }}
        >
          <strong style={{ fontSize: 12.5 }}>Board Templates Marketplace (7-Layer SBC Digital Twins)</strong>
          <button type="button" className="vd-btn" onClick={onClose}>Close</button>
        </div>

        <div style={{ display: 'flex', gap: 6, padding: 8, borderBottom: '1px solid var(--border-hairline)' }}>
          <input
            className="vd-input"
            placeholder="Search Arduino, RPi 1-5, HAT+, Pico, ESP32, STM32, Teensy, Jetson..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ flex: 1 }}
          />
          <select className="vd-select" value={family} onChange={(e) => setFamily(e.target.value)}>
            <option value="">All Families ({boards.length})</option>
            <option value="arduino">Arduino</option>
            <option value="raspberry-pi">Raspberry Pi</option>
            <option value="espressif">Espressif</option>
            <option value="stm32">STM32</option>
            <option value="pjrc">Teensy</option>
            <option value="beagleboard">BeagleBone</option>
            <option value="nvidia">Jetson</option>
          </select>
        </div>

        <div style={{ flex: 1, overflow: 'auto', padding: 8, display: 'grid', gap: 6 }}>
          {filtered.map((b) => (
            <div
              key={b.board_id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: 8,
                border: '1px solid var(--border-hairline)',
                background: 'var(--bg-app-frame)',
                fontSize: 11,
              }}
            >
              <div>
                <div style={{ fontWeight: 600 }}>
                  {b.name}{' '}
                  <span style={{ color: 'var(--text-muted)', fontFamily: 'var(--vd-font-mono)' }}>
                    [{b.outline_mm[0]}x{b.outline_mm[1]} mm · {b.pin_count} pins · {b.firmware_target}]
                  </span>
                </div>
                <div style={{ color: 'var(--text-secondary)' }}>{b.summary}</div>
              </div>
              <button
                type="button"
                className="vd-btn vd-btn-primary"
                onClick={() => void handleImport(b.board_id)}
              >
                Import
              </button>
            </div>
          ))}
        </div>

        {status && (
          <div style={{ padding: '4px 10px', borderTop: '1px solid var(--border-hairline)', fontSize: 11, color: 'var(--signal-pass)' }}>
            {status}
          </div>
        )}
      </div>
    </div>
  );
};
