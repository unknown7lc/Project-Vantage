import { useState } from 'react';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { PnlDisplay } from '../components/common/PnlDisplay';
import type { Position } from '../types/api';

interface PositionsViewProps {
  positions?: Position[];
  onFlattenAll?: () => void;
}

export function PositionsView({ positions = [], onFlattenAll }: PositionsViewProps) {
  const [flattenArmed, setFlattenArmed] = useState(false);
  const [filter, setFilter] = useState('');

  const handleFlatten = () => {
    if (!flattenArmed) {
      setFlattenArmed(true);
      setTimeout(() => setFlattenArmed(false), 5000);
    } else {
      setFlattenArmed(false);
      onFlattenAll?.();
    }
  };

  const filteredPositions = positions.filter((p) =>
    p.symbol.toLowerCase().includes(filter.toLowerCase()) ||
    p.strategy.toLowerCase().includes(filter.toLowerCase())
  );

  const columns: Column<Position>[] = [
    {
      key: 'symbol',
      header: 'Symbol',
      render: (p) => <strong>{p.symbol}</strong>,
    },
    {
      key: 'side',
      header: 'Side',
      render: (p) => (
        <Badge variant={p.side === 'BUY' ? 'buy' : 'sell'}>
          {p.side}
        </Badge>
      ),
    },
    {
      key: 'quantity',
      header: 'Qty',
      align: 'right',
      render: (p) => <span className="tnum">{p.quantity}</span>,
    },
    {
      key: 'entry_price',
      header: 'Entry (₹)',
      align: 'right',
      render: (p) => <span className="tnum">{p.entry_price}</span>,
    },
    {
      key: 'current_price',
      header: 'LTP (₹)',
      align: 'right',
      render: (p) => <span className="tnum">{p.current_price}</span>,
    },
    {
      key: 'pnl',
      header: 'Unrealised PnL',
      align: 'right',
      render: (p) => (
        <PnlDisplay paise={p.unrealized_pnl_paise} pct={p.unrealized_pnl_pct} />
      ),
    },
    {
      key: 'stop_loss',
      header: 'Stop Loss',
      align: 'right',
      render: (p) => <span className="tnum" style={{ color: 'var(--loss)' }}>{p.stop_loss}</span>,
    },
    {
      key: 'target',
      header: 'Target',
      align: 'right',
      render: (p) => <span className="tnum" style={{ color: 'var(--gain)' }}>{p.target}</span>,
    },
    {
      key: 'strategy',
      header: 'Strategy',
      render: (p) => <Badge variant="strategy">{p.strategy}</Badge>,
    },
    {
      key: 'opened_at',
      header: 'Opened At (IST)',
      align: 'right',
      render: (p) => {
        const d = new Date(p.opened_at);
        return <span className="tnum" style={{ color: 'var(--text-muted)' }}>{d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}</span>;
      },
    },
  ];

  return (
    <div className="v-positions-view">
      <div className="panel">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
            <span className="panel-title">Active Paper Positions</span>
            <input
              type="text"
              placeholder="Filter by symbol or strategy..."
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              style={{
                backgroundColor: 'var(--bg-app)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                padding: '3px 8px',
                fontSize: '11px',
                borderRadius: 'var(--radius-sm)',
                fontFamily: 'var(--font-mono)',
                width: '220px',
              }}
            />
          </div>

          <button
            type="button"
            onClick={handleFlatten}
            style={{
              backgroundColor: flattenArmed ? 'var(--loss)' : 'transparent',
              color: flattenArmed ? '#fff' : 'var(--loss)',
              border: '1px solid var(--loss-border)',
              padding: '4px 10px',
              fontSize: '11px',
              fontWeight: 700,
              fontFamily: 'var(--font-mono)',
              borderRadius: 'var(--radius-xs)',
              cursor: 'pointer',
              letterSpacing: '0.04em',
            }}
          >
            {flattenArmed ? 'CONFIRM FLATTEN ALL?' : 'FLATTEN ALL POSITIONS'}
          </button>
        </div>

        <div className="panel-body" style={{ padding: 0 }}>
          <DenseTable
            columns={columns}
            data={filteredPositions}
            rowKey={(p) => p.id}
            emptyMessage="No matching positions found."
          />
        </div>
      </div>
    </div>
  );
}

