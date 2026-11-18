import { useState } from 'react';
import type { EarningsEvent, EarningsStatus } from '../types/api';
import { isMockApiMode } from '../utils/operatorAuth';
import { mockEarnings } from '../mocks/fixtures';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { Icon } from '../components/common/Icon';
import './EarningsView.css';

interface EarningsViewProps {
  earnings?: EarningsEvent[];
  onUpdateEarnings?: (earnings: EarningsEvent[]) => void;
  canMutate?: () => boolean;
}

type ViewMode = 'calendar' | 'history';
type StatusFilter = 'ALL' | EarningsStatus;

export function EarningsView({ earnings, onUpdateEarnings, canMutate }: EarningsViewProps) {
  const isMock = isMockApiMode();
  const [localItems, setLocalItems] = useState<EarningsEvent[] | null>(null);
  const items = earnings ?? localItems ?? (isMock ? mockEarnings : []);
  const [activeView, setActiveView] = useState<ViewMode>('calendar');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('ALL');
  const [symbolFilter, setSymbolFilter] = useState<string>('ALL');
  const [search, setSearch] = useState<string>('');
  const [activeModalEvent, setActiveModalEvent] = useState<EarningsEvent | null>(null);
  const [copied, setCopied] = useState<boolean>(false);
  const [toast, setToast] = useState<string | null>(null);

  const updateList = (newItems: EarningsEvent[]) => {
    if (canMutate && !canMutate()) return;
    setLocalItems(newItems);
    onUpdateEarnings?.(newItems);
  };

  // KPIs
  const activeBlackoutEvents = items.filter((e) => e.blackout_active);
  const activeBlackoutsCount = activeBlackoutEvents.length;
  const blackoutSymbols = activeBlackoutEvents.map((e) => e.symbol);

  const upcomingEvents = items.filter((e) => e.status === 'UPCOMING' || e.status === 'BLACKOUT_ACTIVE');
  const announcedEvents = items.filter((e) => e.status === 'ANNOUNCED');

  const announcedWithSurprise = announcedEvents.filter((e) => e.surprise_pct !== null && e.surprise_pct !== undefined);
  const avgSurprise = announcedWithSurprise.length > 0
    ? announcedWithSurprise.reduce((sum, e) => sum + (e.surprise_pct ?? 0), 0) / announcedWithSurprise.length
    : 0;

  const positiveReactions = announcedEvents.filter((e) => (e.post_earnings_move_pct ?? 0) > 0).length;

  const handleCopyReport = () => {
    if (!activeModalEvent || !activeModalEvent.llm_summary) return;
    navigator.clipboard.writeText(
      `[Project Vantage Earnings Report] ${activeModalEvent.symbol} (${activeModalEvent.fiscal_quarter})\nConsensus EPS: ₹${activeModalEvent.consensus_eps ?? 'N/A'} | Actual EPS: ₹${activeModalEvent.actual_eps ?? 'N/A'} (Surprise: ${activeModalEvent.surprise_pct ? (activeModalEvent.surprise_pct > 0 ? `+${activeModalEvent.surprise_pct}%` : `${activeModalEvent.surprise_pct}%`) : 'N/A'})\nPost-Results Move: ${activeModalEvent.post_earnings_move_pct ? (activeModalEvent.post_earnings_move_pct > 0 ? `+${activeModalEvent.post_earnings_move_pct}%` : `${activeModalEvent.post_earnings_move_pct}%`) : 'N/A'}\n\nKey Drivers & LLM Extraction:\n${activeModalEvent.llm_summary}`
    );
    setCopied(true);
    setTimeout(() => setCopied(false), 3000);
  };

  // Simulate announcement of a blackout stock
  const handleSimulateAnnouncement = (eventId: string) => {
    const target = items.find((e) => e.id === eventId);
    if (!target) return;

    const actualEps = Number(((target.consensus_eps ?? 35) * 1.08).toFixed(2));
    const surprise = Number((((actualEps - (target.consensus_eps ?? 35)) / (target.consensus_eps ?? 35)) * 100).toFixed(2));
    const move = Number((surprise * 0.28).toFixed(2));

    const updated = items.map((e) =>
      e.id === eventId
        ? {
            ...e,
            status: 'ANNOUNCED' as const,
            blackout_active: false,
            actual_eps: actualEps,
            surprise_pct: surprise,
            post_earnings_move_pct: move,
            llm_summary: `Results announced for ${e.symbol}. Quarterly operating revenue grew 11.4% YoY; net margins expanded 80 bps beating consensus estimates. Gate RC-09 blackout lifted.`,
          }
        : e
    );

    updateList(updated);
    setToast(`SIMULATED: ${target.symbol} announced earnings (Surprise: +${surprise}%). Gate RC-09 blackout lifted!`);
    setTimeout(() => setToast(null), 5000);
  };

  // Filter items
  const q = search.toLowerCase();
  const uniqueSymbols = Array.from(new Set(items.map((e) => e.symbol))).sort();

  const filteredItems = items.filter((item) => {
    // If viewing calendar, exclude announced unless explicitly searched
    const matchesView = activeView === 'calendar' ? item.status !== 'ANNOUNCED' : item.status === 'ANNOUNCED';
    const matchesStatus = statusFilter === 'ALL' || item.status === statusFilter;
    const matchesSymbol = symbolFilter === 'ALL' || item.symbol.toUpperCase() === symbolFilter.toUpperCase();
    const matchesQuery =
      item.symbol.toLowerCase().includes(q) ||
      item.company_name.toLowerCase().includes(q) ||
      item.fiscal_quarter.toLowerCase().includes(q) ||
      (item.llm_summary && item.llm_summary.toLowerCase().includes(q));

    return matchesView && matchesStatus && matchesSymbol && matchesQuery;
  });

  // Calculate days remaining to announcement
  const getDaysRemainingText = (dateStr: string, isBlackout: boolean) => {
    const today = new Date('2026-11-07');
    const annDate = new Date(dateStr);
    const diffDays = Math.ceil((annDate.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));

    if (diffDays <= 0 || isBlackout) {
      return <span className="v-days-badge is-tomorrow">TOMORROW (T-1)</span>;
    }
    if (diffDays === 1) {
      return <span className="v-days-badge is-tomorrow">IN 1 DAY (T-1)</span>;
    }
    if (diffDays <= 3) {
      return <span className="v-days-badge is-soon">IN {diffDays} DAYS</span>;
    }
    return <span className="v-days-badge is-future">IN {diffDays} DAYS</span>;
  };

  // Columns for Upcoming Calendar & Blackouts
  const calendarColumns: Column<EarningsEvent>[] = [
    {
      key: 'symbol',
      header: 'Symbol',
      width: '130px',
      render: (r) => (
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <strong className="tnum">{r.symbol}</strong>
            <span style={{ fontSize: '9px', color: 'var(--text-muted)', border: '1px solid var(--border-subtle)', padding: '1px 3px' }}>
              NSE
            </span>
          </div>
          <div style={{ fontSize: '10px', color: 'var(--text-muted)', marginTop: '2px' }}>
            {r.company_name}
          </div>
        </div>
      ),
    },
    {
      key: 'announcement_date',
      header: 'Announcement Date',
      render: (r) => <span className="tnum">{r.announcement_date}</span>,
    },
    {
      key: 'fiscal_quarter',
      header: 'Quarter',
      render: (r) => <Badge variant="neutral">{r.fiscal_quarter}</Badge>,
    },
    {
      key: 'countdown',
      header: 'Schedule',
      render: (r) => getDaysRemainingText(r.announcement_date, r.blackout_active),
    },
    {
      key: 'blackout_status',
      header: 'Gate RC-09 Blackout',
      align: 'center',
      render: (r) =>
        r.blackout_active ? (
          <span className="v-blackout-badge-active flex items-center gap-1">
            <Icon name="lock" size={10} />
            <span>BLACKOUT ACTIVE</span>
          </span>
        ) : (
          <span className="v-blackout-badge-clear flex items-center gap-1">
            <Icon name="check" size={10} />
            <span>CLEAR (TRADING ALLOWED)</span>
          </span>
        ),
    },
    {
      key: 'consensus_eps',
      header: 'Consensus EPS',
      align: 'right',
      render: (r) => (
        <span className="tnum" style={{ fontWeight: 600 }}>
          {r.consensus_eps !== null && r.consensus_eps !== undefined ? `₹${r.consensus_eps.toFixed(2)}` : '—'}
        </span>
      ),
    },
    {
      key: 'blackout_window',
      header: 'Enforced Blackout Window',
      render: (r) => (
        <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
          {r.blackout_start ? `${r.blackout_start.slice(0, 10)} → ${r.blackout_end ? r.blackout_end.slice(0, 10) : ''}` : 'T-1 before results'}
        </span>
      ),
    },
    ...(isMock
      ? [
          {
            key: 'action',
            header: 'Simulate',
            align: 'center' as const,
            render: (r: EarningsEvent) =>
              r.blackout_active ? (
                <button
                  type="button"
                  className="v-btn-inspect-earnings"
                  onClick={() => handleSimulateAnnouncement(r.id)}
                  title="Simulate results announcement and lift Gate RC-09 blackout"
                >
                  ANNOUNCE &amp; LIFT →
                </button>
              ) : (
                <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>Scheduled</span>
              ),
          },
        ]
      : []),
  ];

  // Columns for Reported Earnings & History
  const historyColumns: Column<EarningsEvent>[] = [
    {
      key: 'symbol',
      header: 'Symbol',
      width: '130px',
      render: (r) => (
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
            <strong className="tnum">{r.symbol}</strong>
            <span style={{ fontSize: '9px', color: 'var(--text-muted)', border: '1px solid var(--border-subtle)', padding: '1px 3px' }}>
              NSE
            </span>
          </div>
          <div style={{ fontSize: '10px', color: 'var(--text-muted)', marginTop: '2px' }}>
            {r.company_name}
          </div>
        </div>
      ),
    },
    {
      key: 'fiscal_quarter',
      header: 'Quarter & Date',
      render: (r) => (
        <div>
          <Badge variant="neutral">{r.fiscal_quarter}</Badge>
          <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-muted)', marginLeft: '6px' }}>
            {r.announcement_date}
          </span>
        </div>
      ),
    },
    {
      key: 'consensus_eps',
      header: 'Consensus',
      align: 'right',
      render: (r) => <span className="tnum">₹{r.consensus_eps?.toFixed(2) ?? '—'}</span>,
    },
    {
      key: 'actual_eps',
      header: 'Actual EPS',
      align: 'right',
      render: (r) => <strong className="tnum">₹{r.actual_eps?.toFixed(2) ?? '—'}</strong>,
    },
    {
      key: 'surprise',
      header: 'EPS Surprise',
      align: 'right',
      render: (r) => {
        if (r.surprise_pct === null || r.surprise_pct === undefined) return <span className="tnum">—</span>;
        const isBeat = r.surprise_pct >= 0;
        return (
          <span className={`v-surprise-badge ${isBeat ? 'beat' : 'miss'} tnum`}>
            {isBeat ? `+${r.surprise_pct.toFixed(1)}% (BEAT)` : `${r.surprise_pct.toFixed(1)}% (MISS)`}
          </span>
        );
      },
    },
    {
      key: 'post_move',
      header: '1D Stock Move',
      align: 'right',
      render: (r) => {
        if (r.post_earnings_move_pct === null || r.post_earnings_move_pct === undefined) return <span className="tnum">—</span>;
        const isUp = r.post_earnings_move_pct >= 0;
        return (
          <span className="tnum" style={{ fontWeight: 700, color: isUp ? 'var(--gain)' : 'var(--loss)' }}>
            {isUp ? `+${r.post_earnings_move_pct.toFixed(2)}%` : `${r.post_earnings_move_pct.toFixed(2)}%`}
          </span>
        );
      },
    },
    {
      key: 'llm_summary_preview',
      header: 'LLM Key Drivers & Takeaways',
      render: (r) => (
        <span
          style={{
            color: 'var(--text-secondary)',
            fontSize: '11px',
            display: 'inline-block',
            maxWidth: '320px',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {r.llm_summary ?? 'No summary available.'}
        </span>
      ),
    },
    {
      key: 'inspect',
      header: 'LLM Analysis',
      align: 'center',
      render: (r) => (
        <button
          type="button"
          className="v-btn-inspect-earnings"
          onClick={() => setActiveModalEvent(r)}
        >
          INSPECT REPORT →
        </button>
      ),
    },
  ];

  return (
    <div className="v-earnings-view">
      {/* Toast Notification */}
      {toast && (
        <div style={{
          backgroundColor: 'var(--bg-surface-elevated)',
          border: '1px solid var(--accent)',
          color: 'var(--text-primary)',
          padding: '8px 12px',
          borderRadius: '2px',
          fontFamily: 'var(--font-mono)',
          fontSize: '11px',
          display: 'flex',
          justifyContent: 'space-between',
        }}>
          <span>{toast}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>
      )}

      {/* 1. Top KPI Summary Grid */}
      <div className="v-earnings-kpi-grid">
        {/* Gate RC-09 Blackout Active */}
        <div
          className={`v-earnings-kpi-card is-clickable ${statusFilter === 'BLACKOUT_ACTIVE' ? 'is-selected' : ''}`}
          onClick={() => {
            setActiveView('calendar');
            setStatusFilter((prev) => (prev === 'BLACKOUT_ACTIVE' ? 'ALL' : 'BLACKOUT_ACTIVE'));
          }}
          title="Click to isolate stocks with active Gate RC-09 trading blackouts"
        >
          <span className="v-earnings-kpi-label">Gate RC-09 Blackout Active</span>
          <div className="v-earnings-kpi-val tnum" style={{ color: activeBlackoutsCount > 0 ? 'var(--loss)' : 'var(--gain)' }}>
            {activeBlackoutsCount}
          </div>
          <span className="v-earnings-kpi-sub tnum">
            {activeBlackoutsCount > 0 ? `${blackoutSymbols.join(', ')} · Trade Entries Blocked` : 'All NIFTY 50 Stocks Clear'}
          </span>
        </div>

        {/* Upcoming Announcements */}
        <div
          className={`v-earnings-kpi-card is-clickable ${activeView === 'calendar' && statusFilter === 'ALL' ? 'is-selected' : ''}`}
          onClick={() => {
            setActiveView('calendar');
            setStatusFilter('ALL');
          }}
          title="Click to view full upcoming earnings calendar"
        >
          <span className="v-earnings-kpi-label">Upcoming Announcements</span>
          <div className="v-earnings-kpi-val tnum">{upcomingEvents.length}</div>
          <span className="v-earnings-kpi-sub tnum">Next 30 Days Schedule</span>
        </div>

        {/* Average Earnings Surprise */}
        <div
          className={`v-earnings-kpi-card is-clickable ${activeView === 'history' ? 'is-selected' : ''}`}
          onClick={() => {
            setActiveView('history');
            setStatusFilter('ALL');
          }}
          title="Click to view historical earnings surprises"
        >
          <span className="v-earnings-kpi-label">Avg Earnings Surprise</span>
          <div className="v-earnings-kpi-val tnum" style={{ color: avgSurprise >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
            {avgSurprise >= 0 ? `+${avgSurprise.toFixed(1)}%` : `${avgSurprise.toFixed(1)}%`}
          </div>
          <span className="v-earnings-kpi-sub tnum">
            {positiveReactions} of {announcedEvents.length} Beat &amp; Gapped Up
          </span>
        </div>

        {/* Announced Q2 FY27 Reports */}
        <div
          className={`v-earnings-kpi-card is-clickable ${activeView === 'history' ? 'is-selected' : ''}`}
          onClick={() => {
            setActiveView('history');
            setStatusFilter('ALL');
          }}
          title="Click to view announced reports"
        >
          <span className="v-earnings-kpi-label">Reported Results (Q2)</span>
          <div className="v-earnings-kpi-val tnum">{announcedEvents.length}</div>
          <span className="v-earnings-kpi-sub tnum">LLM Extraction Processed</span>
        </div>
      </div>

      {/* 2. Prominent Gate RC-09 Blackout Alert Banner */}
      {activeBlackoutsCount > 0 && (
        <div className="v-blackout-alert-banner">
          <div className="v-blackout-alert-left">
            <span>🚨</span>
            <span>GATE RC-09 ENFORCED: T-1 PRE-ANNOUNCEMENT BLACKOUT ACTIVE</span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Blocked Tickers:</span>
            <div className="v-blackout-alert-tickers">
              {blackoutSymbols.map((sym) => (
                <span key={sym} className="v-blackout-ticker-badge">
                  {sym}
                </span>
              ))}
            </div>

            <button
              type="button"
              className="v-btn-filter-blackouts"
              onClick={() => {
                setActiveView('calendar');
                setStatusFilter('BLACKOUT_ACTIVE');
              }}
            >
              FILTER BLACKOUT STOCKS →
            </button>
          </div>
        </div>
      )}

      {/* 3. View Subtabs & Filter Toolbar */}
      <div className="v-earnings-toolbar">
        <div className="v-earnings-tabs-left">
          <button
            type="button"
            className={`v-earnings-tab-btn ${activeView === 'calendar' ? 'is-active' : ''}`}
            onClick={() => setActiveView('calendar')}
          >
            <span>Upcoming Calendar &amp; Blackouts</span>
            <span className="v-earnings-tab-count tnum">{upcomingEvents.length}</span>
          </button>

          <button
            type="button"
            className={`v-earnings-tab-btn ${activeView === 'history' ? 'is-active' : ''}`}
            onClick={() => setActiveView('history')}
          >
            <span>Reported Earnings &amp; Reaction History</span>
            <span className="v-earnings-tab-count tnum">{announcedEvents.length}</span>
          </button>
        </div>

        <div className="v-earnings-controls-right">
          {statusFilter !== 'ALL' && (
            <button
              type="button"
              className="v-news-chip-btn"
              style={{
                backgroundColor: 'var(--loss-subtle)',
                borderColor: 'var(--loss-border)',
                color: 'var(--loss)',
                fontWeight: 600,
              }}
              onClick={() => setStatusFilter('ALL')}
            >
              ✕ CLEAR FILTER
            </button>
          )}

          <select
            value={symbolFilter}
            onChange={(e) => setSymbolFilter(e.target.value)}
            className="v-earnings-select"
            title="Filter by company symbol"
          >
            <option value="ALL">All Companies ({uniqueSymbols.length})</option>
            {uniqueSymbols.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <input
            type="text"
            placeholder="Search symbol, company, or driver..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="v-earnings-search-input"
          />
        </div>
      </div>

      {/* 4. Main Tables */}
      <div className="panel">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="panel-title">
            {activeView === 'calendar'
              ? 'M7 Corporate Earnings Calendar & Gate RC-09 Blackout Windows'
              : 'M7 Historical Earnings Extraction & Post-Results Move History'}
          </span>
          <span className="tnum" style={{ color: 'var(--text-secondary)' }}>
            SHOWING {filteredItems.length} OF {items.length} RECORDS
          </span>
        </div>

        <div className="panel-body" style={{ padding: 0 }}>
          {activeView === 'calendar' ? (
            <DenseTable
              columns={calendarColumns}
              data={filteredItems}
              rowKey={(r) => r.id}
              emptyMessage="No upcoming earnings announcements match your filter."
            />
          ) : (
            <DenseTable
              columns={historyColumns}
              data={filteredItems}
              rowKey={(r) => r.id}
              emptyMessage="No reported earnings records match your filter."
            />
          )}
        </div>
      </div>

      {/* 5. Interactive LLM Earnings Extraction Modal */}
      {activeModalEvent && (
        <div className="v-earnings-modal-overlay" onClick={() => setActiveModalEvent(null)}>
          <div className="v-earnings-modal-container" onClick={(e) => e.stopPropagation()}>
            <div className="v-earnings-modal-header">
              <div>
                <strong style={{ fontSize: '13px', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                  LLM Earnings Intelligence &amp; Driver Extraction
                </strong>
                <span className="tnum" style={{ color: 'var(--text-muted)', fontSize: '11px', marginLeft: '8px' }}>
                  [{activeModalEvent.symbol} · {activeModalEvent.fiscal_quarter}]
                </span>
              </div>
              <button
                type="button"
                className="v-modal-close-btn"
                onClick={() => setActiveModalEvent(null)}
              >
                ✕
              </button>
            </div>

            <div className="v-earnings-modal-body">
              {/* Financial Metrics Strip */}
              <div className="v-earnings-meta-grid">
                <div className="v-earnings-meta-item">
                  <span className="v-earnings-meta-label">Consensus EPS</span>
                  <span className="v-earnings-meta-val tnum">₹{activeModalEvent.consensus_eps?.toFixed(2) ?? '—'}</span>
                </div>
                <div className="v-earnings-meta-item">
                  <span className="v-earnings-meta-label">Actual Reported EPS</span>
                  <span className="v-earnings-meta-val tnum">₹{activeModalEvent.actual_eps?.toFixed(2) ?? '—'}</span>
                </div>
                <div className="v-earnings-meta-item">
                  <span className="v-earnings-meta-label">Earnings Surprise</span>
                  <span
                    className="v-earnings-meta-val tnum"
                    style={{
                      color: (activeModalEvent.surprise_pct ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)',
                    }}
                  >
                    {(activeModalEvent.surprise_pct ?? 0) >= 0
                      ? `+${activeModalEvent.surprise_pct?.toFixed(1)}% (BEAT)`
                      : `${activeModalEvent.surprise_pct?.toFixed(1)}% (MISS)`}
                  </span>
                </div>
                <div className="v-earnings-meta-item">
                  <span className="v-earnings-meta-label">1-Day Stock Move</span>
                  <span
                    className="v-earnings-meta-val tnum"
                    style={{
                      color: (activeModalEvent.post_earnings_move_pct ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)',
                    }}
                  >
                    {(activeModalEvent.post_earnings_move_pct ?? 0) >= 0
                      ? `+${activeModalEvent.post_earnings_move_pct?.toFixed(2)}%`
                      : `${activeModalEvent.post_earnings_move_pct?.toFixed(2)}%`}
                  </span>
                </div>
              </div>

              {/* Management Commentary & Key Drivers */}
              <div>
                <span className="v-earnings-kpi-label" style={{ display: 'block', marginBottom: '6px' }}>
                  Bot LLM Key Takeaways &amp; Commentary Extraction
                </span>
                <div className="v-earnings-summary-box">
                  {activeModalEvent.llm_summary ?? 'No report commentary available.'}
                </div>
              </div>

              <div style={{ fontSize: '11px', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
                <strong>Trading Engine Rule Enforcement:</strong> Following publication and earnings call transcription, Gate RC-09 blackout was lifted, and the stock was re-enabled for quantitative strategy scans with updated fundamental earnings multipliers.
              </div>
            </div>

            <div className="v-earnings-modal-footer">
              <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                Reported: {activeModalEvent.announcement_date} · NSE India
              </span>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className="v-btn-inspect-earnings flex items-center gap-1.5"
                  onClick={handleCopyReport}
                >
                  {copied ? (
                    <>
                      <Icon name="check" size={12} />
                      <span>COPIED REPORT</span>
                    </>
                  ) : (
                    <span>COPY REPORT</span>
                  )}
                </button>
                <button
                  type="button"
                  className="v-news-chip-btn"
                  onClick={() => setActiveModalEvent(null)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

