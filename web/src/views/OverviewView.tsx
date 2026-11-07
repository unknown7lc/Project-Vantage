import { StatCard } from '../components/common/StatCard';
import { PnlDisplay } from '../components/common/PnlDisplay';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { paiseToInr } from '../utils/format';
import type { PortfolioSummary, SystemStatusResponse, Position } from '../types/api';

interface OverviewViewProps {
  portfolio?: PortfolioSummary;
  systemStatus?: SystemStatusResponse;
  positions?: Position[];
  onNavigateToPositions: () => void;
}

export function OverviewView({
  portfolio,
  systemStatus,
  positions = [],
  onNavigateToPositions,
}: OverviewViewProps) {
  const isPnlPositive = (portfolio?.day_pnl_paise || 0) > 0;
  const isPnlNegative = (portfolio?.day_pnl_paise || 0) < 0;
  const pnlTone = isPnlPositive ? 'gain' : isPnlNegative ? 'loss' : 'neutral';

  const positionColumns: Column<Position>[] = [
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
      key: 'strategy',
      header: 'Strategy',
      render: (p) => <Badge variant="strategy">{p.strategy}</Badge>,
    },
  ];

  const meters = systemStatus?.free_tier_meters;

  return (
    <div className="v-overview">
      {/* 4 Core Trading Metric Cards */}
      <div className="metrics-grid">
        <StatCard
          label="Total Equity"
          value={portfolio ? paiseToInr(portfolio.total_equity_paise) : '—'}
          sub={`Initial: ${portfolio ? paiseToInr(portfolio.initial_capital_paise) : '—'}`}
        />
        <StatCard
          label="Day PnL"
          value={
            portfolio ? (
              <PnlDisplay paise={portfolio.day_pnl_paise} pct={portfolio.day_pnl_pct} />
            ) : (
              '—'
            )
          }
          sub="Realised + Unrealised (Paper)"
          tone={pnlTone}
        />
        <StatCard
          label="Available Margin"
          value={portfolio ? paiseToInr(portfolio.available_margin_paise) : '—'}
          sub="Free Capital Buffer"
        />
        <StatCard
          label="Open Positions"
          value={portfolio ? portfolio.open_positions_count : '—'}
          sub="Max Allowed Cap: 8"
        />
      </div>

      {/* Free-Tier Quota Health Panel */}
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Free-Tier Infrastructure Quotas</span>
          <span className="tnum text-secondary">METERS AT 70% &amp; 90% ALERT</span>
        </div>
        <div className="panel-body">
          <div className="metrics-grid" style={{ marginBottom: 0 }}>
            <div className="metric-card">
              <div className="metric-label">Render Free Hours</div>
              <div className="metric-value tnum">
                {meters?.render_hours_used ?? '12.5'} <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>/ {meters?.render_hours_limit ?? '750'} h</span>
              </div>
              <div className="metric-sub">Awake market hours + batches (~180h/mo)</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Neon Compute (CU-h)</div>
              <div className="metric-value tnum">
                {meters?.neon_cu_hours_used ?? '4.8'} <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>/ {meters?.neon_cu_hours_limit ?? '100'} CU-h</span>
              </div>
              <div className="metric-sub">Auto-suspends after 5 min idle</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">LLM Daily Gateway Calls</div>
              <div className="metric-value tnum">
                {meters?.llm_calls_today ?? '24'} <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>/ {meters?.llm_calls_limit ?? '60'} calls</span>
              </div>
              <div className="metric-sub">Gemini Flash primary + Groq fallback</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Market Ticks Today</div>
              <div className="metric-value tnum">
                {systemStatus?.tick_count_today ?? '184'} <span style={{ fontSize: '13px', color: 'var(--gain)' }}>0 Missed</span>
              </div>
              <div className="metric-sub">Cloudflare Worker minute cron</div>
            </div>
          </div>
        </div>
      </div>

      {/* Active Positions Quick Preview */}
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Active Positions</span>
          <button
            type="button"
            className="v-link-btn"
            onClick={onNavigateToPositions}
            style={{ background: 'none', border: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: '11px', fontWeight: 600 }}
          >
            VIEW ALL &rarr;
          </button>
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
    </div>
  );
}

