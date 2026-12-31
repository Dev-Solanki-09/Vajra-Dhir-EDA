import React, { useState } from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';

export interface BomOption {
  mpn: string;
  unitPriceUsd: number;
  inStockQty: number;
  lifecycle: string;
}

export interface BomTradeoffPickerProps {
  currency?: 'INR' | 'USD' | 'EUR';
  options?: BomOption[];
}

const FX: Record<'INR' | 'USD' | 'EUR', { sym: string; rate: number }> = {
  USD: { sym: '$', rate: 1 },
  INR: { sym: '₹', rate: 84 },
  EUR: { sym: '€', rate: 0.92 },
};

/**
 * BomTradeoffPickerApp (ui://vajra/bom-tradeoff-picker)
 * Compares alternate MPNs across stock depth, lifecycle, and currency.
 */
export const BomTradeoffPickerApp: React.FC<BomTradeoffPickerProps> = ({
  currency = 'USD',
  options = [
    { mpn: 'TPS54302DDCR', unitPriceUsd: 0.89, inStockQty: 14200, lifecycle: 'Active' },
    { mpn: 'MP1584EN-LF-Z', unitPriceUsd: 0.62, inStockQty: 3100, lifecycle: 'Active' },
    { mpn: 'LM2596S-3.3', unitPriceUsd: 1.15, inStockQty: 820, lifecycle: 'NRND' },
  ],
}) => {
  useApp({ appInfo: { name: 'bom-tradeoff-picker', version: '2.0.0' }, capabilities: {} });
  const [selected, setSelected] = useState(options[0]?.mpn ?? '');
  const fx = FX[currency];

  return (
    <div data-testid="app-bom-tradeoff-picker" style={{ height: '100%', background: '#0b0c10', color: '#e2e8f0', padding: 14 }}>
      <h3 style={{ margin: '0 0 8px', color: '#38bdf8' }}>BOM Tradeoff Picker ({currency})</h3>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {options.map((opt) => (
          <div
            key={opt.mpn}
            onClick={() => setSelected(opt.mpn)}
            style={{
              padding: 8,
              borderRadius: 6,
              border: selected === opt.mpn ? '1px solid #38bdf8' : '1px solid #1f2430',
              background: selected === opt.mpn ? '#141b29' : '#11141c',
              cursor: 'pointer',
              display: 'flex',
              justifyContent: 'space-between',
              fontFamily: 'monospace',
              fontSize: 12,
            }}
          >
            <span>{opt.mpn}</span>
            <span>{fx.sym}{(opt.unitPriceUsd * fx.rate).toFixed(2)}</span>
            <span>{opt.inStockQty} pcs</span>
            <span style={{ color: opt.lifecycle === 'Active' ? '#22c55e' : '#f59e0b' }}>{opt.lifecycle}</span>
          </div>
        ))}
      </div>
    </div>
  );
};
