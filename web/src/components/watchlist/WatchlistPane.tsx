import { useState, useMemo } from 'react';
import { Icon } from '../common/Icon';
import { mockUniverse } from '../../mocks/fixtures';
import { isMockApiMode } from '../../utils/operatorAuth';
import type {
  DecisionJournalEntry,
  EarningsEvent,
  Position,
  UniverseSymbol,
} from '../../types/api';
import './WatchlistPane.css';

export interface WatchlistSymbol {
  symbol: string;
  name: string;
  sector: string;
  ltp: number | null;
  changePct: number | null;
  positionQty?: number;
  rMultiple?: number;
  signalTag?: 'BREAKOUT' | 'MEAN_REV' | 'BLACKOUT';
}

const MOCK_SIGNAL_TAGS: Record<string, 'BREAKOUT' | 'MEAN_REV' | 'BLACKOUT'> = {
  TCS: 'BREAKOUT',
  BAJFINANCE: 'BREAKOUT',
  TMPV: 'BLACKOUT',
};

type WatchlistFilter = 'ALL' | 'LONGS' | 'SIGNALS' | 'BLACKOUT';

interface WatchlistPaneProps {
  selectedSymbol: string;
  onSelectSymbol: (symbol: string) => void;
  universe?: UniverseSymbol[];
  positions?: Position[];
  decisions?: DecisionJournalEntry[];
  earnings?: EarningsEvent[];
  isOpen?: boolean;
  onToggle?: () => void;
}

export function WatchlistPane({
  selectedSymbol,
  onSelectSymbol,
  universe,
  positions,
  decisions,
  earnings,
  isOpen = true,
  onToggle,
}: WatchlistPaneProps) {
  const [filter, setFilter] = useState<WatchlistFilter>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const isMock = isMockApiMode();

  const symbols = useMemo<WatchlistSymbol[]>(() => {
    const bySymbol = new Map<string, WatchlistSymbol>();

    // Seed canonical 50 constituents (strip prices/changes in live mode until API responds)
    for (const item of mockUniverse) {
      const parsedLtp = item.ltp !== null ? parseFloat(item.ltp) : NaN;
      bySymbol.set(item.symbol, {
        symbol: item.symbol,
        name: item.name,
        sector: item.sector,
        ltp: isMock && Number.isFinite(parsedLtp) ? parsedLtp : null,
        changePct: isMock ? item.change_pct : null,
      });
    }

    // Merge live/latest universe marks from GET /api/v1/universe (handles index changes too)
    if (universe && universe.length > 0) {
      for (const u of universe) {
        const parsedLtp = u.ltp !== null ? parseFloat(u.ltp) : NaN;
        const nextLtp = Number.isFinite(parsedLtp) ? parsedLtp : null;
        const existing = bySymbol.get(u.symbol);
        bySymbol.set(u.symbol, {
          symbol: u.symbol,
          name: u.name || existing?.name || u.symbol,
          sector: u.sector || existing?.sector || 'Diversified',
          ltp: !isMock ? nextLtp : (nextLtp ?? existing?.ltp ?? null),
          changePct: !isMock ? (u.change_pct ?? null) : (u.change_pct ?? existing?.changePct ?? null),
        });
      }
    }

    const activeBlackouts = new Set(
      (earnings ?? []).filter((e) => e.blackout_active).map((e) => e.symbol)
    );
    const entryDecisions = new Map<string, 'BREAKOUT' | 'MEAN_REV'>();
    for (const d of decisions ?? []) {
      if (d.action === 'ENTER_LONG' && !entryDecisions.has(d.symbol)) {
        entryDecisions.set(
          d.symbol,
          d.strategy.toLowerCase().includes('mean') ? 'MEAN_REV' : 'BREAKOUT'
        );
      }
    }

    const posBySymbol = new Map<string, Position>();
    for (const p of positions ?? []) {
      if (!posBySymbol.has(p.symbol)) {
        posBySymbol.set(p.symbol, p);
      }
    }

    const merged: WatchlistSymbol[] = Array.from(bySymbol.values()).map((s) => {
      const livePos = posBySymbol.get(s.symbol);
      let ltp = s.ltp;
      let positionQty: number | undefined;
      let rMultiple: number | undefined;

      if (livePos) {
        const entry = parseFloat(livePos.entry_price);
        const current = parseFloat(livePos.current_price);
        const stop = livePos.stop_loss ? parseFloat(livePos.stop_loss) : 0;
        const risk = Math.abs(entry - stop);
        if (stop > 0 && risk > 0 && Number.isFinite(current) && Number.isFinite(entry)) {
          const pnl = livePos.side === 'BUY' ? current - entry : entry - current;
          rMultiple = parseFloat((pnl / risk).toFixed(2));
        }
        positionQty = livePos.quantity;
        if (Number.isFinite(current) && current > 0) {
          ltp = current;
        }
      }

      let signalTag: WatchlistSymbol['signalTag'];
      if (activeBlackouts.has(s.symbol)) {
        signalTag = 'BLACKOUT';
      } else if (entryDecisions.has(s.symbol)) {
        signalTag = entryDecisions.get(s.symbol);
      } else if (isMock) {
        signalTag = MOCK_SIGNAL_TAGS[s.symbol];
      }

      return {
        ...s,
        ltp,
        positionQty,
        rMultiple,
        signalTag,
      };
    });

    // Pin active open positions to the top, then sort alphabetically by symbol
    merged.sort((a, b) => {
      const aHasPos = (a.positionQty ?? 0) > 0;
      const bHasPos = (b.positionQty ?? 0) > 0;
      if (aHasPos !== bHasPos) return aHasPos ? -1 : 1;
      return a.symbol.localeCompare(b.symbol);
    });

    return merged;
  }, [universe, positions, decisions, earnings, isMock]);

  const filteredSymbols = useMemo(() => {
    return symbols.filter((item) => {
      if (filter === 'LONGS' && (!item.positionQty || item.positionQty <= 0)) return false;
      if (filter === 'SIGNALS' && item.signalTag !== 'BREAKOUT' && item.signalTag !== 'MEAN_REV') return false;
      if (filter === 'BLACKOUT' && item.signalTag !== 'BLACKOUT') return false;

      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        return (
          item.symbol.toLowerCase().includes(q) ||
          item.name.toLowerCase().includes(q) ||
          item.sector.toLowerCase().includes(q)
        );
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
        <span className="watchlist-toggle-docked__text font-mono">WATCHLIST ({symbols.length})</span>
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
          <span className="v-watchlist__count tnum font-mono">{symbols.length} PAIRS</span>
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
          placeholder="Filter ticker or sector... (e.g. INFY)"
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
          const chg = item.changePct;
          const chgClass = chg === null ? 'text-muted' : chg >= 0 ? 'text-gain' : 'text-loss';
          const chgLabel =
            chg === null ? '—' : chg >= 0 ? `+${chg.toFixed(2)}%` : `${chg.toFixed(2)}%`;

          return (
            <div
              key={item.symbol}
              className={`v-watchlist__row ${isSelected ? 'is-selected' : ''}`}
              onClick={() => onSelectSymbol(item.symbol)}
              role="button"
              tabIndex={0}
              title={`Click to analyze ${item.symbol} (${item.name}) in Charts tab`}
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
                  {item.signalTag === 'MEAN_REV' && (
                    <span className="v-watchlist__tag v-watchlist__tag--mean-rev">MEAN REV</span>
                  )}
                  {item.signalTag === 'BLACKOUT' && (
                    <span className="v-watchlist__tag v-watchlist__tag--blackout">BLACKOUT</span>
                  )}
                </div>

                <div className="v-watchlist__price-box">
                  <span className="v-watchlist__ltp tnum font-mono">
                    {item.ltp !== null
                      ? `₹${item.ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                      : '—'}
                  </span>
                </div>
              </div>

              <div className="v-watchlist__row-sub">
                <div className="v-watchlist__name-box">
                  {item.positionQty ? (
                    <span className="v-watchlist__pos-pill font-mono tnum">
                      POS: {item.positionQty} (
                      {item.rMultiple !== undefined
                        ? `${item.rMultiple >= 0 ? '+' : ''}${item.rMultiple}R`
                        : 'OPEN'}
                      )
                    </span>
                  ) : (
                    <span className="v-watchlist__sector">{item.sector}</span>
                  )}
                </div>

                <div className={`v-watchlist__chg tnum font-mono ${chgClass}`}>
                  {chgLabel}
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
