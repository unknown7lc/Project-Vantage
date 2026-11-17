import { formatPnl } from '../../utils/format';

interface PnlDisplayProps {
  paise: number;
  pct?: number;
  showPct?: boolean;
  className?: string;
}

export function PnlDisplay({ paise, pct, showPct = true, className = '' }: PnlDisplayProps) {
  const pnl = formatPnl(paise, pct ?? 0);
  const displayPct = showPct && pct !== undefined;

  return (
    <span
      className={`tnum ${pnl.className} ${className}`}
      style={{
        display: 'inline-flex',
        flexWrap: 'wrap',
        alignItems: 'baseline',
        gap: '0 4px',
        maxWidth: '100%',
      }}
    >
      <span style={{ whiteSpace: 'nowrap' }}>
        <span aria-hidden="true" style={{ marginRight: '3px' }}>{pnl.arrow}</span>
        {pnl.sign}₹{(Math.abs(paise) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
      </span>
      {displayPct && (
        <span style={{ whiteSpace: 'nowrap', opacity: 0.85, fontSize: '0.88em' }}>
          ({pnl.sign}{Math.abs(pct).toFixed(2)}%)
        </span>
      )}
    </span>
  );
}

