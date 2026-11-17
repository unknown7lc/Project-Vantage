import { useState, useMemo } from 'react';
import { Icon } from '../common/Icon';
import type { Position } from '../../types/api';
import './WatchlistPane.css';

export interface WatchlistSymbol {
  symbol: string;
  name: string;
  sector: string;
  ltp: number;
  changePct: number;
  positionQty?: number;
  rMultiple?: number;
  signalTag?: 'BREAKOUT' | 'MEAN_REV' | 'BLACKOUT';
}

const DEFAULT_NIFTY_SYMBOLS: WatchlistSymbol[] = [
  { symbol: 'RELIANCE', name: 'Reliance Industries', sector: 'Energy', ltp: 2918.40, changePct: 1.42, positionQty: 25, rMultiple: 1.82 },
  { symbol: 'INFY', name: 'Infosys Ltd', sector: 'IT', ltp: 1842.20, changePct: 0.85, positionQty: 40, rMultiple: 0.94 },
  { symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', sector: 'Financials', ltp: 1685.00, changePct: -0.32, positionQty: 30, rMultiple: 0.42 },
  { symbol: 'TCS', name: 'Tata Consultancy Services', sector: 'IT', ltp: 4120.00, changePct: 1.95, signalTag: 'BREAKOUT' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', sector: 'Financials', ltp: 1248.50, changePct: 0.12 },
  { symbol: 'LT', name: 'Larsen & Toubro', sector: 'Industrials', ltp: 3560.10, changePct: -0.48 },
  { symbol: 'TATAMOTORS', name: 'Tata Motors Ltd', sector: 'Auto', ltp: 892.40, changePct: 0.60, signalTag: 'BLACKOUT' },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel', sector: 'Telecom', ltp: 1540.30, changePct: 1.15 },
  { symbol: 'SBIN', name: 'State Bank of India', sector: 'Financials', ltp: 812.90, changePct: -0.22 },
  { symbol: 'ITC', name: 'ITC Ltd', sector: 'FMCG', ltp: 492.10, changePct: 0.35 },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank', sector: 'Financials', ltp: 1778.00, changePct: -0.15 },
  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever', sector: 'FMCG', ltp: 2480.00, changePct: 0.28 },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance', sector: 'Financials', ltp: 6920.00, changePct: 1.62, signalTag: 'BREAKOUT' },
  { symbol: 'MARUTI', name: 'Maruti Suzuki', sector: 'Auto', ltp: 11250.00, changePct: -0.65 },
  { symbol: 'SUNPHARMA', name: 'Sun Pharma', sector: 'Healthcare', ltp: 1785.40, changePct: 0.72 },
  { symbol: 'AXISBANK', name: 'Axis Bank Ltd', sector: 'Financials', ltp: 1165.20, changePct: 0.44 },
  { symbol: 'TITAN', name: 'Titan Company', sector: 'Consumer', ltp: 3410.00, changePct: -0.18 },
  { symbol: 'ULTRACEMCO', name: 'UltraTech Cement', sector: 'Materials', ltp: 10840.00, changePct: 0.52 },
  { symbol: 'WIPRO', name: 'Wipro Ltd', sector: 'IT', ltp: 545.20, changePct: -0.90 },
  { symbol: 'POWERGRID', name: 'Power Grid Corp', sector: 'Utilities', ltp: 318.50, changePct: 0.40 },
  { symbol: 'NTPC', name: 'NTPC Ltd', sector: 'Utilities', ltp: 382.10, changePct: 0.88 },
  { symbol: 'ONGC', name: 'Oil & Natural Gas Corp', sector: 'Energy', ltp: 254.30, changePct: 1.05 },
  { symbol: 'ADANIENT', name: 'Adani Enterprises', sector: 'Metals & Mining', ltp: 2840.00, changePct: -1.20 },
  { symbol: 'ADANIPORTS', name: 'Adani Ports & SEZ', sector: 'Infrastructure', ltp: 1320.50, changePct: 0.15 },
  { symbol: 'ASIANPAINT', name: 'Asian Paints', sector: 'Consumer', ltp: 2680.00, changePct: -0.75 },
  { symbol: 'COALINDIA', name: 'Coal India Ltd', sector: 'Mining', ltp: 422.30, changePct: 0.30 },
  { symbol: 'BAJAJFINSV', name: 'Bajaj Finserv', sector: 'Financials', ltp: 1640.20, changePct: 0.95 },
  { symbol: 'JSWSTEEL', name: 'JSW Steel Ltd', sector: 'Metals', ltp: 945.00, changePct: 1.35 },
  { symbol: 'TATASTEEL', name: 'Tata Steel Ltd', sector: 'Metals', ltp: 148.60, changePct: 0.82 },
  { symbol: 'HCLTECH', name: 'HCL Technologies', sector: 'IT', ltp: 1780.00, changePct: 0.50 },
];

type WatchlistFilter = 'ALL' | 'LONGS' | 'SIGNALS' | 'BLACKOUT';

interface WatchlistPaneProps {
  selectedSymbol: string;
  onSelectSymbol: (symbol: string) => void;
  positions?: Position[];
  isOpen?: boolean;
  onToggle?: () => void;
}

export function WatchlistPane({
  selectedSymbol,
  onSelectSymbol,
  positions,
  isOpen = true,
  onToggle,
}: WatchlistPaneProps) {
  const [filter, setFilter] = useState<WatchlistFilter>('ALL');
  const [searchQuery, setSearchQuery] = useState('');

  const symbols = useMemo(() => {
    return DEFAULT_NIFTY_SYMBOLS.map((s) => {
      const livePos = positions?.find((p) => p.symbol === s.symbol);
      if (livePos) {
        let rMult: number | undefined;
        const entry = parseFloat(livePos.entry_price);
        const current = parseFloat(livePos.current_price);
        const stop = livePos.stop_loss ? parseFloat(livePos.stop_loss) : 0;
        const risk = Math.abs(entry - stop);
        if (stop > 0 && risk > 0) {
          const pnl = livePos.side === 'BUY' ? (current - entry) : (entry - current);
          rMult = parseFloat((pnl / risk).toFixed(2));
        }
        return {
          ...s,
          positionQty: livePos.quantity,
          rMultiple: rMult,
          ltp: parseFloat(livePos.current_price) || s.ltp,
        };
      }
      return {
        ...s,
        positionQty: undefined,
        rMultiple: undefined,
      };
    });
  }, [positions]);

  const filteredSymbols = useMemo(() => {
    return symbols.filter((item) => {
      // Filter tab check
      if (filter === 'LONGS' && (!item.positionQty || item.positionQty <= 0)) return false;
      if (filter === 'SIGNALS' && item.signalTag !== 'BREAKOUT' && item.signalTag !== 'MEAN_REV') return false;
      if (filter === 'BLACKOUT' && item.signalTag !== 'BLACKOUT') return false;

      // Search check
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        return item.symbol.toLowerCase().includes(q) || item.name.toLowerCase().includes(q);
      }
      return true;
    });
  }, [symbols, filter, searchQuery]);

  const longsCount = symbols.filter((s) => (s.positionQty ?? 0) > 0).length;
  const signalsCount = symbols.filter((s) => s.signalTag === 'BREAKOUT' || s.signalTag === 'MEAN_REV').length;
  const blackoutCount = symbols.filter((s) => s.signalTag === 'BLACKOUT').length;

  if (!isOpen) {
    return (
      <button
        type="button"
        className="watchlist-toggle-docked"
        onClick={onToggle}
        title="Open NIFTY 50 Universe Watchlist"
      >
        <Icon name="chevron-down" size={12} style={{ transform: 'rotate(-90deg)' }} />
        <span className="watchlist-toggle-docked__text font-mono">WATCHLIST ({DEFAULT_NIFTY_SYMBOLS.length})</span>
      </button>
    );
  }

  return (
    <aside className="v-watchlist" aria-label="NIFTY 50 Universe Watchlist">
      {/* Header Toolbar */}
      <div className="v-watchlist__header">
        <div className="v-watchlist__title">
          <Icon name="pulse" size={13} className="text-accent" />
          <span className="font-mono font-bold">NIFTY 50 UNIVERSE</span>
        </div>
        <div className="v-watchlist__meta">
          <span className="v-watchlist__count tnum font-mono">{DEFAULT_NIFTY_SYMBOLS.length} PAIRS</span>
          {onToggle && (
            <button
              type="button"
              className="v-watchlist__close-btn"
              onClick={onToggle}
              title="Collapse Watchlist"
            >
              <Icon name="cross" size={12} />
            </button>
          )}
        </div>
      </div>

      {/* Quick Search Bar */}
      <div className="v-watchlist__search">
        <Icon name="search" size={11} className="v-watchlist__search-icon" />
        <input
          type="text"
          className="v-watchlist__search-input font-mono"
          placeholder="Filter ticker... (e.g. INFY)"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
        />
        {searchQuery && (
          <button
            type="button"
            className="v-watchlist__clear-btn"
            onClick={() => setSearchQuery('')}
          >
            &times;
          </button>
        )}
      </div>

      {/* Filter Category Chips */}
      <div className="v-watchlist__filters font-mono">
        <button
          type="button"
          className={`v-watchlist__filter-chip ${filter === 'ALL' ? 'is-active' : ''}`}
          onClick={() => setFilter('ALL')}
        >
          ALL
        </button>
        <button
          type="button"
          className={`v-watchlist__filter-chip ${filter === 'LONGS' ? 'is-active' : ''}`}
          onClick={() => setFilter('LONGS')}
        >
          LONGS ({longsCount})
        </button>
        <button
          type="button"
          className={`v-watchlist__filter-chip ${filter === 'SIGNALS' ? 'is-active' : ''}`}
          onClick={() => setFilter('SIGNALS')}
        >
          SIGNALS ({signalsCount})
        </button>
        <button
          type="button"
          className={`v-watchlist__filter-chip ${filter === 'BLACKOUT' ? 'is-active' : ''}`}
          onClick={() => setFilter('BLACKOUT')}
        >
          BLACKOUT ({blackoutCount})
        </button>
      </div>

      {/* Symbol Rows Table */}
      <div className="v-watchlist__list">
        {filteredSymbols.map((item) => {
          const isSelected = selectedSymbol === item.symbol;
          const isGain = item.changePct >= 0;

          return (
            <div
              key={item.symbol}
              className={`v-watchlist__row ${isSelected ? 'is-selected' : ''}`}
              onClick={() => onSelectSymbol(item.symbol)}
              role="button"
              tabIndex={0}
              title={`Click to analyze ${item.symbol} in Charts tab`}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  onSelectSymbol(item.symbol);
                }
              }}
            >
              <div className="v-watchlist__row-main">
                <div className="v-watchlist__sym-box">
                  <span className="v-watchlist__sym font-mono">{item.symbol}</span>
                  <span className="v-watchlist__chart-hint" title="Open chart in Charts tab">
                    <Icon name="trending-up" size={11} />
                  </span>
                  {item.signalTag === 'BREAKOUT' && (
                    <span className="v-watchlist__tag v-watchlist__tag--breakout">BREAKOUT</span>
                  )}
                  {item.signalTag === 'BLACKOUT' && (
                    <span className="v-watchlist__tag v-watchlist__tag--blackout">BLACKOUT</span>
                  )}
                </div>

                <div className="v-watchlist__price-box">
                  <span className="v-watchlist__ltp tnum font-mono">
                    ₹{item.ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </span>
                </div>
              </div>

              <div className="v-watchlist__row-sub">
                <div className="v-watchlist__name-box">
                  {item.positionQty ? (
                    <span className="v-watchlist__pos-pill font-mono tnum">
                      POS: {item.positionQty} ({item.rMultiple ? `+${item.rMultiple}R` : 'OPEN'})
                    </span>
                  ) : (
                    <span className="v-watchlist__sector">{item.sector}</span>
                  )}
                </div>

                <div className={`v-watchlist__chg tnum font-mono ${isGain ? 'text-gain' : 'text-loss'}`}>
                  {isGain ? `+${item.changePct.toFixed(2)}%` : `${item.changePct.toFixed(2)}%`}
                </div>
              </div>
            </div>
          );
        })}

        {filteredSymbols.length === 0 && (
          <div className="v-watchlist__empty font-mono">
            No symbols match &quot;{searchQuery}&quot;
          </div>
        )}
      </div>
    </aside>
  );
}

