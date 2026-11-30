import React, { useState } from 'react';
import { Badge } from '../components/common/Badge';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { PnlDisplay } from '../components/common/PnlDisplay';
import { paiseToInr } from '../utils/format';
import { isMockApiMode } from '../utils/operatorAuth';
import { mockBacktestDetails } from '../mocks/fixtures';
import type {
  BacktestSummary,
  BacktestDetail,
  BacktestRunRequest,
  BacktestTrade,
} from '../types/api';
import './BacktestView.css';

interface BacktestViewProps {
  runs?: BacktestSummary[];
  activeRunDetail?: BacktestDetail;
  onSelectRun?: (runId: string) => void;
  onSaveNewRun?: (summary: BacktestSummary, detail: BacktestDetail) => void;
  onTriggerLiveRun?: (req: BacktestRunRequest) => Promise<void>;
  canMutate?: () => boolean;
}

type SubTabId = 'equity' | 'monthly' | 'monte_carlo' | 'sensitivity' | 'trades';

export function BacktestView({
  runs = [],
  activeRunDetail,
  onSelectRun,
  onSaveNewRun,
  onTriggerLiveRun,
  canMutate,
}: BacktestViewProps) {
  const isMock = isMockApiMode();
  const [activeTab, setActiveTab] = useState<SubTabId>('equity');
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const [tradeSearch, setTradeSearch] = useState<string>('');
  const [exitReasonFilter, setExitReasonFilter] = useState<string>('ALL');
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [isSimulating, setIsSimulating] = useState<boolean>(false);
  const [simProgress, setSimProgress] = useState<number>(0);
  const [simError, setSimError] = useState<string | null>(null);

  // Modal form states (defaults match short recent window in live mode, 2Y in mock mode)
  const [formName, setFormName] = useState<string>(
    isMock ? 'Donchian 25-bar Walk-Forward' : 'Recent Paper History Replay'
  );
  const [formStrategy, setFormStrategy] = useState<string>(isMock ? 'trend_breakout' : 'all');
  const [formDateFrom, setFormDateFrom] = useState<string>(isMock ? '2024-01-01' : '2026-11-16');
  const [formDateTo, setFormDateTo] = useState<string>(isMock ? '2025-12-31' : '2026-11-30');
  const [formSlippage, setFormSlippage] = useState<number>(5);
  const [formNewsFilter, setFormNewsFilter] = useState<boolean>(true);

  const detail = activeRunDetail;
  const tradeLog = detail?.trade_log || [];

  // Filtered trades
  const filteredTrades = tradeLog.filter((t) => {
    const matchesSearch =
      tradeSearch === '' ||
      t.symbol.toLowerCase().includes(tradeSearch.toLowerCase()) ||
      t.id.toLowerCase().includes(tradeSearch.toLowerCase());
    const matchesReason =
      exitReasonFilter === 'ALL' || t.exit_reason === exitReasonFilter;
    return matchesSearch && matchesReason;
  });

  // Equity Curve Bounds
  const equityPoints = detail?.equity_curve || [];
  const minEquity =
    equityPoints.length === 0
      ? 90000000
      : Math.floor(Math.min(...equityPoints.map((p) => Math.min(p.equity_paise, p.benchmark_paise))) * 0.98);

  const maxEquity =
    equityPoints.length === 0
      ? 150000000
      : Math.ceil(Math.max(...equityPoints.map((p) => Math.max(p.equity_paise, p.benchmark_paise))) * 1.02);

  // SVG Geometry Constants
  const svgWidth = 960;
  const svgHeight = 260;
  const padX = 50;
  const padY = 25;

  const getX = (index: number) => {
    if (equityPoints.length <= 1) return padX;
    return padX + (index / (equityPoints.length - 1)) * (svgWidth - padX * 2);
  };

  const getY = (paise: number) => {
    const range = maxEquity - minEquity || 1;
    return svgHeight - padY - ((paise - minEquity) / range) * (svgHeight - padY * 2);
  };

  // Build SVG Paths
  const strategyPath =
    equityPoints.length === 0
      ? ''
      : equityPoints.map((p, i) => `${i === 0 ? 'M' : 'L'} ${getX(i).toFixed(1)} ${getY(p.equity_paise).toFixed(1)}`).join(' ');

  const strategyArea =
    equityPoints.length === 0
      ? ''
      : `${strategyPath} L ${getX(equityPoints.length - 1).toFixed(1)} ${svgHeight - padY} L ${getX(0).toFixed(1)} ${svgHeight - padY} Z`;

  const benchmarkPath =
    equityPoints.length === 0
      ? ''
      : equityPoints.map((p, i) => `${i === 0 ? 'M' : 'L'} ${getX(i).toFixed(1)} ${getY(p.benchmark_paise).toFixed(1)}`).join(' ');

  // Drawdown Chart Geometry
  const ddHeight = 100;
  const ddMinPct = -15; // -15% bottom scale
  const getDdX = (index: number) => getX(index);
  const getDdY = (pct: number) => {
    const clamped = Math.min(0, Math.max(pct, ddMinPct));
    return padY + (Math.abs(clamped) / Math.abs(ddMinPct)) * (ddHeight - padY * 2);
  };

  const drawdownArea =
    equityPoints.length === 0
      ? ''
      : `${equityPoints.map((p, i) => `${i === 0 ? 'M' : 'L'} ${getDdX(i).toFixed(1)} ${getDdY(p.drawdown_pct).toFixed(1)}`).join(' ')} L ${getDdX(equityPoints.length - 1).toFixed(1)} ${padY} L ${getDdX(0).toFixed(1)} ${padY} Z`;

  // Monte Carlo SVG Bands (dynamic scale for any capital size)
  const mcBands = detail?.monte_carlo_bands || [];
  const mcWidth = 960;
  const mcHeight = 240;
  const initialCap = detail?.initial_capital_paise || 10000000;
  const mcValues = mcBands.flatMap((b) => [b.p05_paise, b.p95_paise]);
  const mcMin = mcValues.length
    ? Math.floor(Math.min(initialCap, ...mcValues) * 0.96)
    : Math.floor(initialCap * 0.9);
  const mcMax = mcValues.length
    ? Math.ceil(Math.max(initialCap, ...mcValues) * 1.04)
    : Math.ceil(initialCap * 1.4);

  const getMcX = (index: number) => {
    if (mcBands.length <= 1) return padX;
    return padX + (index / (mcBands.length - 1)) * (mcWidth - padX * 2);
  };
  const getMcY = (paise: number) => {
    const range = mcMax - mcMin || 1;
    return mcHeight - padY - ((paise - mcMin) / range) * (mcHeight - padY * 2);
  };

  const mcOuterBand =
    mcBands.length === 0
      ? ''
      : `${mcBands.map((b, i) => `${i === 0 ? 'M' : 'L'} ${getMcX(i).toFixed(1)} ${getMcY(b.p95_paise).toFixed(1)}`).join(' ')} ${[...mcBands].reverse().map((_, i) => `L ${getMcX(mcBands.length - 1 - i).toFixed(1)} ${getMcY(mcBands[mcBands.length - 1 - i].p05_paise).toFixed(1)}`).join(' ')} Z`;

  const mcInnerBand =
    mcBands.length === 0
      ? ''
      : `${mcBands.map((b, i) => `${i === 0 ? 'M' : 'L'} ${getMcX(i).toFixed(1)} ${getMcY(b.p75_paise).toFixed(1)}`).join(' ')} ${[...mcBands].reverse().map((_, i) => `L ${getMcX(mcBands.length - 1 - i).toFixed(1)} ${getMcY(mcBands[mcBands.length - 1 - i].p25_paise).toFixed(1)}`).join(' ')} Z`;

  const mcMedianLine =
    mcBands.length === 0
      ? ''
      : mcBands.map((b, i) => `${i === 0 ? 'M' : 'L'} ${getMcX(i).toFixed(1)} ${getMcY(b.p50_paise).toFixed(1)}`).join(' ');

  // Benchmark return & dynamic monthly years
  const firstBench = equityPoints.length > 0 ? equityPoints[0].benchmark_paise : 0;
  const lastBench = equityPoints.length > 0 ? equityPoints[equityPoints.length - 1].benchmark_paise : 0;
  const benchmarkReturnPct = firstBench > 0 ? ((lastBench - firstBench) / firstBench) * 100 : 0;
  const strategyReturnPct =
    detail && detail.initial_capital_paise > 0
      ? (detail.total_pnl_paise / detail.initial_capital_paise) * 100
      : 0;
  const alphaVsBenchPct = strategyReturnPct - benchmarkReturnPct;

  const monthlyList = detail?.monthly_returns || [];
  const monthYears = Array.from(new Set(monthlyList.map((m) => m.year))).sort((a, b) => a - b);
  const winningMonths = monthlyList.filter((m) => m.return_pct > 0).length;
  const totalMonths = monthlyList.length;
  const lastMcBand = mcBands.length > 0 ? mcBands[mcBands.length - 1] : null;
  const pctFromCap = (paise: number) =>
    initialCap > 0 ? ((paise - initialCap) / initialCap) * 100 : 0;

  // Handle Simulation Run
  const handleStartSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (canMutate && !canMutate()) return;
    setSimError(null);

    if (!isMock && onTriggerLiveRun) {
      setIsSimulating(true);
      setSimProgress(35);
      try {
        await onTriggerLiveRun({
          name: formName,
          strategy: formStrategy === 'unfiltered_donchian' ? 'trend_breakout' : formStrategy,
          date_from: formDateFrom,
          date_to: formDateTo,
          slippage_bps: formSlippage,
          use_news_filter: formStrategy === 'unfiltered_donchian' ? false : formNewsFilter,
        });
        setIsSimulating(false);
        setIsModalOpen(false);
        setSimProgress(0);
      } catch (err) {
        setSimError(err instanceof Error ? err.message : 'Backtest simulation failed');
        setIsSimulating(false);
        setSimProgress(0);
      }
      return;
    }

    setIsSimulating(true);
    setSimProgress(15);

    const step1 = setTimeout(() => setSimProgress(45), 400);
    const step2 = setTimeout(() => setSimProgress(80), 900);
    const step3 = setTimeout(() => {
      setSimProgress(100);

      const runId = `bt_custom_${Date.now().toString().slice(-4)}`;
      const newSummary: BacktestSummary = {
        id: runId,
        name: formName,
        strategy: formStrategy,
        date_from: formDateFrom,
        date_to: formDateTo,
        initial_capital_paise: 100000000,
        final_equity_paise: 142600000,
        total_pnl_paise: 42600000,
        cagr_pct: 19.82,
        sharpe_ratio: 1.76,
        sortino_ratio: 2.25,
        max_drawdown_pct: -8.4,
        profit_factor: 1.88,
        win_rate_pct: 53.6,
        total_trades: 388,
        winning_trades: 208,
        losing_trades: 180,
        expectancy_r: 0.39,
        slippage_bps: formSlippage,
        taxes_and_charges_paise: 3620000,
        gates_passed: true,
      };

      const defaultFallback = mockBacktestDetails.bt_2y_production_v1;
      const newDetail: BacktestDetail = {
        ...newSummary,
        equity_curve: detail?.equity_curve?.length ? detail.equity_curve : defaultFallback.equity_curve,
        monthly_returns: detail?.monthly_returns?.length ? detail.monthly_returns : defaultFallback.monthly_returns,
        monte_carlo_bands: detail?.monte_carlo_bands?.length ? detail.monte_carlo_bands : defaultFallback.monte_carlo_bands,
        trade_log: detail?.trade_log?.length ? detail.trade_log : defaultFallback.trade_log,
        sensitivity: detail?.sensitivity?.length ? detail.sensitivity : defaultFallback.sensitivity,
      };

      onSaveNewRun?.(newSummary, newDetail);
      onSelectRun?.(runId);
      setIsSimulating(false);
      setIsModalOpen(false);
      setSimProgress(0);
    }, 1400);

    return () => {
      clearTimeout(step1);
      clearTimeout(step2);
      clearTimeout(step3);
    };
  };

  const tradeColumns: Column<BacktestTrade>[] = [
    {
      key: 'id',
      header: 'Trade ID',
      render: (t) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{t.id}</span>,
    },
    {
      key: 'symbol',
      header: 'Symbol',
      render: (t) => <strong>{t.symbol}</strong>,
    },
    {
      key: 'side',
      header: 'Side',
      render: (t) => (
        <Badge variant={t.side === 'BUY' ? 'buy' : 'sell'}>
          {t.side}
        </Badge>
      ),
    },
    {
      key: 'quantity',
      header: 'Qty',
      align: 'right',
      render: (t) => <span className="tnum">{t.quantity}</span>,
    },
    {
      key: 'entry_date',
      header: 'Entry Date',
      render: (t) => (
        <span className="tnum">
          {new Date(t.entry_date).toLocaleDateString('en-IN', { month: 'short', day: 'numeric', year: 'numeric' })}
        </span>
      ),
    },
    {
      key: 'exit_date',
      header: 'Exit Date',
      render: (t) => (
        <span className="tnum">
          {new Date(t.exit_date).toLocaleDateString('en-IN', { month: 'short', day: 'numeric', year: 'numeric' })}
        </span>
      ),
    },
    {
      key: 'entry_price',
      header: 'Entry (₹)',
      align: 'right',
      render: (t) => <span className="tnum">{t.entry_price}</span>,
    },
    {
      key: 'exit_price',
      header: 'Exit (₹)',
      align: 'right',
      render: (t) => <span className="tnum">{t.exit_price}</span>,
    },
    {
      key: 'pnl',
      header: 'PnL Booked',
      align: 'right',
      render: (t) => <PnlDisplay paise={t.pnl_paise} pct={t.pnl_pct} />,
    },
    {
      key: 'r_multiple',
      header: 'R-Mult',
      align: 'right',
      render: (t) => (
        <span className="tnum" style={{ color: t.r_multiple >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
          {t.r_multiple >= 0 ? `+${t.r_multiple.toFixed(2)}R` : `${t.r_multiple.toFixed(2)}R`}
        </span>
      ),
    },
    {
      key: 'exit_reason',
      header: 'Exit Catalyst',
      render: (t) => (
        <span
          className="tnum"
          style={{
            fontSize: '10px',
            padding: '2px 5px',
            borderRadius: 'var(--radius-xs)',
            backgroundColor:
              t.exit_reason === 'PROFIT_TARGET' || t.exit_reason === 'TARGET_HIT'
                ? 'var(--gain-subtle)'
                : t.exit_reason === 'NEWS_SHOCK_BREAKER' || t.exit_reason === 'STOP_LOSS'
                ? 'var(--loss-subtle)'
                : 'var(--bg-surface-elevated)',
            color:
              t.exit_reason === 'PROFIT_TARGET' || t.exit_reason === 'TARGET_HIT'
                ? 'var(--gain)'
                : t.exit_reason === 'NEWS_SHOCK_BREAKER' || t.exit_reason === 'STOP_LOSS'
                ? 'var(--loss)'
                : 'var(--text-secondary)',
            border: '1px solid var(--border-subtle)',
          }}
        >
          {t.exit_reason}
        </span>
      ),
    },
  ];

  const modalEl = isModalOpen ? (
    <div className="bt-modal-backdrop" onClick={() => !isSimulating && setIsModalOpen(false)}>
      <div className="bt-modal" onClick={(e) => e.stopPropagation()}>
        <div className="bt-modal__header">
          <span className="bt-modal__title">Configure Historical Simulation Run</span>
          <button
            type="button"
            className="bt-modal__close"
            onClick={() => !isSimulating && setIsModalOpen(false)}
          >
            &times;
          </button>
        </div>

        <form onSubmit={handleStartSimulation}>
          <div className="bt-modal__body">
            {simError && (
              <div style={{ marginBottom: 10, padding: '8px 10px', border: '1px solid var(--loss)', color: 'var(--loss)', fontSize: '11px', borderRadius: 'var(--radius-xs)' }}>
                {simError}
              </div>
            )}
            {isSimulating ? (
              <div className="sim-progress-box">
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', fontFamily: 'var(--font-mono)' }}>
                  <span>{isMock ? 'Simulating 500 Trading Days across NIFTY 50...' : 'Running production-parity simulation on backend...'}</span>
                  <span className="tnum">{simProgress}%</span>
                </div>
                <div className="sim-progress-bar">
                  <div className="sim-progress-fill" style={{ width: `${simProgress}%` }} />
                </div>
                <div style={{ fontSize: '10px', color: 'var(--text-muted)' }}>
                  Evaluating strategy signals, VWAP/ATR indicators, and Gate RC-01 through RC-11 checks.
                </div>
              </div>
            ) : (
              <>
                <div className="bt-form-group">
                  <label className="bt-form-label">Simulation Run Name</label>
                  <input
                    type="text"
                    className="bt-form-input"
                    value={formName}
                    onChange={(e) => setFormName(e.target.value)}
                    required
                  />
                </div>

                <div className="bt-form-group">
                  <label className="bt-form-label">Strategy Configuration</label>
                  <select
                    className="bt-form-select"
                    value={formStrategy}
                    onChange={(e) => setFormStrategy(e.target.value)}
                  >
                    <option value="all">All Active Strategies (Breakout + Mean Rev + PEAD)</option>
                    <option value="trend_breakout">Donchian 20-bar + VWAP Cross (Trend Breakout)</option>
                    <option value="mean_reversion">RSI Extreme Mean Reversion</option>
                    <option value="earnings_drift">Post-Earnings Drift (PEAD)</option>
                    {isMock && <option value="unfiltered_donchian">Pure Donchian (No LLM News Filter)</option>}
                  </select>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-3)' }}>
                  <div className="bt-form-group">
                    <label className="bt-form-label">Start Date</label>
                    <input
                      type="date"
                      className="bt-form-input"
                      value={formDateFrom}
                      onChange={(e) => setFormDateFrom(e.target.value)}
                      required
                    />
                  </div>
                  <div className="bt-form-group">
                    <label className="bt-form-label">End Date</label>
                    <input
                      type="date"
                      className="bt-form-input"
                      value={formDateTo}
                      onChange={(e) => setFormDateTo(e.target.value)}
                      required
                    />
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-3)' }}>
                  <div className="bt-form-group">
                    <label className="bt-form-label">Modelled Slippage (Bps)</label>
                    <input
                      type="number"
                      className="bt-form-input"
                      value={formSlippage}
                      onChange={(e) => setFormSlippage(Number(e.target.value))}
                      min={0}
                      max={20}
                      required
                    />
                  </div>
                  <div className="bt-form-group">
                    <label className="bt-form-label">LLM News-Shock Filter</label>
                    <select
                      className="bt-form-select"
                      value={formNewsFilter ? 'true' : 'false'}
                      onChange={(e) => setFormNewsFilter(e.target.value === 'true')}
                    >
                      <option value="true">Enabled (Gate RC-10 Active)</option>
                      <option value="false">Disabled (Raw Signals Only)</option>
                    </select>
                  </div>
                </div>
              </>
            )}
          </div>

          <div className="bt-modal__footer">
            <button
              type="button"
              className="v-header__kill-btn"
              style={{ color: 'var(--text-secondary)', borderColor: 'var(--border-subtle)' }}
              onClick={() => setIsModalOpen(false)}
              disabled={isSimulating}
            >
              CANCEL
            </button>
            <button
              type="submit"
              className="backtest-run-btn"
              disabled={isSimulating}
            >
              {isSimulating ? 'SIMULATING...' : 'START BACKTEST'}
            </button>
          </div>
        </form>
      </div>
    </div>
  ) : null;

  if (!isMock && runs.length === 0 && !detail) {
    return (
      <div className="panel">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="panel-title">Phase 7 Backtest Lab &amp; Equity Curves</span>
          {onTriggerLiveRun && (
            <button
              type="button"
              className="backtest-run-btn"
              onClick={() => setIsModalOpen(true)}
            >
              + RUN SIMULATION
            </button>
          )}
        </div>
        <div className="panel-body" style={{ padding: '32px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '12px' }}>
          No backtest runs stored in Postgres yet. Click <strong>+ RUN SIMULATION</strong> (up to 60 days) or run <code>scripts/run_backtest.py --save-db</code> for multi-year walk-forward backtests.
        </div>
        {modalEl}
      </div>
    );
  }

  return (
    <div className="v-backtest">
      {/* 1. Top Header Strip */}
      <div className="backtest-header">
        <div className="backtest-title-area">
          <div className="backtest-title">
            <span>Phase 7 Backtest Lab &amp; Equity Curves</span>
            <Badge variant="strategy">NIFTY 50 Constituents</Badge>
          </div>
          <div className="backtest-subtitle">
            Walk-forward simulation engine with strict {detail?.slippage_bps ?? formSlippage} bps slippage, STT/exchange taxes, and Gate RC-05 drawdown enforcement.
          </div>
        </div>

        {(isMock || Boolean(onTriggerLiveRun)) && (
          <div className="backtest-actions">
            <button
              type="button"
              className="backtest-run-btn"
              onClick={() => setIsModalOpen(true)}
              title="Configure and trigger a new historical simulation"
            >
              + RUN SIMULATION
            </button>
          </div>
        )}
      </div>

      {/* 2. Run Selector Chips */}
      <div className="run-selector-strip">
        {runs.map((r) => {
          const isActive = detail?.id === r.id;
          return (
            <div
              key={r.id}
              className={`run-chip ${isActive ? 'is-active' : ''}`}
              onClick={() => onSelectRun?.(r.id)}
            >
              <span className={`scorecard-gate-tag ${r.gates_passed ? 'pass' : 'fail'}`}>
                {r.gates_passed ? 'PASSED' : 'FAILED'}
              </span>
              <div className="run-chip__title">{r.name}</div>
              <div className="run-chip__meta tnum">
                Sharpe: {r.sharpe_ratio} · MDD: {r.max_drawdown_pct}% · CAGR: +{r.cagr_pct}%
              </div>
            </div>
          );
        })}
      </div>

      {/* 3. Executive Performance Scorecard */}
      {detail && (
        <div className="scorecard-grid">
          <div className="scorecard-card">
            <div className="scorecard-label">
              <span>Sharpe Ratio</span>
              <span className={`scorecard-gate-tag ${detail.sharpe_ratio >= 1.5 ? 'pass' : 'fail'}`}>
                {detail.sharpe_ratio >= 1.5 ? 'PASS' : 'FAIL'}
              </span>
            </div>
            <div className="scorecard-value tnum">{detail.sharpe_ratio.toFixed(2)}</div>
            <div className="scorecard-sub">
              Gate: &gt; 1.50 · Sortino: {detail.sortino_ratio.toFixed(2)}
            </div>
          </div>

          <div className="scorecard-card">
            <div className="scorecard-label">
              <span>Max Drawdown</span>
              <span className={`scorecard-gate-tag ${Math.abs(detail.max_drawdown_pct) <= 12.0 ? 'pass' : 'fail'}`}>
                {Math.abs(detail.max_drawdown_pct) <= 12.0 ? 'PASS' : 'FAIL'}
              </span>
            </div>
            <div className="scorecard-value tnum" style={{ color: 'var(--loss)' }}>
              {detail.max_drawdown_pct.toFixed(1)}%
            </div>
            <div className="scorecard-sub">
              Gate RC-05: &lt; 12.0% Hard Cap
            </div>
          </div>

          <div className="scorecard-card">
            <div className="scorecard-label">
              <span>Profit Factor</span>
              <span className={`scorecard-gate-tag ${detail.profit_factor >= 1.8 ? 'pass' : 'fail'}`}>
                {detail.profit_factor >= 1.8 ? 'PASS' : 'FAIL'}
              </span>
            </div>
            <div className="scorecard-value tnum">{detail.profit_factor.toFixed(2)}</div>
            <div className="scorecard-sub">
              Gate: &gt; 1.80 Target Baseline
            </div>
          </div>

          <div className="scorecard-card">
            <div className="scorecard-label">
              <span>CAGR &amp; Alpha</span>
              <span className={`scorecard-gate-tag ${alphaVsBenchPct >= 0 ? 'pass' : 'fail'}`}>
                ALPHA {alphaVsBenchPct >= 0 ? `+${alphaVsBenchPct.toFixed(1)}%` : `${alphaVsBenchPct.toFixed(1)}%`}
              </span>
            </div>
            <div className={`scorecard-value tnum ${detail.cagr_pct >= 0 ? 'gain' : 'loss'}`}>
              {detail.cagr_pct >= 0 ? `+${detail.cagr_pct.toFixed(2)}%` : `${detail.cagr_pct.toFixed(2)}%`}
            </div>
            <div className="scorecard-sub">
              NIFTY Index Baseline: {benchmarkReturnPct >= 0 ? `+${benchmarkReturnPct.toFixed(1)}%` : `${benchmarkReturnPct.toFixed(1)}%`}
            </div>
          </div>

          <div className="scorecard-card">
            <div className="scorecard-label">
              <span>Win Rate &amp; Trades</span>
              <span className="scorecard-gate-tag pass">{detail.win_rate_pct.toFixed(1)}%</span>
            </div>
            <div className="scorecard-value tnum">
              {detail.winning_trades}W <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>/ {detail.losing_trades}L</span>
            </div>
            <div className="scorecard-sub">
              Expectancy: {detail.expectancy_r >= 0 ? `+${detail.expectancy_r.toFixed(2)}R` : `${detail.expectancy_r.toFixed(2)}R`} · Total: {detail.total_trades}
            </div>
          </div>

          <div className="scorecard-card">
            <div className="scorecard-label">
              <span>Total PnL Booked</span>
              <span className={`scorecard-gate-tag ${detail.total_pnl_paise >= 0 ? 'pass' : 'fail'}`}>
                {detail.total_pnl_paise >= 0 ? 'NET GAIN' : 'NET LOSS'}
              </span>
            </div>
            <div className={`scorecard-value tnum ${detail.total_pnl_paise >= 0 ? 'gain' : 'loss'}`}>
              {paiseToInr(detail.total_pnl_paise)}
            </div>
            <div className="scorecard-sub">
              Friction: {paiseToInr(detail.taxes_and_charges_paise)} ({detail.slippage_bps} bps)
            </div>
          </div>
        </div>
      )}

      {/* 4. Sub-Tab Switcher */}
      <div className="backtest-tabs">
        <button
          type="button"
          className={`backtest-tab-btn ${activeTab === 'equity' ? 'is-active' : ''}`}
          onClick={() => setActiveTab('equity')}
        >
          EQUITY CURVE &amp; DRAWDOWN
        </button>
        <button
          type="button"
          className={`backtest-tab-btn ${activeTab === 'monthly' ? 'is-active' : ''}`}
          onClick={() => setActiveTab('monthly')}
        >
          MONTHLY RETURNS MATRIX
        </button>
        <button
          type="button"
          className={`backtest-tab-btn ${activeTab === 'monte_carlo' ? 'is-active' : ''}`}
          onClick={() => setActiveTab('monte_carlo')}
        >
          MONTE CARLO 1,000-ITERATION
        </button>
        <button
          type="button"
          className={`backtest-tab-btn ${activeTab === 'sensitivity' ? 'is-active' : ''}`}
          onClick={() => setActiveTab('sensitivity')}
        >
          PARAMETER SENSITIVITY
        </button>
        <button
          type="button"
          className={`backtest-tab-btn ${activeTab === 'trades' ? 'is-active' : ''}`}
          onClick={() => setActiveTab('trades')}
        >
          SIMULATED TRADE LOG ({detail?.trade_log?.length || 0})
        </button>
      </div>

      {/* 5. Sub-Tab Content Areas */}

      {/* Tab 1: Equity Curve & Drawdown */}
      {activeTab === 'equity' && (
        <div className="chart-panel">
          <div className="chart-header">
            <span className="chart-title">Strategy Equity vs NIFTY 50 Benchmark</span>
            <div className="chart-legend">
              <div className="legend-item">
                <span className="legend-color strategy" />
                <span>Strategy Equity (Warm Amber)</span>
              </div>
              <div className="legend-item">
                <span className="legend-color benchmark" />
                <span>NIFTY 50 Index Baseline</span>
              </div>
            </div>
          </div>

          <div
            className="svg-chart-container"
            onMouseLeave={() => setHoverIndex(null)}
          >
            <svg
              width="100%"
              height="100%"
              viewBox={`0 0 ${svgWidth} ${svgHeight}`}
              preserveAspectRatio="none"
              style={{ overflow: 'visible' }}
            >
              <defs>
                <linearGradient id="strategyGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#d29922" stopOpacity="0.22" />
                  <stop offset="100%" stopColor="#d29922" stopOpacity="0.01" />
                </linearGradient>
              </defs>

              {/* Grid Lines */}
              {[0.25, 0.5, 0.75].map((pct) => {
                const y = padY + pct * (svgHeight - padY * 2);
                return (
                  <line
                    key={pct}
                    x1={padX}
                    y1={y}
                    x2={svgWidth - padX}
                    y2={y}
                    stroke="var(--border-subtle)"
                    strokeDasharray="3 3"
                  />
                );
              })}

              {/* Benchmark Line */}
              <path
                d={benchmarkPath}
                fill="none"
                stroke="var(--neutral)"
                strokeWidth="1.5"
                strokeDasharray="4 4"
                opacity="0.8"
              />

              {/* Strategy Shaded Area */}
              <path d={strategyArea} fill="url(#strategyGrad)" />

              {/* Strategy Equity Line */}
              <path
                d={strategyPath}
                fill="none"
                stroke="var(--accent)"
                strokeWidth="2.5"
              />

              {/* Interactive Hover Crosshair */}
              {hoverIndex !== null && equityPoints[hoverIndex] && (
                <g>
                  <line
                    x1={getX(hoverIndex)}
                    y1={padY}
                    x2={getX(hoverIndex)}
                    y2={svgHeight - padY}
                    stroke="var(--text-secondary)"
                    strokeWidth="1"
                    strokeDasharray="2 2"
                  />
                  <circle
                    cx={getX(hoverIndex)}
                    cy={getY(equityPoints[hoverIndex].equity_paise)}
                    r="4"
                    fill="var(--accent)"
                    stroke="var(--bg-app)"
                    strokeWidth="2"
                  />
                  <circle
                    cx={getX(hoverIndex)}
                    cy={getY(equityPoints[hoverIndex].benchmark_paise)}
                    r="3.5"
                    fill="var(--neutral)"
                    stroke="var(--bg-app)"
                    strokeWidth="1.5"
                  />
                </g>
              )}

              {/* Transparent Hit-Test Rectangles */}
              {equityPoints.map((_, i) => {
                const x = getX(i);
                const stepWidth = (svgWidth - padX * 2) / Math.max(equityPoints.length, 1);
                return (
                  <rect
                    key={i}
                    x={x - stepWidth / 2}
                    y={0}
                    width={stepWidth}
                    height={svgHeight}
                    fill="transparent"
                    onMouseEnter={() => setHoverIndex(i)}
                    style={{ cursor: 'crosshair' }}
                  />
                );
              })}
            </svg>

            {/* Hover Tooltip Overlay */}
            {hoverIndex !== null && equityPoints[hoverIndex] && (
              <div
                style={{
                  position: 'absolute',
                  top: 10,
                  left: Math.min(Math.max(getX(hoverIndex) - 90, 10), svgWidth - 190),
                  backgroundColor: 'var(--bg-surface-elevated)',
                  border: '1px solid var(--accent-border)',
                  borderRadius: 'var(--radius-xs)',
                  padding: '6px 10px',
                  fontSize: '11px',
                  fontFamily: 'var(--font-mono)',
                  boxShadow: '0 4px 12px rgba(0,0,0,0.5)',
                  pointerEvents: 'none',
                }}
              >
                <div style={{ color: 'var(--text-muted)', marginBottom: 2 }}>
                  {equityPoints[hoverIndex].timestamp}
                </div>
                <div style={{ color: 'var(--accent)', fontWeight: 700 }}>
                  Strategy: {paiseToInr(equityPoints[hoverIndex].equity_paise)}
                </div>
                <div style={{ color: 'var(--neutral)' }}>
                  Benchmark: {paiseToInr(equityPoints[hoverIndex].benchmark_paise)}
                </div>
                <div style={{ color: 'var(--gain)', fontSize: '10px', marginTop: 2 }}>
                  Alpha: +{paiseToInr(equityPoints[hoverIndex].equity_paise - equityPoints[hoverIndex].benchmark_paise)}
                </div>
              </div>
            )}
          </div>

          {/* Underwater Drawdown Chart */}
          <div className="chart-header" style={{ marginTop: 'var(--space-2)' }}>
            <span className="chart-title">Underwater Portfolio Drawdown (% from Peak)</span>
            <div className="chart-legend">
              <div className="legend-item">
                <span className="legend-color drawdown" />
                <span>Drawdown Depth</span>
              </div>
              <div className="legend-item">
                <span style={{ width: 10, height: 1, borderTop: '1px dashed var(--loss)' }} />
                <span>RC-05 Cap (-12.0%)</span>
              </div>
            </div>
          </div>

          <div className="svg-drawdown-container">
            <svg
              width="100%"
              height="100%"
              viewBox={`0 0 ${svgWidth} ${ddHeight}`}
              preserveAspectRatio="none"
            >
              {/* 0% Baseline */}
              <line
                x1={padX}
                y1={padY}
                x2={svgWidth - padX}
                y2={padY}
                stroke="var(--border-subtle)"
                strokeWidth="1"
              />

              {/* -12% Hard Cap Limit Line */}
              <line
                x1={padX}
                y1={getDdY(-12.0)}
                x2={svgWidth - padX}
                y2={getDdY(-12.0)}
                stroke="var(--loss)"
                strokeWidth="1"
                strokeDasharray="4 4"
                opacity="0.8"
              />

              {/* Drawdown Area */}
              <path
                d={drawdownArea}
                fill="rgba(207, 34, 46, 0.18)"
              />

              {/* Drawdown Line */}
              <path
                d={equityPoints.map((p, i) => `${i === 0 ? 'M' : 'L'} ${getDdX(i).toFixed(1)} ${getDdY(p.drawdown_pct).toFixed(1)}`).join(' ')}
                fill="none"
                stroke="var(--loss)"
                strokeWidth="1.5"
              />
            </svg>
          </div>
        </div>
      )}

      {/* Tab 2: Monthly Returns Matrix */}
      {activeTab === 'monthly' && (
        <div className="chart-panel">
          <div className="chart-header">
            <span className="chart-title">Monthly Returns Heatmap Matrix (% Net)</span>
            <span className="tnum" style={{ fontSize: '11px', color: 'var(--gain)', fontWeight: 600 }}>
              {totalMonths > 0
                ? `${winningMonths} OF ${totalMonths} MONTHS PROFITABLE (${((winningMonths / totalMonths) * 100).toFixed(1)}% WINNING MONTHS)`
                : 'NO MONTHLY RETURNS RECORDED'}
            </span>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="heatmap-table">
              <thead>
                <tr>
                  <th style={{ textAlign: 'left' }}>Year</th>
                  <th>Jan</th>
                  <th>Feb</th>
                  <th>Mar</th>
                  <th>Apr</th>
                  <th>May</th>
                  <th>Jun</th>
                  <th>Jul</th>
                  <th>Aug</th>
                  <th>Sep</th>
                  <th>Oct</th>
                  <th>Nov</th>
                  <th>Dec</th>
                  <th style={{ color: 'var(--accent)' }}>Total</th>
                </tr>
              </thead>
              <tbody>
                {(monthYears.length ? monthYears : [new Date().getFullYear()]).map((year) => {
                  const months = Array.from({ length: 12 }, (_, i) => i + 1);
                  const yearReturns = monthlyList.filter((m) => m.year === year);
                  const yearTotal = yearReturns.reduce((acc, m) => acc + m.return_pct, 0);

                  return (
                    <tr key={year}>
                      <td style={{ textAlign: 'left', fontWeight: 700, color: 'var(--text-primary)' }}>
                        {year}
                      </td>
                      {months.map((m) => {
                        const rec = yearReturns.find((r) => r.month === m);
                        const val = rec ? rec.return_pct : 0;
                        const cellClass =
                          val >= 2.5
                            ? 'gain-high'
                            : val > 0
                            ? 'gain-mid'
                            : val <= -2.0
                            ? 'loss-high'
                            : val < 0
                            ? 'loss-small'
                            : 'neutral';

                        return (
                          <td key={m}>
                            <span className={`heatmap-cell ${cellClass} tnum`}>
                              {val > 0 ? `+${val.toFixed(2)}%` : val < 0 ? `${val.toFixed(2)}%` : '0.00%'}
                            </span>
                          </td>
                        );
                      })}
                      <td style={{ fontWeight: 700 }}>
                        <span
                          className={`heatmap-cell ${yearTotal >= 0 ? 'gain-high' : 'loss-high'} tnum`}
                          style={{ color: yearTotal >= 0 ? 'var(--accent)' : 'var(--loss)' }}
                        >
                          {yearTotal >= 0 ? `+${yearTotal.toFixed(2)}%` : `${yearTotal.toFixed(2)}%`}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 3: Monte Carlo 1,000-Iteration Analysis */}
      {activeTab === 'monte_carlo' && (
        <div className="chart-panel">
          <div className="chart-header">
            <span className="chart-title">Monte Carlo 1,000-Iteration Confidence Intervals</span>
            <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
              Trade Order Reshuffling &amp; Random Walk Permutations
            </span>
          </div>

          <div className="monte-carlo-summary">
            <div className="monte-carlo-box">
              <span className="monte-carlo-box__pct">95TH PERCENTILE (BEST 5%)</span>
              <span className="monte-carlo-box__val tnum" style={{ color: 'var(--gain)' }}>
                {paiseToInr(lastMcBand ? lastMcBand.p95_paise : initialCap)}
              </span>
              <span className="monte-carlo-box__sub">
                {pctFromCap(lastMcBand ? lastMcBand.p95_paise : initialCap) >= 0 ? '+' : ''}
                {pctFromCap(lastMcBand ? lastMcBand.p95_paise : initialCap).toFixed(1)}% Total Return
              </span>
            </div>
            <div className="monte-carlo-box">
              <span className="monte-carlo-box__pct">75TH PERCENTILE</span>
              <span className="monte-carlo-box__val tnum">
                {paiseToInr(lastMcBand ? lastMcBand.p75_paise : initialCap)}
              </span>
              <span className="monte-carlo-box__sub">
                {pctFromCap(lastMcBand ? lastMcBand.p75_paise : initialCap) >= 0 ? '+' : ''}
                {pctFromCap(lastMcBand ? lastMcBand.p75_paise : initialCap).toFixed(1)}% Total Return
              </span>
            </div>
            <div className="monte-carlo-box" style={{ borderColor: 'var(--accent)' }}>
              <span className="monte-carlo-box__pct" style={{ color: 'var(--accent)' }}>50TH PERCENTILE (MEDIAN)</span>
              <span className="monte-carlo-box__val tnum" style={{ color: 'var(--accent)' }}>
                {paiseToInr(lastMcBand ? lastMcBand.p50_paise : initialCap)}
              </span>
              <span className="monte-carlo-box__sub">
                {pctFromCap(lastMcBand ? lastMcBand.p50_paise : initialCap) >= 0 ? '+' : ''}
                {pctFromCap(lastMcBand ? lastMcBand.p50_paise : initialCap).toFixed(1)}% Total Return
              </span>
            </div>
            <div className="monte-carlo-box">
              <span className="monte-carlo-box__pct">25TH PERCENTILE</span>
              <span className="monte-carlo-box__val tnum">
                {paiseToInr(lastMcBand ? lastMcBand.p25_paise : initialCap)}
              </span>
              <span className="monte-carlo-box__sub">
                {pctFromCap(lastMcBand ? lastMcBand.p25_paise : initialCap) >= 0 ? '+' : ''}
                {pctFromCap(lastMcBand ? lastMcBand.p25_paise : initialCap).toFixed(1)}% Total Return
              </span>
            </div>
            <div className="monte-carlo-box">
              <span className="monte-carlo-box__pct">5TH PERCENTILE (WORST 5%)</span>
              <span
                className="monte-carlo-box__val tnum"
                style={{ color: (lastMcBand?.p05_paise ?? initialCap) >= initialCap ? 'var(--gain)' : 'var(--loss)' }}
              >
                {paiseToInr(lastMcBand ? lastMcBand.p05_paise : initialCap)}
              </span>
              <span className="monte-carlo-box__sub">
                {pctFromCap(lastMcBand ? lastMcBand.p05_paise : initialCap) >= 0 ? '+' : ''}
                {pctFromCap(lastMcBand ? lastMcBand.p05_paise : initialCap).toFixed(1)}% Return
              </span>
            </div>
          </div>

          <div className="svg-chart-container" style={{ height: 240 }}>
            <svg
              width="100%"
              height="100%"
              viewBox={`0 0 ${mcWidth} ${mcHeight}`}
              preserveAspectRatio="none"
            >
              {/* Outer 90% Confidence Ribbon (5th - 95th) */}
              <path d={mcOuterBand} fill="rgba(210, 153, 34, 0.08)" />

              {/* Inner 50% Confidence Ribbon (25th - 75th) */}
              <path d={mcInnerBand} fill="rgba(210, 153, 34, 0.16)" />

              {/* 50th Median Line */}
              <path
                d={mcMedianLine}
                fill="none"
                stroke="var(--accent)"
                strokeWidth="2"
              />

              {/* Initial Capital Baseline */}
              <line
                x1={padX}
                y1={getMcY(initialCap)}
                x2={mcWidth - padX}
                y2={getMcY(initialCap)}
                stroke="var(--neutral)"
                strokeDasharray="4 4"
                strokeWidth="1"
              />
            </svg>
          </div>
        </div>
      )}

      {/* Tab 4: Parameter Sensitivity */}
      {activeTab === 'sensitivity' && (
        <div className="chart-panel">
          <div className="chart-header">
            <span className="chart-title">Parameter Robustness Plateau (Anti-Overfitting Verification)</span>
            <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>
              Smooth plateaus confirm strategy is NOT overfitted to curve edges
            </span>
          </div>

          <div className="sensitivity-grid">
            {detail?.sensitivity?.map((s) => {
              const bestSharpe = s.values.length ? Math.max(...s.values.map((x) => x.sharpe)) : null;
              return (
                <div key={s.parameter} className="sensitivity-card">
                  <div className="sensitivity-title">{s.parameter}</div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {s.values.map((v) => {
                      const isOptimal = bestSharpe !== null && v.sharpe === bestSharpe;
                      return (
                        <div key={v.value} className={`sensitivity-row ${isOptimal ? 'is-optimal' : ''}`}>
                          <span>
                            <strong>{v.value}</strong> {isOptimal && <span style={{ color: 'var(--accent)', fontSize: '9px' }}>[OPTIMAL]</span>}
                          </span>
                          <span>Sharpe: <strong>{v.sharpe}</strong></span>
                          <span style={{ color: 'var(--gain)' }}>{v.cagr >= 0 ? `+${v.cagr}%` : `${v.cagr}%`}</span>
                          <span style={{ color: 'var(--loss)' }}>{v.max_dd}%</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Tab 5: Simulated Trades Log */}
      {activeTab === 'trades' && (
        <div className="chart-panel">
          <div className="trades-filter-strip">
            <input
              type="text"
              className="trades-filter-input"
              placeholder="Filter by symbol or trade ID..."
              value={tradeSearch}
              onChange={(e) => setTradeSearch(e.target.value)}
            />

            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
              <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Exit Catalyst:</span>
              {[
                'ALL',
                ...Array.from(
                  new Set(
                    tradeLog.length
                      ? tradeLog.map((t) => t.exit_reason)
                      : ['TRAIL_STOP', 'PROFIT_TARGET', 'SQUARE_OFF_1515', 'NEWS_SHOCK_BREAKER']
                  )
                ),
              ].map((reason) => (
                <button
                  key={reason}
                  type="button"
                  className={`activity-stream__filter-btn ${exitReasonFilter === reason ? 'is-active' : ''}`}
                  onClick={() => setExitReasonFilter(reason)}
                >
                  {reason}
                </button>
              ))}
            </div>
          </div>

          <div style={{ padding: 0 }}>
            <DenseTable
              columns={tradeColumns}
              data={filteredTrades}
              rowKey={(t) => t.id}
              emptyMessage="No simulated trades match the selected filter."
            />
          </div>
        </div>
      )}

      {modalEl}
    </div>
  );
}
