import React, { useState } from 'react';

export interface SpecialistModalProps {
  open: boolean;
  onClose: () => void;
  daemonBaseUrl?: string;
}

const ModalFrame: React.FC<{ title: string; open: boolean; onClose: () => void; children: React.ReactNode }> = ({
  title,
  open,
  onClose,
  children,
}) => {
  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-label={title}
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
          width: 560,
          maxWidth: '92vw',
          maxHeight: '80vh',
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
            padding: '6px 10px',
            background: 'var(--bg-chrome)',
            borderBottom: '1px solid var(--border-hairline)',
          }}
        >
          <strong style={{ fontSize: 12 }}>{title}</strong>
          <button type="button" className="vd-btn" onClick={onClose}>Close</button>
        </div>
        <div style={{ padding: 10, overflow: 'auto', fontSize: 11 }}>{children}</div>
      </div>
    </div>
  );
};

export const DesignRulesModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Design Rules & Netclass Constraints" {...p}>
    <div>Netclasses: PWR_3A (1.2 mm trace, 0.25 mm clearance), SIGNAL (0.2 mm trace, 0.2 mm clearance).</div>
  </ModalFrame>
);

export const PinmuxMatrixModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="MCU Pinmux & Z3 Conflict Matrix" {...p}>
    <div>Z3 SAT Pinmux solver wired to <code>/stitch/z3/pinmux</code> &amp; <code>/api/v1/cosim/generate</code>.</div>
  </ModalFrame>
);

export const VariantsAvlModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="BOM Variants & Approved Vendor List (AVL)" {...p}>
    <div>Compare EMS Basic/Extended feeder alternates and dual-source MPNs.</div>
  </ModalFrame>
);

export const PartSwapAlignerModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Part Swap & Footprint 3D STEP Aligner" {...p}>
    <div>Align courtyard, pin-1 orientation, and 3D STEP model transform before commit.</div>
  </ModalFrame>
);

export const EcoDiffModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Revision ECO Structural Diff" {...p}>
    <div>Semantic HW-IR netlist, component, and geometry diff via <code>/api/v1/diff/compare</code>.</div>
  </ModalFrame>
);

export const SimSafetyPanel: React.FC<{ daemonBaseUrl?: string }> = ({ daemonBaseUrl = '' }) => {
  const [tab, setTab] = useState<'spice' | 'wcca' | 'safety' | 'bode' | 'pdn'>('spice');
  const [status, setStatus] = useState('Ready');

  const runActive = async () => {
    const endpoint =
      tab === 'spice'
        ? '/api/v1/sim/tran'
        : tab === 'pdn'
          ? '/api/v1/pdn/solve'
          : tab === 'bode'
            ? '/stitch/physics/smps-bode'
            : '/api/v1/ee/audit';
    try {
      const r = await fetch(`${daemonBaseUrl}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      setStatus(`HTTP ${r.status}`);
    } catch {
      setStatus('Offline');
    }
  };

  return (
    <div style={{ padding: 8, background: 'var(--bg-panel)', border: '1px solid var(--border-hairline)', fontSize: 11 }}>
      <div style={{ display: 'flex', gap: 4, marginBottom: 6 }}>
        {([
          ['spice', 'SPICE'],
          ['wcca', 'WCCA'],
          ['safety', 'Power Safety'],
          ['bode', 'Bode'],
          ['pdn', 'PDN'],
        ] as const).map(([id, label]) => (
          <button key={id} type="button" className={`vd-btn ${tab === id ? 'vd-btn-primary' : ''}`} onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
        <button type="button" className="vd-btn" onClick={() => void runActive()}>Run ({status})</button>
      </div>
    </div>
  );
};

export const AutoRouterParetoModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="AutoRouter Pareto & DSE Explorer" {...p}>
    <div>Multi-objective cost, thermal rise, and trace length Pareto candidates via <code>/api/v1/route/auto</code>.</div>
  </ModalFrame>
);

export const WireHarnessEditor: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="System Wire Harness & Connector Pinout Editor" {...p}>
    <div>Board-to-board cable and harness pin mapping synced to HW-IR nets.</div>
  </ModalFrame>
);

export const Gate8SignoffModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Gate 8 Human Cryptographic Signoff" {...p}>
    <div>Fail-closed Gate 8 release authorization (requires human principal + passing G1-G7).</div>
  </ModalFrame>
);

export const BringUpCompanion: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Hardware Bring-Up & Lab Companion" {...p}>
    <div>Smoke-free current-limited PSU ramp checklist, SWD probe, and rail telemetry.</div>
  </ModalFrame>
);

export const StackupCalcWindow: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Layer Stackup & Controlled Impedance Calculator" {...p}>
    <div>4L/6L/8L FR-4 microstrip/stripline Z0 &amp; Zdiff geometry calculator.</div>
  </ModalFrame>
);

export const PreSchematicCompatModal: React.FC<SpecialistModalProps> = (p) => (
  <ModalFrame title="Pre-Schematic Pin & Voltage Compatibility Proof" {...p}>
    <div>Checks I/O voltage domains, pull-ups, and Z3 pinmux feasibility before schematic capture.</div>
  </ModalFrame>
);

export const LabsFutureDisclosure: React.FC = () => (
  <details style={{ padding: 6, border: '1px solid var(--border-hairline)', fontSize: 11, color: 'var(--text-secondary)' }}>
    <summary style={{ cursor: 'pointer' }}>Labs (Future Experimental Modules)</summary>
    <div style={{ marginTop: 4 }}>Silicon IC PDK &amp; multi-board EM field solver previews (non-blocking).</div>
  </details>
);
