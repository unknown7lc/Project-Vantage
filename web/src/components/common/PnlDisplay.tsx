import { useEffect, useRef, useState } from 'react';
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
  const prevPaiseRef = useRef(paise);
  const [flashing, setFlashing] = useState(false);

  useEffect(() => {
    if (prevPaiseRef.current !== paise) {
      prevPaiseRef.current = paise;
      const raf = requestAnimationFrame(() => setFlashing(true));
      const timer = setTimeout(() => setFlashing(false), 950);
      return () => {
        cancelAnimationFrame(raf);
        clearTimeout(timer);
      };
    }
  }, [paise]);

  return (
    <span
      className={`tnum ${pnl.className} ${flashing ? 'v-pnl-flash' : ''} ${className}`}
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

