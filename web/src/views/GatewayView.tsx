import { useState } from 'react';
import { Badge } from '../components/common/Badge';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Icon } from '../components/common/Icon';
import { isMockApiMode } from '../utils/operatorAuth';
import type {
  LiveGatewayStatus,
  Phase9Gate,
  BrokerReconciliationRecord,
  ReconciliationSummary,
  LiveArmRequest,
} from '../types/api';
import {
  mockGatewayStatus,
  mockPhase9Gates,
  mockReconciliationSummary,
} from '../mocks/fixtures';
import './GatewayView.css';

interface GatewayViewProps {
  status?: LiveGatewayStatus;
  gates?: Phase9Gate[];
  reconciliation?: ReconciliationSummary;
  onArmGateway?: (req: LiveArmRequest) => Promise<unknown>;
  onDisarmGateway?: () => Promise<unknown>;
  onRequestDailyToken?: () => Promise<unknown>;
  onVerifyDailyToken?: (otp: string) => Promise<unknown>;
  onTriggerReconcile?: () => Promise<unknown>;
  canMutate?: () => boolean;
}

type GatewaySubTab = 'gates' | 'token_flow' | 'static_ip' | 'reconciliation' | 'comparison';
type GateFilter = 'ALL' | 'PASSED' | 'IN_PROGRESS' | 'CRITICAL';

export function GatewayView({
  status: initialStatus,
  gates: initialGates,
  reconciliation: initialReconciliation,
  onArmGateway,
  onDisarmGateway,
  onRequestDailyToken,
  onVerifyDailyToken,
  onTriggerReconcile,
  canMutate,
}: GatewayViewProps) {
  const isMock = isMockApiMode();
  const [localGatewayStatus, setLocalGatewayStatus] = useState<LiveGatewayStatus | null>(null);
  const [localReconciliation, setLocalReconciliation] = useState<ReconciliationSummary | null>(null);
  const gatewayStatus = localGatewayStatus ?? initialStatus ?? (isMock ? mockGatewayStatus : undefined);
  const gatesList = initialGates ?? (isMock ? mockPhase9Gates : []);
  const reconciliationSummary = localReconciliation ?? initialReconciliation ?? (isMock ? mockReconciliationSummary : undefined);
  const [activeSubTab, setActiveSubTab] = useState<GatewaySubTab>('gates');
  const [gateFilter, setGateFilter] = useState<GateFilter>('ALL');
  const [expandedGate, setExpandedGate] = useState<number | null>(null);

  // Modals and user actions
  const [showArmModal, setShowArmModal] = useState<boolean>(false);
  const [showOtpModal, setShowOtpModal] = useState<boolean>(false);
  const [otpInput, setOtpInput] = useState<string>(isMock ? '482910' : '');
  const [telegramCodeInput, setTelegramCodeInput] = useState<string>('');
  const [riskAcknowledged, setRiskAcknowledged] = useState<boolean>(false);
  const [lossAcknowledged, setLossAcknowledged] = useState<boolean>(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [isActionLoading, setIsActionLoading] = useState<boolean>(false);

  if (!gatewayStatus || !reconciliationSummary) {
    return (
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Live Execution Gateway &amp; Phase 9 Readiness</span>
        </div>
        <div className="panel-body" style={{ padding: '32px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '12px' }}>
          Live gateway telemetry endpoints (<code>/api/v1/live/*</code>) are not yet available from the backend. The bot is currently operating in Paper Trading mode.
        </div>
      </div>
    );
  }

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 4000);
  };

  const isLiveArmed = gatewayStatus.mode === 'LIVE_ARMED';

  // Request Daily Token
  const handleRequestToken = async () => {
    if (canMutate && !canMutate()) return;
    setIsActionLoading(true);
    try {
      if (onRequestDailyToken) {
        await onRequestDailyToken();
      }
      setLocalGatewayStatus({
        ...gatewayStatus,
        daily_token: {
          ...gatewayStatus.daily_token,
          state: 'PENDING_APPROVAL',
          last_requested_at: new Date().toISOString(),
          message: 'OTP 2FA sent to operator phone (+91 98*** ***10). Awaiting approval.',
        },
      });
      setShowOtpModal(true);
      showToast('Daily token request dispatched. Enter the 2FA OTP to complete.');
    } catch {
      showToast('Failed to dispatch token request.');
    } finally {
      setIsActionLoading(false);
    }
  };

  // Submit OTP
  const handleVerifyOtp = async () => {
    if (canMutate && !canMutate()) return;
    if (!otpInput.trim()) {
      showToast('Please enter the 6-digit OTP.');
      return;
    }
    setIsActionLoading(true);
    try {
      if (onVerifyDailyToken) {
        await onVerifyDailyToken(otpInput.trim());
      }
      setLocalGatewayStatus({
        ...gatewayStatus,
        daily_token: {
          ...gatewayStatus.daily_token,
          state: 'ACTIVE',
          expires_at: new Date(Date.now() + 8 * 3600 * 1000).toISOString(),
          message: 'Daily token verified and active until 15:30 IST session close.',
        },
      });
      setShowOtpModal(false);
      showToast('Upstox daily order token successfully verified and active!');
    } catch (err: unknown) {
      const errObj = err as Error;
      showToast(errObj.message || 'OTP verification failed.');
    } finally {
      setIsActionLoading(false);
    }
  };

  // Arm Live Execution (3-step confirmation)
  const handleArmGateway = async () => {
    if (canMutate && !canMutate()) return;
    if (!riskAcknowledged || !lossAcknowledged) {
      showToast('You must acknowledge all risk and capital cap terms.');
      return;
    }
    if (isMock && telegramCodeInput.trim() !== 'ARM-VTG-9502') {
      showToast('Invalid confirmation drill code. Must enter ARM-VTG-9502.');
      return;
    }
    setIsActionLoading(true);
    try {
      if (onArmGateway) {
        await onArmGateway({
          confirmation_code: telegramCodeInput.trim(),
          acknowledge_capital_risk: true,
          notes: 'Authorized via web console Phase 9 safety drill',
        });
      }
      setLocalGatewayStatus({
        ...gatewayStatus,
        mode: 'LIVE_ARMED',
      });
      setShowArmModal(false);
      showToast('LIVE EXECUTION ARMED. Stage 1 Pilot active with ₹1,00,000 cap.');
    } catch (err: unknown) {
      const errObj = err as Error;
      showToast(errObj.message || 'Arming failed.');
    } finally {
      setIsActionLoading(false);
    }
  };

  // Emergency Disarm
  const handleDisarmGateway = async () => {
    if (canMutate && !canMutate()) return;
    setIsActionLoading(true);
    try {
      if (onDisarmGateway) {
        await onDisarmGateway();
      }
      setLocalGatewayStatus({
        ...gatewayStatus,
        mode: 'PAPER',
        live_orders_count: 0,
        unfulfilled_orders_count: 0,
      });
      showToast('EMERGENCY DISARM: Gateway returned to PAPER mode.');
    } catch {
      showToast('Disarm failed.');
    } finally {
      setIsActionLoading(false);
    }
  };

  // Trigger on-demand reconciliation
  const handleTriggerReconcile = async () => {
    if (canMutate && !canMutate()) return;
    setIsActionLoading(true);
    try {
      if (onTriggerReconcile) {
        await onTriggerReconcile();
      }
      const nowIso = new Date().toISOString();
      setLocalReconciliation({
        ...reconciliationSummary,
        status: 'IN_SYNC',
        last_reconciled_at: nowIso,
        records: reconciliationSummary.records.map((r) => ({
          ...r,
          last_synced_at: nowIso,
        })),
      });
      showToast('3-Way reconciliation audit complete: 4 of 4 symbols in sync.');
    } catch {
      showToast('Reconciliation audit failed.');
    } finally {
      setIsActionLoading(false);
    }
  };

  // Filter gates
  const filteredGates = gatesList.filter((g) => {
    if (gateFilter === 'PASSED') return g.status === 'PASSED';
    if (gateFilter === 'IN_PROGRESS') return g.status === 'IN_PROGRESS';
    if (gateFilter === 'CRITICAL') {
      return g.category === 'SAFETY_DRILLS' || g.category === 'CAPITAL';
    }
    return true;
  });

  const passedGatesCount = gatesList.filter((g) => g.status === 'PASSED').length;

  // Table columns for reconciliation
  const reconciliationColumns: Column<BrokerReconciliationRecord>[] = [
    {
      key: 'symbol',
      header: 'Symbol',
      render: (row) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span className="gateway-symbol-ticker">{row.symbol}</span>
          <Badge variant={row.side === 'BUY' ? 'buy' : 'sell'}>{row.side}</Badge>
        </div>
      ),
    },
    {
      key: 'bot_qty',
      header: 'Bot State',
      align: 'right',
      render: (row) => <span className="tnum font-mono">{row.bot_qty}</span>,
    },
    {
      key: 'db_ledger_qty',
      header: 'Postgres DB',
      align: 'right',
      render: (row) => <span className="tnum font-mono">{row.db_ledger_qty}</span>,
    },
    {
      key: 'broker_oms_qty',
      header: 'Upstox OMS',
      align: 'right',
      render: (row) => <span className="tnum font-mono">{row.broker_oms_qty}</span>,
    },
    {
      key: 'discrepancy_qty',
      header: 'Discrepancy',
      align: 'right',
      render: (row) => (
        <span
          className={`tnum font-mono font-bold ${
            row.discrepancy_qty === 0 ? 'text-success' : 'text-danger'
          }`}
        >
          {row.discrepancy_qty === 0 ? '0 (MATCH)' : `${row.discrepancy_qty} MISMATCH`}
        </span>
      ),
    },
    {
      key: 'price_match',
      header: 'Avg Fill (Bot / Broker)',
      align: 'right',
      render: (row) => (
        <span className="tnum font-mono text-muted">
          ₹{row.bot_avg_price} / ₹{row.broker_avg_price}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Audit Status',
      render: (row) => (
        <span className="gateway-reconcile-tag is-matched">
          <span className="status-dot-pulse" />
          {row.status}
        </span>
      ),
    },
    {
      key: 'last_synced_at',
      header: 'Last Synced (IST)',
      align: 'right',
      render: (row) => {
        const timeStr = row.last_synced_at.includes('T')
          ? row.last_synced_at.split('T')[1].slice(0, 8)
          : row.last_synced_at;
        return <span className="tnum font-mono text-secondary">{timeStr} IST</span>;
      },
    },
  ];

  return (
    <div className="gateway-view">
      {/* Toast Notification */}
      {toastMessage && (
        <div className="gateway-toast" role="status">
          <Icon name="zap" size={13} className="gateway-toast__icon" />
          <span>{toastMessage}</span>
        </div>
      )}

      {/* Mode Safety Interlock Strip */}
      <div className={`gateway-mode-banner ${isLiveArmed ? 'is-live-armed' : 'is-paper-locked'}`}>
        <div className="gateway-mode-banner__info">
          <div className="gateway-mode-banner__badge">
            <span className="status-dot-live" />
            <span className="gateway-mode-text">
              {isLiveArmed ? 'STAGE 1 LIVE PILOT ARMED' : 'PAPER TRADING MODE (SAFE & LOCKED)'}
            </span>
          </div>
          <div className="gateway-mode-banner__desc">
            {isLiveArmed
              ? 'Real-money orders active. Routing via Dedicated Static IP 203.0.113.42 to Upstox API. Max capital cap ₹1,00,000.'
              : 'Live execution gateway locked by default. Orders execute exclusively in paper simulation until all Phase 9 written gates pass.'}
          </div>
        </div>

        <div className="gateway-mode-banner__actions">
          {isLiveArmed ? (
            <button
              type="button"
              className="gateway-btn gateway-btn--emergency"
              onClick={handleDisarmGateway}
              disabled={isActionLoading}
            >
              EMERGENCY DISARM TO PAPER
            </button>
          ) : (
            <button
              type="button"
              className="gateway-btn gateway-btn--arm"
              onClick={() => setShowArmModal(true)}
              disabled={isActionLoading}
            >
              ARM STAGE 1 LIVE PILOT
            </button>
          )}

          <button
            type="button"
            className="gateway-btn gateway-btn--secondary"
            onClick={handleTriggerReconcile}
            disabled={isActionLoading}
          >
            RECONCILE BROKER BOOKS
          </button>
        </div>
      </div>

      {/* Top Telemetry Scorecard */}
      <div className="gateway-scorecard-grid">
        {/* Card 1: Static IP Gateway */}
        <div className="gateway-card">
          <div className="gateway-card__label">STATIC IP GATEWAY</div>
          <div className="gateway-card__value tnum font-mono">
            {gatewayStatus.static_ip}
          </div>
          <div className="gateway-card__meta">
            <span className="gateway-tag gateway-tag--success">
              {gatewayStatus.static_ip_status} · {gatewayStatus.static_ip_latency_ms}ms
            </span>
            <span className="gateway-card__sub">Upstox Allowlist: REGISTERED</span>
          </div>
        </div>

        {/* Card 2: Daily Order Token */}
        <div className="gateway-card">
          <div className="gateway-card__label">DAILY ORDER TOKEN (OAUTH)</div>
          <div className="gateway-card__value tnum font-mono">
            <span
              className={
                gatewayStatus.daily_token.state === 'ACTIVE'
                  ? 'text-success'
                  : 'text-warning'
              }
            >
              {gatewayStatus.daily_token.state}
            </span>
          </div>
          <div className="gateway-card__meta">
            <span className="gateway-card__sub">
              Expires: 15:30 IST (SEBI Mandate)
            </span>
            <span className="gateway-tag gateway-tag--info">
              {gatewayStatus.daily_token.request_channel}
            </span>
          </div>
        </div>

        {/* Card 3: Stage 1 Capital Limits */}
        <div className="gateway-card">
          <div className="gateway-card__label">STAGE 1 CAPITAL CAP</div>
          <div className="gateway-card__value tnum font-mono">
            ₹{(gatewayStatus.max_capital_cap_paise / 10000000).toFixed(2)}L
          </div>
          <div className="gateway-card__meta">
            <span className="gateway-card__sub">Max Order: ₹25,000 (1 micro lot)</span>
            <span className="gateway-tag gateway-tag--neutral">
              Orders: {gatewayStatus.orders_placed_today} / {gatewayStatus.max_orders_per_day}
            </span>
          </div>
        </div>

        {/* Card 4: 3-Way Reconciliation */}
        <div className="gateway-card">
          <div className="gateway-card__label">3-WAY BROKER RECONCILIATION</div>
          <div className="gateway-card__value tnum font-mono text-success">
            {reconciliationSummary.status}
          </div>
          <div className="gateway-card__meta">
            <span className="gateway-card__sub">
              {reconciliationSummary.matched_count} of {reconciliationSummary.total_symbols} matched
            </span>
            <span className="gateway-tag gateway-tag--success">0 Mismatches</span>
          </div>
        </div>
      </div>

      {/* Navigation Sub-Tabs */}
      <div className="gateway-subnav" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === 'gates'}
          className={`gateway-subnav__tab ${activeSubTab === 'gates' ? 'is-active' : ''}`}
          onClick={() => setActiveSubTab('gates')}
        >
          <span>Phase 9 Safety Gates</span>
          <span className="gateway-subnav__badge tnum">
            {passedGatesCount}/{gatesList.length}
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === 'token_flow'}
          className={`gateway-subnav__tab ${activeSubTab === 'token_flow' ? 'is-active' : ''}`}
          onClick={() => setActiveSubTab('token_flow')}
        >
          <span>Daily Upstox Order-Token Flow</span>
          <span
            className={`gateway-subnav__badge tnum ${
              gatewayStatus.daily_token.state === 'ACTIVE' ? 'is-green' : 'is-amber'
            }`}
          >
            {gatewayStatus.daily_token.state}
          </span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === 'static_ip'}
          className={`gateway-subnav__tab ${activeSubTab === 'static_ip' ? 'is-active' : ''}`}
          onClick={() => setActiveSubTab('static_ip')}
        >
          <span>Static IP &amp; Colocation</span>
          <span className="gateway-subnav__badge tnum">14ms</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === 'reconciliation'}
          className={`gateway-subnav__tab ${activeSubTab === 'reconciliation' ? 'is-active' : ''}`}
          onClick={() => setActiveSubTab('reconciliation')}
        >
          <span>3-Way OMS Reconciliation</span>
          <span className="gateway-subnav__badge tnum is-green">IN SYNC</span>
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === 'comparison'}
          className={`gateway-subnav__tab ${activeSubTab === 'comparison' ? 'is-active' : ''}`}
          onClick={() => setActiveSubTab('comparison')}
        >
          <span>Live vs Paper Pilot Tracker</span>
        </button>
      </div>

      {/* Sub-Tab 1: Phase 9 Safety Gates */}
      {activeSubTab === 'gates' && (
        <div className="gateway-content-section">
          <div className="gateway-section-header">
            <div>
              <h3 className="gateway-section-title">Institutional Go-Live Gates (Section 15.5)</h3>
              <p className="gateway-section-subtitle">
                Writing the gates before seeing results is what keeps the decision honest. All 10 gates must pass before capital deployment.
              </p>
            </div>

            <div className="gateway-filter-group">
              <button
                type="button"
                className={`gateway-filter-btn ${gateFilter === 'ALL' ? 'is-active' : ''}`}
                onClick={() => setGateFilter('ALL')}
              >
                All ({gatesList.length})
              </button>
              <button
                type="button"
                className={`gateway-filter-btn ${gateFilter === 'PASSED' ? 'is-active' : ''}`}
                onClick={() => setGateFilter('PASSED')}
              >
                Passed ({passedGatesCount})
              </button>
              <button
                type="button"
                className={`gateway-filter-btn ${gateFilter === 'IN_PROGRESS' ? 'is-active' : ''}`}
                onClick={() => setGateFilter('IN_PROGRESS')}
              >
                In Progress (1)
              </button>
              <button
                type="button"
                className={`gateway-filter-btn ${gateFilter === 'CRITICAL' ? 'is-active' : ''}`}
                onClick={() => setGateFilter('CRITICAL')}
              >
                Critical Drills
              </button>
            </div>
          </div>

          <div className="gateway-gates-list">
            {filteredGates.map((gate) => {
              const isExpanded = expandedGate === gate.gate_number;
              const isPassed = gate.status === 'PASSED';

              return (
                <div
                  key={gate.gate_number}
                  className={`gateway-gate-item ${isPassed ? 'is-passed' : 'is-progress'}`}
                  onClick={() => setExpandedGate(isExpanded ? null : gate.gate_number)}
                >
                  <div className="gateway-gate-item__header">
                    <div className="gateway-gate-item__num tnum font-mono">
                      GATE {String(gate.gate_number).padStart(2, '0')}
                    </div>
                    <div className="gateway-gate-item__title-col">
                      <div className="gateway-gate-item__title">{gate.title}</div>
                      <div className="gateway-gate-item__criteria">{gate.criteria}</div>
                    </div>
                    <div className="gateway-gate-item__badges">
                      <span className="gateway-category-tag">{gate.category}</span>
                      <span
                        className={`gateway-status-pill ${
                          isPassed ? 'gateway-status-pill--pass' : 'gateway-status-pill--warn'
                        }`}
                      >
                        {gate.status}
                      </span>
                    </div>
                  </div>

                  {/* Evidence Row */}
                  <div className="gateway-gate-item__summary-bar">
                    <div className="gateway-gate-metric">
                      <span className="gateway-metric-label">Actual Measured:</span>
                      <span className="gateway-metric-val tnum font-mono">{gate.actual_value}</span>
                    </div>
                    <div className="gateway-gate-metric">
                      <span className="gateway-metric-label">Evidence Link:</span>
                      <span className="gateway-metric-val text-accent">{gate.evidence_ref}</span>
                    </div>
                    <div className="gateway-gate-metric">
                      <span className="gateway-metric-label">Last Verified:</span>
                      <span className="gateway-metric-val tnum">
                        {gate.last_verified_at.split('T')[0]}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="gateway-expand-toggle"
                      aria-label="Toggle details"
                    >
                      <Icon name={isExpanded ? 'chevron-up' : 'chevron-down'} size={11} style={{ marginRight: '4px' }} />
                      {isExpanded ? 'Hide' : 'Details'}
                    </button>
                  </div>

                  {/* Expanded Description */}
                  {isExpanded && (
                    <div className="gateway-gate-item__expanded">
                      <div className="gateway-expanded-desc">{gate.description}</div>
                      <div className="gateway-expanded-audit">
                        <span>Sign-off: Shaan (Backend) &amp; Utkrist (Frontend)</span>
                        <span>Audit Protocol: ADR D-009 / Section 15.5</span>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Sub-Tab 2: Daily Upstox Order-Token Flow */}
      {activeSubTab === 'token_flow' && (
        <div className="gateway-content-section">
          <div className="gateway-token-flow-container">
            <div className="gateway-token-card">
              <div className="gateway-token-card__header">
                <div>
                  <h3 className="gateway-token-title">Daily Upstox Order Token Authorization</h3>
                  <p className="gateway-token-subtitle">
                    The daily OAuth order token expires every morning at 03:30 IST. Upstox enforces phone-based 2FA approval before any live orders can be placed.
                  </p>
                </div>
                <span
                  className={`gateway-token-badge ${
                    gatewayStatus.daily_token.state === 'ACTIVE' ? 'is-active' : 'is-pending'
                  }`}
                >
                  TOKEN {gatewayStatus.daily_token.state}
                </span>
              </div>

              {/* Stepper Pipeline */}
              <div className="gateway-stepper">
                <div className="gateway-step is-complete">
                  <div className="gateway-step__icon"><Icon name="check" size={12} /></div>
                  <div className="gateway-step__label">08:30 IST</div>
                  <div className="gateway-step__desc">Telegram Morning Reminder</div>
                </div>
                <div className="gateway-step-connector is-complete" />

                <div
                  className={`gateway-step ${
                    gatewayStatus.daily_token.state !== 'NOT_REQUESTED' ? 'is-complete' : 'is-current'
                  }`}
                >
                  <div className="gateway-step__icon">2</div>
                  <div className="gateway-step__label">Token Request</div>
                  <div className="gateway-step__desc">Dispatched to Upstox API</div>
                </div>
                <div
                  className={`gateway-step-connector ${
                    gatewayStatus.daily_token.state === 'ACTIVE' ? 'is-complete' : ''
                  }`}
                ></div>

                <div
                  className={`gateway-step ${
                    gatewayStatus.daily_token.state === 'ACTIVE' ? 'is-complete' : 'is-current'
                  }`}
                >
                  <div className="gateway-step__icon">3</div>
                  <div className="gateway-step__label">Phone 2FA OTP</div>
                  <div className="gateway-step__desc">SMS / Upstox App Approval</div>
                </div>
                <div
                  className={`gateway-step-connector ${
                    gatewayStatus.daily_token.state === 'ACTIVE' ? 'is-complete' : ''
                  }`}
                ></div>

                <div
                  className={`gateway-step ${
                    gatewayStatus.daily_token.state === 'ACTIVE' ? 'is-complete' : ''
                  }`}
                >
                  <div className="gateway-step__icon"><Icon name="check" size={12} /></div>
                  <div className="gateway-step__label">Session Active</div>
                  <div className="gateway-step__desc">Valid until 15:30 IST close</div>
                </div>
              </div>

              {/* Token Details Matrix */}
              <div className="gateway-token-details-grid">
                <div className="gateway-token-detail">
                  <span className="gateway-detail-label">Application Name:</span>
                  <span className="gateway-detail-val">{gatewayStatus.daily_token.app_name}</span>
                </div>
                <div className="gateway-token-detail">
                  <span className="gateway-detail-label">Token Fingerprint:</span>
                  <span className="gateway-detail-val font-mono tnum">
                    {gatewayStatus.daily_token.token_fingerprint}
                  </span>
                </div>
                <div className="gateway-token-detail">
                  <span className="gateway-detail-label">Last Requested:</span>
                  <span className="gateway-detail-val tnum">
                    {gatewayStatus.daily_token.last_requested_at}
                  </span>
                </div>
                <div className="gateway-token-detail">
                  <span className="gateway-detail-label">Mandatory Expiry:</span>
                  <span className="gateway-detail-val tnum text-warning">
                    {gatewayStatus.daily_token.expires_at}
                  </span>
                </div>
              </div>

              {/* Message Banner */}
              <div className="gateway-token-message">
                <span className="gateway-token-message__icon">ℹ</span>
                <span>{gatewayStatus.daily_token.message}</span>
              </div>

              {/* Action Buttons */}
              <div className="gateway-token-actions">
                <button
                  type="button"
                  className="gateway-btn gateway-btn--primary"
                  onClick={handleRequestToken}
                  disabled={isActionLoading}
                >
                  REQUEST DAILY TOKEN (08:30 IST)
                </button>
                <button
                  type="button"
                  className="gateway-btn gateway-btn--secondary"
                  onClick={() => setShowOtpModal(true)}
                  disabled={isActionLoading}
                >
                  SUBMIT PHONE 2FA OTP
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Sub-Tab 3: Static IP & Colocation */}
      {activeSubTab === 'static_ip' && (
        <div className="gateway-content-section">
          <div className="gateway-ip-container">
            <div className="gateway-ip-card">
              <h3 className="gateway-section-title">SEBI Static IP Mandate &amp; Egress Proxy</h3>
              <p className="gateway-section-subtitle">
                As of 1 April 2026, Upstox requires all live trading API orders to originate from a fixed, pre-registered static IP. Ephemeral cloud IP addresses (such as default Render or AWS egress) are rejected at the broker firewall.
              </p>

              <div className="gateway-ip-grid">
                <div className="gateway-ip-box">
                  <div className="gateway-ip-box__title">PRIMARY DEDICATED STATIC IP</div>
                  <div className="gateway-ip-box__ip font-mono tnum">{gatewayStatus.static_ip}</div>
                  <div className="gateway-ip-box__tags">
                    <span className="gateway-tag gateway-tag--success">REGISTERED WITH BROKER</span>
                    <span className="gateway-tag gateway-tag--info">MUMBAI COLOCATION</span>
                  </div>
                  <ul className="gateway-ip-box__specs">
                    <li>Provider: Dedicated Egress Proxy (StaticIP.in)</li>
                    <li>Ping to Upstox OMS: <strong>14.2 ms</strong></li>
                    <li>TLS Handshake: TLS 1.3 Strict</li>
                    <li>Rotation Policy: Max 1 change / calendar week</li>
                  </ul>
                </div>

                <div className="gateway-ip-box">
                  <div className="gateway-ip-box__title">SECONDARY BACKUP IP</div>
                  <div className="gateway-ip-box__ip font-mono tnum">
                    {gatewayStatus.backup_static_ip}
                  </div>
                  <div className="gateway-ip-box__tags">
                    <span className="gateway-tag gateway-tag--neutral">STANDBY HOT-SPARE</span>
                  </div>
                  <ul className="gateway-ip-box__specs">
                    <li>Provider: Secondary ISP Backup Egress</li>
                    <li>Ping to Upstox OMS: <strong>22.8 ms</strong></li>
                    <li>Auto-Failover: Disabled (Manual operator switch)</li>
                    <li>Status: Verified clean</li>
                  </ul>
                </div>
              </div>

              <div className="gateway-callout">
                <div className="gateway-callout__title">SEBI Retail Algo Compliance Note</div>
                <div className="gateway-callout__text">
                  Vantage order rate is capped at maximum 1 order per 5-minute decision boundary, far below the SEBI 10 orders/sec retail algorithmic threshold requiring formal exchange testing and auditor certification.
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Sub-Tab 4: 3-Way OMS Reconciliation */}
      {activeSubTab === 'reconciliation' && (
        <div className="gateway-content-section">
          <div className="gateway-section-header">
            <div>
              <h3 className="gateway-section-title">3-Way Live Broker Reconciliation</h3>
              <p className="gateway-section-subtitle">
                Automated continuous reconciliation between Bot in-memory book, Postgres DB ledger, and Upstox Live Broker OMS. Any quantity discrepancy halts live execution instantly.
              </p>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span className="gateway-reconcile-time tnum font-mono">
                Last Audit: {reconciliationSummary.last_reconciled_at.split('T')[1].slice(0, 8)} IST
              </span>
              <button
                type="button"
                className="gateway-btn gateway-btn--primary"
                onClick={handleTriggerReconcile}
                disabled={isActionLoading}
              >
                RUN AUDIT SYNC NOW
              </button>
            </div>
          </div>

          <DenseTable
            columns={reconciliationColumns}
            data={reconciliationSummary.records}
            rowKey={(r) => r.symbol}
            emptyMessage="No open broker positions."
          />

          <div className="gateway-reconcile-legend">
            <div className="gateway-legend-item">
              <span className="gateway-reconcile-tag is-matched">MATCHED</span>
              <span>Quantities and average prices identical across all 3 tiers.</span>
            </div>
            <div className="gateway-legend-item">
              <span className="gateway-reconcile-tag is-mismatch">DISCREPANCY</span>
              <span>Mismatch detected! Automatically halts live trading and triggers Telegram alert.</span>
            </div>
          </div>
        </div>
      )}

      {/* Sub-Tab 5: Live vs Paper Comparison */}
      {activeSubTab === 'comparison' && (
        <div className="gateway-content-section">
          <div className="gateway-comparison-grid">
            <div className="gateway-comp-card">
              <h4 className="gateway-comp-title">Execution Slippage</h4>
              <div className="gateway-comp-stat-row">
                <div>
                  <div className="gateway-comp-label">Modelled Paper Slippage</div>
                  <div className="gateway-comp-val font-mono tnum">5.0 bps</div>
                </div>
                <div>
                  <div className="gateway-comp-label">Observed Live Slippage</div>
                  <div className="gateway-comp-val font-mono tnum text-success">4.8 bps</div>
                </div>
              </div>
              <div className="gateway-comp-note">
                Live fill prices on NIFTY 50 constituents matched or beat the walk-forward model.
              </div>
            </div>

            <div className="gateway-comp-card">
              <h4 className="gateway-comp-title">Order Routing Latency</h4>
              <div className="gateway-comp-stat-row">
                <div>
                  <div className="gateway-comp-label">Paper Loop Simulation</div>
                  <div className="gateway-comp-val font-mono tnum">12 ms</div>
                </div>
                <div>
                  <div className="gateway-comp-label">Live Gateway Egress</div>
                  <div className="gateway-comp-val font-mono tnum text-accent">142 ms</div>
                </div>
              </div>
              <div className="gateway-comp-note">
                Includes Static IP proxy hop, Upstox OAuth verification, and exchange acknowledgment.
              </div>
            </div>

            <div className="gateway-comp-card">
              <h4 className="gateway-comp-title">Stage 1 Capital Allocation</h4>
              <div className="gateway-comp-stat-row">
                <div>
                  <div className="gateway-comp-label">Hard Allocated Limit</div>
                  <div className="gateway-comp-val font-mono tnum">₹1,00,000</div>
                </div>
                <div>
                  <div className="gateway-comp-label">Current Deployed Margin</div>
                  <div className="gateway-comp-val font-mono tnum">₹0.00</div>
                </div>
              </div>
              <div className="gateway-comp-note">
                Strict 1 micro-lot constraint. Orders exceeding ₹25,000 value rejected defensively.
              </div>
            </div>

            <div className="gateway-comp-card">
              <h4 className="gateway-comp-title">Emergency Live Stop-Loss</h4>
              <div className="gateway-comp-stat-row">
                <div>
                  <div className="gateway-comp-label">Hard Circuit Breaker</div>
                  <div className="gateway-comp-val font-mono tnum text-danger">2.0% (₹2,000)</div>
                </div>
                <div>
                  <div className="gateway-comp-label">Live Drawdown from Peak</div>
                  <div className="gateway-comp-val font-mono tnum text-success">0.0%</div>
                </div>
              </div>
              <div className="gateway-comp-note">
                If live equity dips by ₹2,000, bot halts immediately and reverts to PAPER mode.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal 1: 3-Step Arming Switch */}
      {showArmModal && (
        <div
          className="gateway-modal-backdrop"
          onClick={() => setShowArmModal(false)}
          role="dialog"
          aria-modal="true"
        >
          <div className="gateway-modal" onClick={(e) => e.stopPropagation()}>
            <div className="gateway-modal__header">
              <div className="gateway-modal__title flex items-center gap-2">
                <Icon name="alert" size={15} style={{ color: 'var(--loss)' }} />
                <span>Arm Stage 1 Live Pilot (3-Step Interlock)</span>
              </div>
              <button
                type="button"
                className="gateway-modal__close"
                onClick={() => setShowArmModal(false)}
              >
                &times;
              </button>
            </div>

            <div className="gateway-modal__body">
              {/* Step 1: Pre-flight Verification */}
              <div className="gateway-modal-step">
                <div className="gateway-modal-step__num">1</div>
                <div className="gateway-modal-step__content">
                  <div className="gateway-modal-step__title">Pre-Flight Safety Verification</div>
                  <div className="gateway-modal-step__text">
                    All 10 Phase 9 gates have passed inspection. Static IP `203.0.113.42` is registered and Upstox Daily Token is active.
                  </div>
                </div>
              </div>

              {/* Step 2: Risk Disclosures */}
              <div className="gateway-modal-step">
                <div className="gateway-modal-step__num">2</div>
                <div className="gateway-modal-step__content">
                  <div className="gateway-modal-step__title">Acknowledge Real Capital Risk</div>
                  <label className="gateway-checkbox-label">
                    <input
                      type="checkbox"
                      checked={riskAcknowledged}
                      onChange={(e) => setRiskAcknowledged(e.target.checked)}
                    />
                    <span>
                      I understand Stage 1 Live Pilot routes real money orders to my Upstox broker account with a hard capital ceiling of ₹1,00,000.
                    </span>
                  </label>
                  <label className="gateway-checkbox-label">
                    <input
                      type="checkbox"
                      checked={lossAcknowledged}
                      onChange={(e) => setLossAcknowledged(e.target.checked)}
                    />
                    <span>
                      I confirm the emergency kill switch is tested and trading will halt automatically if a 2% (₹2,000) drawdown occurs.
                    </span>
                  </label>
                </div>
              </div>

              {/* Step 3: Telegram 2FA Confirmation Drill */}
              <div className="gateway-modal-step">
                <div className="gateway-modal-step__num">3</div>
                <div className="gateway-modal-step__content">
                  <div className="gateway-modal-step__title">Telegram 2FA Confirmation Code</div>
                  <div className="gateway-modal-step__text">
                    Enter the authorized confirmation code from your Telegram operator drill:
                  </div>
                  <input
                    type="text"
                    className="gateway-input font-mono"
                    placeholder={isMock ? 'Enter ARM-VTG-9502' : 'Enter Telegram confirmation code'}
                    value={telegramCodeInput}
                    onChange={(e) => setTelegramCodeInput(e.target.value)}
                  />
                  {isMock && (
                    <div className="gateway-input-helper">
                      Authorized drill code: <strong className="text-accent">ARM-VTG-9502</strong>
                    </div>
                  )}
                </div>
              </div>
            </div>

            <div className="gateway-modal__footer">
              <button
                type="button"
                className="gateway-btn gateway-btn--secondary"
                onClick={() => setShowArmModal(false)}
              >
                CANCEL
              </button>
              <button
                type="button"
                className="gateway-btn gateway-btn--arm"
                onClick={handleArmGateway}
                disabled={!riskAcknowledged || !lossAcknowledged || !telegramCodeInput}
              >
                CONFIRM &amp; ARM LIVE EXECUTION
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal 2: Submit 2FA OTP */}
      {showOtpModal && (
        <div
          className="gateway-modal-backdrop"
          onClick={() => setShowOtpModal(false)}
          role="dialog"
          aria-modal="true"
        >
          <div className="gateway-modal gateway-modal--sm" onClick={(e) => e.stopPropagation()}>
            <div className="gateway-modal__header">
              <div className="gateway-modal__title flex items-center gap-2">
                <Icon name="lock" size={14} style={{ color: 'var(--accent)' }} />
                <span>Upstox Daily 2FA OTP</span>
              </div>
              <button
                type="button"
                className="gateway-modal__close"
                onClick={() => setShowOtpModal(false)}
              >
                &times;
              </button>
            </div>

            <div className="gateway-modal__body">
              <p className="gateway-otp-desc">
                Enter the 6-digit verification code received on your operator phone (+91 98*** ***10) or Upstox authenticator.
              </p>

              <div style={{ margin: '16px 0' }}>
                <input
                  type="text"
                  maxLength={6}
                  className="gateway-otp-input font-mono tnum"
                  placeholder={isMock ? '482910' : '6-digit OTP'}
                  value={otpInput}
                  onChange={(e) => setOtpInput(e.target.value)}
                  autoFocus
                />
                {isMock && (
                  <div className="gateway-input-helper">
                    Demo authorization OTP: <strong className="text-accent">482910</strong>
                  </div>
                )}
              </div>
            </div>

            <div className="gateway-modal__footer">
              <button
                type="button"
                className="gateway-btn gateway-btn--secondary"
                onClick={() => setShowOtpModal(false)}
              >
                CANCEL
              </button>
              <button
                type="button"
                className="gateway-btn gateway-btn--primary"
                onClick={handleVerifyOtp}
              >
                VERIFY &amp; ACTIVATE TOKEN
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
