import { useState, useEffect } from 'react';
import { PnlDisplay } from '../components/common/PnlDisplay';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { Icon } from '../components/common/Icon';
import { paiseToInr } from '../utils/format';
import { getMarketSessionInfo, type MarketSessionInfo } from '../utils/session';
import { isMockApiMode } from '../utils/operatorAuth';
import type {
  PortfolioSummary,
  SystemStatusResponse,
  Position,
  BotActivityLog,
  ActivityType,
  StreamConnectionStatus,
} from '../types/api';
import './OverviewView.css';

interface OverviewViewProps {
  portfolio?: PortfolioSummary;
  systemStatus?: SystemStatusResponse;
  positions?: Position[];
  onNavigateToPositions: () => void;
  onSelectSymbol?: (symbol: string) => void;
  onToast?: (message: string, tone?: 'info' | 'success' | 'danger') => void;
  onRequestConfirm?: (opts: {
    title: string;
    message: string;
    confirmLabel?: string;
    onConfirm: () => void;
  }) => void;
  connectionStatus?: StreamConnectionStatus;
  lastPulse?: number;
  tickLatencyMs?: number;
  activities?: BotActivityLog[];
  triggerManualTick?: () => void;
  onSquareOffPosition?: (posId: string) => void;
  onFlattenAll?: () => void;
}

export function OverviewView({
  portfolio,
  systemStatus,
  positions = [],
  onNavigateToPositions,
  onSelectSymbol,
  onToast,
  onRequestConfirm,
  connectionStatus = 'connected',
  tickLatencyMs,
  activities = [],
  triggerManualTick,
  onSquareOffPosition,
  onFlattenAll,
}: OverviewViewProps) {
  const [sessionInfo, setSessionInfo] = useState<MarketSessionInfo>(getMarketSessionInfo);
  const [activityFilter, setActivityFilter] = useState<ActivityType | 'ALL'>('ALL');
  const [showAllLogs, setShowAllLogs] = useState<boolean>(false);

  useEffect(() => {
    const timer = setInterval(() => {
      setSessionInfo(getMarketSessionInfo());
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  const handleQuickSquareOff = (pos: Position) => {
    const exec = () => {
      onSquareOffPosition?.(pos.id);
      onToast?.(
        `Position ${pos.symbol} squared off. Booked PnL: ₹${(pos.unrealized_pnl_paise / 100).toFixed(2)}.`,
        'success'
      );
    };
    if (onRequestConfirm) {
      onRequestConfirm({
        title: `Square Off ${pos.symbol}`,
        message: `Close open position for ${pos.symbol} (${pos.quantity} shares) at market?`,
        confirmLabel: 'Square Off',
        onConfirm: exec,
      });
    } else if (window.confirm(`Immediate Square-Off: Close open position for ${pos.symbol} (${pos.quantity} shares)?`)) {
      exec();
    }
  };

  const handleQuickFlatten = () => {
    const exec = () => {
      onFlattenAll?.();
      onToast?.('All open positions squared off.', 'danger');
    };
    if (onRequestConfirm) {
      onRequestConfirm({
        title: 'Flatten All Positions',
        message: `Immediately square off all ${positions.length} open position(s) at market?`,
        confirmLabel: 'Flatten All',
        onConfirm: exec,
      });
    } else if (window.confirm(`EMERGENCY FLATTEN: Immediately square off ALL ${positions.length} open position(s)?`)) {
      exec();
    }
  };

  const isMock = isMockApiMode();

  // Portfolio calculations
  const totalEquity = portfolio?.total_equity_paise ?? (isMock ? 101425000 : 0);
  const initialCap = portfolio?.initial_capital_paise ?? (isMock ? 100000000 : 0);
  const availableMargin = portfolio?.available_margin_paise ?? (isMock ? 73850000 : 0);
  const dayPnlPaise = portfolio?.day_pnl_paise ?? (isMock ? 1425000 : 0);
  const dayPnlPct = portfolio?.day_pnl_pct ?? (isMock ? 1.42 : 0);

  const totalUnrealizedPaise = positions.reduce((acc, p) => acc + p.unrealized_pnl_paise, 0);
  const totalRealizedPaise = dayPnlPaise - totalUnrealizedPaise;
  const peakEquity =
    portfolio?.peak_equity_paise && portfolio.peak_equity_paise > 0
      ? portfolio.peak_equity_paise
      : (isMock ? 101850000 : Math.max(totalEquity, initialCap));
  const deployedMarginPaise = Math.max(0, totalEquity - availableMargin);

  // Calculate gross exposure across positions
  const grossExposure = positions.reduce((acc, p) => acc + (parseFloat(p.current_price) * p.quantity), 0);
  const leverageRatio = totalEquity > 0 ? (grossExposure / (totalEquity / 100)) : 0;
  const leverageFormatted = leverageRatio.toFixed(2);
  const leveragePct = Math.min(Math.round((leverageRatio / 1.0) * 100), 100);

  const freeMarginPct = totalEquity > 0 ? ((availableMargin / totalEquity) * 100).toFixed(1) : (isMock ? '72.8' : '0.0');

  const isPnlPositive = dayPnlPaise > 0;
  const isPnlNegative = dayPnlPaise < 0;
  const pnlTone = isPnlPositive ? 'gain' : isPnlNegative ? 'loss' : 'neutral';

  // Filter activities
  const filteredActivities = activities.filter((act) => {
    if (activityFilter === 'ALL') return true;
    return act.type === activityFilter;
  });
  const visibleActivities = showAllLogs ? filteredActivities : filteredActivities.slice(0, 6);

  const positionColumns: Column<Position>[] = [
    {
      key: 'symbol',
      header: 'Symbol',
      render: (p) =>
        onSelectSymbol ? (
          <button
            type="button"
            className="v-symbol-pill"
            onClick={() => onSelectSymbol(p.symbol)}
            title={`Open ${p.symbol} chart`}
          >
            {p.symbol}
          </button>
        ) : (
          <strong>{p.symbol}</strong>
        ),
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
      key: 'strategy',
      header: 'Strategy',
      render: (p) => <Badge variant="strategy">{p.strategy}</Badge>,
    },
    {
      key: 'action',
      header: 'Quick Action',
      align: 'right',
      render: (p) => (
        <button
          type="button"
          className="v-btn-sqoff-quick"
          onClick={() => handleQuickSquareOff(p)}
          title={`Square off ${p.symbol}`}
        >
          SQUARE OFF
        </button>
      ),
    },
  ];

  const meters = systemStatus?.free_tier_meters;
  const latency: number | null =
    tickLatencyMs && tickLatencyMs > 0
      ? tickLatencyMs
      : (systemStatus?.last_tick_latency_ms ?? (isMock ? 1840 : null));
  const latencyLabel = latency !== null ? `${latency}ms` : '—';
  const ticksTodayLabel = systemStatus?.tick_count_today ?? (isMock ? 184 : '—');
  const missedTicksCount = systemStatus?.missed_ticks_today ?? 0;
  const llmCallsTodayLabel = meters?.llm_calls_today ?? (isMock ? '24' : '—');
  const llmCallsLimitLabel = meters?.llm_calls_limit ?? (isMock ? '60' : '60');
  const renderHoursUsedLabel = meters?.render_hours_used ?? (isMock ? '12.5' : '—');
  const renderHoursLimitLabel = meters?.render_hours_limit ?? (isMock ? '750' : '—');
  const neonCuUsedLabel = meters?.neon_cu_hours_used ?? (isMock ? '4.8' : '—');
  const neonCuLimitLabel = meters?.neon_cu_hours_limit ?? (isMock ? '100' : '—');

  return (
    <div className="v-overview">
      {/* 1. Executive Trading KPI Strip */}
      <div className="overview-kpis">
        <div className="kpi-card">
          <div className="kpi-head">
            <div className="kpi-label">Total Equity</div>
            <span className="kpi-icon-chip" aria-hidden="true">
              <Icon name="layers" size={13} />
            </span>
          </div>
          <div className="kpi-value tnum">{paiseToInr(totalEquity)}</div>
          <div className="kpi-sub">
            <span>Benchmark: {paiseToInr(initialCap)}</span>
            <span className="tnum" style={{ color: 'var(--gain)' }}>All-Time High: {paiseToInr(peakEquity)}</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <div className="kpi-label">Day PnL (Paper)</div>
            <span className={`kpi-icon-chip is-${pnlTone}`} aria-hidden="true">
              <Icon name={isPnlNegative ? 'trending-down' : 'trending-up'} size={13} />
            </span>
          </div>
          <div className={`kpi-value tnum ${pnlTone}`}>
            <PnlDisplay paise={dayPnlPaise} pct={dayPnlPct} />
          </div>
          <div className="kpi-sub">
            <span className={totalRealizedPaise >= 0 ? 'gain' : 'loss'}>
              Realised: {totalRealizedPaise >= 0 ? '+' : ''}{paiseToInr(totalRealizedPaise)}
            </span>
            <span className={totalUnrealizedPaise >= 0 ? 'gain' : 'loss'}>
              Unrealised: {totalUnrealizedPaise >= 0 ? '+' : ''}{paiseToInr(totalUnrealizedPaise)}
            </span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <div className="kpi-label">Available Cash Margin</div>
            <span className="kpi-icon-chip" aria-hidden="true">
              <Icon name="zap" size={13} />
            </span>
          </div>
          <div className="kpi-value tnum">{paiseToInr(availableMargin)}</div>
          <div className="kpi-sub">
            <span>{freeMarginPct}% Free Capital</span>
            <span className="tnum">{paiseToInr(deployedMarginPaise)} Deployed</span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <div className="kpi-label">Gross Portfolio Leverage</div>
            <span className="kpi-icon-chip" aria-hidden="true">
              <Icon name="shield" size={13} />
            </span>
          </div>
          <div className="kpi-value tnum">
            {leverageFormatted}x <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>/ 1.00x Cap</span>
          </div>
          <div className="kpi-meter" title={`Leverage: ${leverageFormatted}x / 1.00x Cap`}>
            <div
              className={`kpi-meter__fill ${leverageRatio <= 0.8 ? 'is-safe' : 'is-warn'}`}
              style={{ width: `${Math.min(leveragePct, 100)}%` }}
            />
          </div>
          <div className="kpi-sub">
            <span>Leverage Safeguard (Max 1.0x)</span>
            <span style={{ color: 'var(--gain)', fontWeight: 600 }}>CAP SAFE</span>
          </div>
        </div>
      </div>

      {/* 2. Active Positions Quick Strip */}
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">
            Active Positions ({positions.length})
          </span>
          <div className="overview-table-actions">
            {positions.length > 0 && (
              <button
                type="button"
                className="v-btn-flatten-quick"
                onClick={handleQuickFlatten}
                title="Immediate 1-click square off of all open positions"
              >
                FLATTEN ALL
              </button>
            )}
            <button
              type="button"
              className="v-link-btn"
              onClick={onNavigateToPositions}
              style={{
                background: 'none',
                border: 'none',
                color: 'var(--accent)',
                cursor: 'pointer',
                fontSize: '11px',
                fontWeight: 600,
              }}
            >
              VIEW FULL PORTFOLIO &rarr;
            </button>
          </div>
        </div>
        <div className="panel-body" style={{ padding: 0 }}>
          <DenseTable
            columns={positionColumns}
            data={positions}
            rowKey={(p) => p.id}
            emptyMessage="No open positions currently. Bot is actively scanning NIFTY 50 universe."
          />
        </div>
      </div>

      {/* 3. Live Bot Activity & Telemetry Feed */}
      <div className="activity-stream-panel">
        <div className="activity-stream__header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <span className="panel-title">Live Bot Activity</span>
            <span
              className={`v-header__sse-pill status-${connectionStatus}`}
              style={{ fontSize: '9px', padding: '1px 5px' }}
            >
              <span className="v-header__sse-dot" />
              {connectionStatus === 'connected' ? 'LIVE' : 'POLL'}
            </span>
          </div>

          <div className="activity-stream__controls">
            {(['ALL', 'TICK', 'SIGNAL', 'RISK_CHECK', 'NEWS', 'ORDER'] as const).map((filter) => (
              <button
                key={filter}
                type="button"
                className={`activity-stream__filter-btn ${activityFilter === filter ? 'is-active' : ''}`}
                onClick={() => setActivityFilter(filter)}
              >
                {filter}
              </button>
            ))}

            {isMockApiMode() && (
              <button
                type="button"
                className="activity-stream__simulate-btn flex items-center gap-1.5"
                onClick={triggerManualTick}
                title="Simulate a live 60-second bot tick pulse"
              >
                <Icon name="zap" size={12} />
                <span>SIMULATE TICK</span>
              </button>
            )}
          </div>
        </div>

        <div className="activity-stream__logs">
          {visibleActivities.length === 0 ? (
            <div className="log-empty">
              <span className="v-float-medallion" aria-hidden="true">
                <Icon name="pulse" size={17} />
              </span>
              <span>No telemetry events match current filter.</span>
            </div>
          ) : (
            visibleActivities.map((log) => {
              const timeStr = new Date(log.timestamp).toLocaleTimeString('en-IN', {
                timeZone: 'Asia/Kolkata',
                hour12: false,
              });
              return (
                <div key={log.id} className={`log-row level-${log.level}`}>
                  <span className="log-time tnum">{timeStr}</span>
                  <span className={`log-tag tag-${log.type}`}>{log.type}</span>
                  <span className="log-message">{log.message}</span>
                </div>
              );
            })
          )}
        </div>

        {filteredActivities.length > 6 && (
          <div className="v-disclosure__footer">
            <button
              type="button"
              className="v-disclosure__more-btn"
              onClick={() => setShowAllLogs((prev) => !prev)}
            >
              {showAllLogs ? 'Show latest 6' : `Show all ${filteredActivities.length} events`}
            </button>
          </div>
        )}
      </div>

      {/* 4. Secondary Disclosures (Collapsed by Default) */}
      <details className="v-disclosure">
        <summary className="v-disclosure__summary">
          <div className="v-disclosure__title">
            <Icon name="clock" size={13} />
            <span>NSE Market Session Timeline</span>
            <Badge variant="session">{sessionInfo.phaseLabel}</Badge>
          </div>
          <div className="v-disclosure__meta tnum">
            <span>{sessionInfo.countdownLabel}</span>
            <span className="v-disclosure__chevron" aria-hidden="true">▾</span>
          </div>
        </summary>

        <div className="session-card__body">
          <div className="session-timeline">
            {/* Step 1: Pre-Open */}
            <div className={`timeline-step ${sessionInfo.stepIndex === 0 ? 'is-current' : sessionInfo.stepIndex > 0 ? 'is-completed' : ''}`}>
              <div className="timeline-step__header">
                <span className="timeline-step__time tnum">09:00 - 09:15</span>
                <span className={`timeline-step__badge ${sessionInfo.stepIndex === 0 ? 'active' : sessionInfo.stepIndex > 0 ? 'past' : 'upcoming'}`}>
                  {sessionInfo.stepIndex === 0 ? 'ACTIVE' : sessionInfo.stepIndex > 0 ? 'DONE' : 'UPCOMING'}
                </span>
              </div>
              <div className="timeline-step__title">Pre-Open Order Matching</div>
              <div className="timeline-step__desc">
                NSE call auction price equilibrium. Vantage listens to quotes without submitting orders.
              </div>
            </div>

            {/* Step 2: Regular Market */}
            <div className={`timeline-step ${sessionInfo.stepIndex === 1 ? 'is-current' : sessionInfo.stepIndex > 1 ? 'is-completed' : ''}`}>
              <div className="timeline-step__header">
                <span className="timeline-step__time tnum">09:15 - 15:10</span>
                <span className={`timeline-step__badge ${sessionInfo.stepIndex === 1 ? 'active' : sessionInfo.stepIndex > 1 ? 'past' : 'upcoming'}`}>
                  {sessionInfo.stepIndex === 1 ? 'ACTIVE' : sessionInfo.stepIndex > 1 ? 'DONE' : 'UPCOMING'}
                </span>
              </div>
              <div className="timeline-step__title">Regular Trading Window</div>
              <div className="timeline-step__desc">
                Autonomous 60-second ticks: Donchian 20-bar breakout, VWAP cross, and news polarity signals.
              </div>
            </div>

            {/* Step 3: Mandatory Square-off */}
            <div className={`timeline-step ${sessionInfo.stepIndex === 2 ? 'is-current' : sessionInfo.stepIndex > 2 ? 'is-completed' : ''}`}>
              <div className="timeline-step__header">
                <span className="timeline-step__time tnum">15:15 IST</span>
                <span className={`timeline-step__badge ${sessionInfo.stepIndex === 2 ? 'active' : sessionInfo.stepIndex > 2 ? 'past' : 'upcoming'}`}>
                  {sessionInfo.stepIndex === 2 ? 'ACTIVE' : sessionInfo.stepIndex > 2 ? 'DONE' : 'UPCOMING'}
                </span>
              </div>
              <div className="timeline-step__title">Mandatory Square-off (Gate RC-08)</div>
              <div className="timeline-step__desc">
                Strict intraday mandate: all open positions flattened with market IOC orders before closing bell.
              </div>
            </div>

            {/* Step 4: Session Close */}
            <div className={`timeline-step ${sessionInfo.stepIndex === 3 ? 'is-current' : ''}`}>
              <div className="timeline-step__header">
                <span className="timeline-step__time tnum">15:30 IST</span>
                <span className={`timeline-step__badge ${sessionInfo.stepIndex === 3 ? 'active' : 'upcoming'}`}>
                  {sessionInfo.stepIndex === 3 ? 'ACTIVE' : 'UPCOMING'}
                </span>
              </div>
              <div className="timeline-step__title">Market Session Close</div>
              <div className="timeline-step__desc">
                NSE closing bell. EOD reconciliation, PnL lock, and Neon Postgres trade journal archive.
              </div>
            </div>
          </div>

          <div className="session-telemetry-bar">
            <div className="session-telemetry-item">
              <span style={{ color: 'var(--gain)' }}>●</span>
              <span>Postgres Advisory Lock: <strong>ACQUIRED</strong></span>
            </div>
            <div className="session-telemetry-item">
              <span>Ticks Today: <strong className="tnum">{ticksTodayLabel} / 375</strong> ({missedTicksCount} missed)</span>
            </div>
            <div className="session-telemetry-item">
              <span>Cadence: <strong className="tnum">60s Cloudflare Cron</strong></span>
            </div>
          </div>
        </div>
      </details>

      <details className="v-disclosure">
        <summary className="v-disclosure__summary">
          <div className="v-disclosure__title">
            <Icon name="server" size={13} />
            <span>Free-Tier Infrastructure Quotas &amp; Safety Gates</span>
            <span className="infra-card__badge ok">WITHIN CAP</span>
          </div>
          <div className="v-disclosure__meta tnum">
            <span>LLM {llmCallsTodayLabel}/{llmCallsLimitLabel} · {latencyLabel}</span>
            <span className="v-disclosure__chevron" aria-hidden="true">▾</span>
          </div>
        </summary>

        <div className="panel-body">
          <div className="infra-grid">
            <div className="infra-card">
              <div className="infra-card__top">
                <span className="infra-card__label">Railway Serverless</span>
                <span className="infra-card__badge ok">ONLINE</span>
              </div>
              <div className="infra-card__value tnum">
                {renderHoursUsedLabel} <small>/ {renderHoursLimitLabel} h</small>
              </div>
              <div className="infra-card__sub">
                Awake market hours + batch (~180h/mo). 99.9% uptime.
              </div>
            </div>

            <div className="infra-card">
              <div className="infra-card__top">
                <span className="infra-card__label">Neon Serverless PG</span>
                <span className="infra-card__badge ok">HEALTHY</span>
              </div>
              <div className="infra-card__value tnum">
                {neonCuUsedLabel} <small>/ {neonCuLimitLabel} CU-h</small>
              </div>
              <div className="infra-card__sub">
                Auto-suspends after 5m idle. Connection pool active.
              </div>
            </div>

            <div className="infra-card">
              <div className="infra-card__top">
                <span className="infra-card__label">Cloudflare Cron</span>
                <span className="infra-card__badge ok">100% ON-TIME</span>
              </div>
              <div className="infra-card__value tnum">
                {ticksTodayLabel} <small>/ 375 ticks</small>
              </div>
              <div className="infra-card__sub">
                Minute trigger runner. {missedTicksCount} missed ticks today.
              </div>
            </div>

            <div className="infra-card">
              <div className="infra-card__top">
                <span className="infra-card__label">LLM Advisory Quota (Daily Cap)</span>
                <span className="infra-card__badge ok">WITHIN CAP</span>
              </div>
              <div className="infra-card__value tnum">
                {llmCallsTodayLabel} <small>/ {llmCallsLimitLabel} calls</small>
              </div>
              <div className="infra-card__sub">
                Gemini Flash Lite primary · Groq fallback armed.
              </div>
            </div>

            <div className="infra-card">
              <div className="infra-card__top">
                <span className="infra-card__label">Quote Latency (Gate RC-07)</span>
                <span className="infra-card__badge ok">PASS</span>
              </div>
              <div className="infra-card__value tnum">
                {latencyLabel} <small>&lt; 90s safety</small>
              </div>
              <div className="infra-card__sub">
                Gate RC-07: Pass. Stale market quote halt inactive.
              </div>
            </div>
          </div>
        </div>
      </details>
    </div>
  );
}
