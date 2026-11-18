import { useState } from 'react';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { Icon } from '../components/common/Icon';
import type { RiskMetricsResponse, RiskGateCheck, PortfolioSummary } from '../types/api';
import { paiseToInr } from '../utils/format';
import { isMockApiMode } from '../utils/operatorAuth';
import { mockRiskMetrics } from '../mocks/fixtures';
import './RiskView.css';

interface RiskViewProps {
  riskMetrics?: RiskMetricsResponse;
  onUpdateRiskMetrics?: (metrics: RiskMetricsResponse) => void;
  canMutate?: () => boolean;
  portfolio?: PortfolioSummary;
}

type GateFilter = 'ALL' | 'PASS' | 'WARNING' | 'BREACHED';

export function RiskView({
  riskMetrics: initialMetrics,
  onUpdateRiskMetrics,
  canMutate,
  portfolio,
}: RiskViewProps) {
  const isMock = isMockApiMode();
  const [localMetrics, setLocalMetrics] = useState<RiskMetricsResponse | null>(null);
  const metrics = initialMetrics ?? localMetrics ?? (isMock ? mockRiskMetrics : undefined);
  const [gateFilter, setGateFilter] = useState<GateFilter>('ALL');
  const [search, setSearch] = useState('');
  const [showKillModal, setShowKillModal] = useState(false);
  const [drillReason, setDrillReason] = useState('Quarterly Failure Drill #4: Kill-Switch Verification');
  const [toast, setToast] = useState<string | null>(null);

  if (!metrics) {
    return (
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Risk Engine &amp; Autonomous Safety Gates</span>
        </div>
        <div className="panel-body" style={{ padding: '32px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '12px' }}>
          Live risk telemetry endpoint (<code>/api/v1/risk/metrics</code>) is not yet available from the backend. Autonomous risk gates continue to be enforced inside the bot tick engine.
        </div>
      </div>
    );
  }

  const totalEquity = portfolio?.total_equity_paise ?? 0;
  const dynamicVaR = paiseToInr(Math.round(totalEquity * (metrics.var_95_1d_pct / 100)));

  const updateMetrics = (newMetrics: RiskMetricsResponse): boolean => {
    if (canMutate && !canMutate()) return false;
    setLocalMetrics(newMetrics);
    onUpdateRiskMetrics?.(newMetrics);
    return true;
  };

  // Drills
  const handleTriggerKillSwitch = () => {
    const updatedGates = metrics.gates.map((g) => ({
      ...g,
      status: 'BREACHED' as const,
      current: 'HALTED BY OPERATOR',
    }));

    const halted: RiskMetricsResponse = {
      ...metrics,
      halt_triggered: true,
      gates: updatedGates,
    };

    if (!updateMetrics(halted)) {
      setShowKillModal(false);
      return;
    }
    setShowKillModal(false);
    setToast('EMERGENCY HALT TRIGGERED: Dispatched Telegram /kill. Trading ticks halted.');
    setTimeout(() => setToast(null), 6000);
  };

  const handleResumeSystem = () => {
    const restored: RiskMetricsResponse = {
      ...mockRiskMetrics,
      halt_triggered: false,
    };
    if (!updateMetrics(restored)) return;
    setToast('SYSTEM RESUMED: Bot trading disarmed from emergency halt. All 11 gates active.');
    setTimeout(() => setToast(null), 5000);
  };

  const handleSimulateStaleQuote = () => {
    const updatedGates = metrics.gates.map((g) =>
      g.id === 'RC-07'
        ? {
            ...g,
            status: 'BREACHED' as const,
            current: '142s latency (Exceeds 90s)',
          }
        : g
    );
    if (!updateMetrics({ ...metrics, gates: updatedGates })) return;
    setToast('DRILL: Simulated stale quotes (>90s). Gate RC-07 tripped! Blocking new order entries.');
    setTimeout(() => setToast(null), 5000);
  };

  const handleSimulateDrawdownBreaker = () => {
    const updatedGates = metrics.gates.map((g) =>
      g.id === 'RC-05'
        ? {
            ...g,
            status: 'BREACHED' as const,
            current: '-2.15% (Breached 2.0% Cap)',
          }
        : g
    );
    if (!updateMetrics({
      ...metrics,
      daily_drawdown_pct: 2.15,
      gates: updatedGates,
    })) return;
    setToast('DRILL: Simulated Daily Drawdown Breaker (>2.0%). Gate RC-05 tripped! Intraday entries locked.');
    setTimeout(() => setToast(null), 5000);
  };

  const handleResetDrills = () => {
    if (!updateMetrics(mockRiskMetrics)) return;
    setToast('Risk drill reset. Restored default production gate parameters.');
    setTimeout(() => setToast(null), 4000);
  };

  // Filter gates
  const q = search.toLowerCase();
  const filteredGates = metrics.gates.filter((g) => {
    const matchesFilter = gateFilter === 'ALL' || g.status === gateFilter;
    const matchesSearch =
      g.id.toLowerCase().includes(q) ||
      g.name.toLowerCase().includes(q) ||
      g.description.toLowerCase().includes(q);
    return matchesFilter && matchesSearch;
  });

  const columns: Column<RiskGateCheck>[] = [
    {
      key: 'id',
      header: 'ID',
      width: '80px',
      render: (r) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{r.id}</span>,
    },
    {
      key: 'name',
      header: 'Risk Engine Gate',
      render: (r) => <strong>{r.name}</strong>,
    },
    {
      key: 'limit',
      header: 'Configured Limit',
      render: (r) => <span className="tnum">{r.limit}</span>,
    },
    {
      key: 'current',
      header: 'Current Exposure',
      render: (r) => (
        <span
          className="tnum"
          style={{
            fontWeight: 600,
            color: r.status === 'BREACHED' ? 'var(--loss)' : r.status === 'WARNING' ? 'var(--warning)' : 'var(--text-primary)',
          }}
        >
          {r.current}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      align: 'center',
      width: '110px',
      render: (r) => (
        <Badge variant={r.status === 'PASS' ? 'approved' : r.status === 'WARNING' ? 'warning' : 'rejected'}>
          {r.status}
        </Badge>
      ),
    },
    {
      key: 'description',
      header: 'Rule Definition & Master Plan Mapping',
      render: (r) => <span style={{ color: 'var(--text-secondary)' }}>{r.description}</span>,
    },
  ];

  return (
    <div className="v-risk-view">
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

      {/* Emergency Halt Alert Banner */}
      {metrics.halt_triggered && (
        <div className="v-risk-halt-banner">
          <div className="v-risk-halt-title">
            <span>🚨</span>
            <span>CIRCUIT BREAKER ENGAGED: BOT TRADING IS HALTED</span>
          </div>
          <button
            type="button"
            className="v-btn-resume-system"
            onClick={handleResumeSystem}
          >
            DISARM &amp; RESUME BOT
          </button>
        </div>
      )}

      {/* 1. Top Risk Budget KPI Grid */}
      <div className="v-risk-kpi-grid">
        <div className="v-risk-kpi-card">
          <span className="v-risk-kpi-label">Gross Portfolio Leverage</span>
          <div className="v-risk-kpi-val tnum">
            {metrics.gross_leverage.toFixed(2)}x
          </div>
          <div className="v-risk-mini-bar-bg">
            <div
              className="v-risk-mini-bar-fill"
              style={{
                width: `${Math.min((metrics.gross_leverage / metrics.max_leverage_cap) * 100, 100)}%`,
                backgroundColor: 'var(--accent)',
              }}
            />
          </div>
          <span className="v-risk-kpi-sub tnum">Max Allowed Cap: {metrics.max_leverage_cap.toFixed(1)}x</span>
        </div>

        <div className="v-risk-kpi-card">
          <span className="v-risk-kpi-label">Daily Drawdown Breaker</span>
          <div
            className="v-risk-kpi-val tnum"
            style={{ color: metrics.daily_drawdown_pct >= metrics.daily_loss_limit_pct ? 'var(--loss)' : 'var(--gain)' }}
          >
            {metrics.daily_drawdown_pct > 0 ? `-${metrics.daily_drawdown_pct.toFixed(2)}%` : '0.00%'}
          </div>
          <div className="v-risk-mini-bar-bg">
            <div
              className="v-risk-mini-bar-fill"
              style={{
                width: `${Math.min((metrics.daily_drawdown_pct / metrics.daily_loss_limit_pct) * 100, 100)}%`,
                backgroundColor: metrics.daily_drawdown_pct >= metrics.daily_loss_limit_pct ? 'var(--loss)' : 'var(--gain)',
              }}
            />
          </div>
          <span className="v-risk-kpi-sub tnum">Halt Limit: 2.00% SOD Equity</span>
        </div>

        <div className="v-risk-kpi-card">
          <span className="v-risk-kpi-label">Max Peak Drawdown</span>
          <div className="v-risk-kpi-val tnum" style={{ color: 'var(--text-primary)' }}>
            {metrics.peak_drawdown_pct.toFixed(2)}%
          </div>
          <div className="v-risk-mini-bar-bg">
            <div
              className="v-risk-mini-bar-fill"
              style={{
                width: `${Math.min((metrics.peak_drawdown_pct / metrics.max_drawdown_limit_pct) * 100, 100)}%`,
                backgroundColor: 'var(--warning)',
              }}
            />
          </div>
          <span className="v-risk-kpi-sub tnum">All-Time Circuit Breaker: 8.00%</span>
        </div>

        <div className="v-risk-kpi-card">
          <span className="v-risk-kpi-label">Correlated Beta (NIFTY)</span>
          <div className="v-risk-kpi-val tnum">
            {metrics.portfolio_beta.toFixed(2)}β
          </div>
          <span className="v-risk-kpi-sub tnum">Target Band: 0.80 - 1.20β</span>
        </div>

        <div className="v-risk-kpi-card">
          <span className="v-risk-kpi-label">Parametric 95% 1D VaR</span>
          <div className="v-risk-kpi-val tnum" style={{ color: 'var(--warning)' }}>
            {metrics.var_95_1d_pct.toFixed(2)}%
          </div>
          <span className="v-risk-kpi-sub tnum">Value at Risk: {dynamicVaR} (1 day)</span>
        </div>
      </div>

      {/* 2. Middle Split: Sector Concentration vs 30% Cap & Safety Drill Center */}
      <div className="v-risk-split-grid">
        {/* Sector Exposure Panel */}
        <div className="panel">
          <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span className="panel-title">Sector Allocation vs 30.0% Concentration Cap</span>
            <span className="tnum" style={{ color: 'var(--text-muted)' }}>NIFTY 50 Universe Risk Safeguard</span>
          </div>
          <div className="panel-body">
            {metrics.sector_exposures.map((sec) => {
              const isOverCap = sec.exposure_pct > sec.limit_pct;
              const isWarning = sec.exposure_pct >= sec.limit_pct * 0.8;
              let barColor = 'var(--accent)';
              if (sec.sector.includes('Cash')) barColor = 'var(--text-muted)';
              else if (isOverCap) barColor = 'var(--loss)';
              else if (isWarning) barColor = 'var(--warning)';

              return (
                <div key={sec.sector} className="v-sector-item">
                  <div className="v-sector-header">
                    <span className="v-sector-name">{sec.sector}</span>
                    <span className="v-sector-pct tnum">
                      {sec.exposure_pct.toFixed(1)}% / {sec.limit_pct.toFixed(0)}%
                    </span>
                  </div>
                  <div className="v-sector-bar-wrap">
                    {!sec.sector.includes('Cash') && <div className="v-sector-cap-marker" title="30% Hard Cap" />}
                    <div
                      className="v-sector-bar-fill"
                      style={{
                        width: `${Math.min(sec.exposure_pct, 100)}%`,
                        backgroundColor: barColor,
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Failure Drill & Kill Switch Console */}
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">Safety Drill &amp; Kill-Switch Controls</span>
            <span className="tnum" style={{ color: 'var(--warning)' }}>TELEGRAM 2FA INTEGRATED</span>
          </div>
          <div className="panel-body v-drill-panel">
            <p className="v-drill-desc">
              Test and verify autonomous circuit breakers without risking capital. The Master Plan (Section 10) mandates running quarterly failure drills to ensure risk halts disarm trading within 500ms.
            </p>

            <div className="v-drill-actions">
              {isMock ? (
                <>
                  <button
                    type="button"
                    className="v-btn-drill-kill flex items-center gap-2"
                    onClick={() => setShowKillModal(true)}
                  >
                    <Icon name="shield" size={13} />
                    <span>DISPATCH TELEGRAM /kill HALT</span>
                    <span className="tnum">[EMERGENCY]</span>
                  </button>

                  <button
                    type="button"
                    className="v-btn-drill"
                    onClick={handleSimulateStaleQuote}
                  >
                    <span>Simulate Stale Market Quote (&gt;90s)</span>
                    <span className="tnum">Trip RC-07 →</span>
                  </button>

                  <button
                    type="button"
                    className="v-btn-drill"
                    onClick={handleSimulateDrawdownBreaker}
                  >
                    <span>Simulate Daily Drawdown Breaker (&gt;2.0%)</span>
                    <span className="tnum">Trip RC-05 →</span>
                  </button>

                  <button
                    type="button"
                    className="v-btn-drill-reset"
                    onClick={handleResetDrills}
                  >
                    ↺ Reset All Safety Drills to Clean Production State
                  </button>
                </>
              ) : (
                <div style={{ fontSize: '12px', color: 'var(--text-muted)', padding: '8px 0' }}>
                  Interactive failure drills are disabled in live paper-trading mode. Use Telegram <code>/kill</code> or <code>/resume</code> to control the live engine halt state.
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* 3. The 11 Autonomous Safety Gates Table */}
      <div className="panel">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <span className="panel-title">Autonomous Safety Gates (11 Verifications)</span>
            <Badge variant="approved">ALL ENFORCED</Badge>
          </div>
          <input
            type="text"
            placeholder="Search risk gates..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{
              backgroundColor: 'var(--bg-app)',
              border: '1px solid var(--border-subtle)',
              color: 'var(--text-primary)',
              padding: '4px 8px',
              fontFamily: 'var(--font-mono)',
              fontSize: '11px',
              borderRadius: '2px',
              width: '200px',
            }}
          />
        </div>

        <div className="panel-body" style={{ padding: 0 }}>
          <div style={{ padding: '8px 12px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', gap: '6px' }}>
            {(['ALL', 'PASS', 'WARNING', 'BREACHED'] as GateFilter[]).map((f) => (
              <button
                key={f}
                type="button"
                className={`v-gate-filter-btn ${gateFilter === f ? 'is-active' : ''}`}
                onClick={() => setGateFilter(f)}
              >
                {f}
              </button>
            ))}
          </div>

          <DenseTable
            columns={columns}
            data={filteredGates}
            rowKey={(r) => r.id}
            emptyMessage="No risk gates matched your search."
          />
        </div>
      </div>

      {/* Emergency Kill-Switch Drill Modal */}
      {showKillModal && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.75)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
            backdropFilter: 'blur(3px)',
          }}
          onClick={() => setShowKillModal(false)}
        >
          <div
            style={{
              backgroundColor: 'var(--bg-surface)',
              border: '1px solid var(--loss-border)',
              borderRadius: '2px',
              width: '460px',
              maxWidth: '95vw',
              padding: '20px',
              display: 'flex',
              flexDirection: 'column',
              gap: '14px',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong style={{ color: 'var(--loss)', fontSize: '14px', letterSpacing: '0.04em' }}>
                CONFIRM EMERGENCY KILL-SWITCH
              </strong>
              <button
                type="button"
                onClick={() => setShowKillModal(false)}
                style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
              >
                ✕
              </button>
            </div>

            <p style={{ fontSize: '12px', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
              This will dispatch the emergency <strong>Telegram /kill</strong> command. All active market ticks will be blocked, pending orders will be revoked, and the bot will enter a hard locked <strong>HALTED</strong> state until manually disarmed by the operator.
            </p>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label style={{ fontSize: '11px', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
                Audit Reason (Telegram Log)
              </label>
              <input
                type="text"
                value={drillReason}
                onChange={(e) => setDrillReason(e.target.value)}
                style={{
                  backgroundColor: 'var(--bg-app)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                  padding: '6px 10px',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12px',
                  borderRadius: '2px',
                }}
              />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '6px' }}>
              <button
                type="button"
                onClick={() => setShowKillModal(false)}
                style={{
                  background: 'transparent',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-secondary)',
                  padding: '6px 12px',
                  borderRadius: '2px',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '11px',
                  cursor: 'pointer',
                }}
              >
                Abort
              </button>
              <button
                type="button"
                onClick={handleTriggerKillSwitch}
                style={{
                  backgroundColor: 'var(--loss)',
                  border: '1px solid var(--loss)',
                  color: '#ffffff',
                  padding: '6px 14px',
                  borderRadius: '2px',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '11px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  letterSpacing: '0.04em',
                }}
              >
                EXECUTE /kill HALT
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
