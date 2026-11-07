import { formatPnl } from '../../utils/format';

interface PnlDisplayProps {
  paise: number;
  pct: number;
  showPct?: boolean;
  className?: string;
}

export function PnlDisplay({ paise, pct, showPct = true, className = '' }: PnlDisplayProps) {
  const pnl = formatPnl(paise, pct);

  return (
    <span className={`tnum ${pnl.className} ${className}`}>
      <span aria-hidden="true" style={{ marginRight: '3px' }}>{pnl.arrow}</span>
      {pnl.sign}₹{(Math.abs(paise) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
      {showPct && (
        <span style={{ opacity: 0.85, marginLeft: '4px', fontSize: '0.9em' }}>
          ({pnl.sign}{Math.abs(pct).toFixed(2)}%)
        </span>
      )}
    </span>
  );
}

