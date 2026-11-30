/**
 * TypeScript API definitions generated from /contract/openapi.yaml (v0.10.4)
 */

export type Mode = 'PAPER' | 'LIVE';
export type Horizon = 'INTRADAY' | 'SWING';
export type SessionState = 'pre_open' | 'open' | 'closing' | 'closed';
export type HealthStatus = 'ok' | 'degraded' | 'halted';
export type OrderSide = 'BUY' | 'SELL';
export type ConfigLevel = 'normal' | 'sensitive';
export type ConfigType = 'number' | 'string' | 'boolean' | 'select';

export interface HealthResponse {
  status: HealthStatus;
  mode: Mode;
  session: SessionState;
  server_time: string;
  db_connected: boolean;
  last_tick_time: string | null;
}

export interface FreeTierMeters {
  render_hours_used: number;
  render_hours_limit: number;
  neon_cu_hours_used: number;
  neon_cu_hours_limit: number;
  llm_calls_today: number;
  llm_calls_limit: number;
}

export interface SystemStatusResponse {
  tick_count_today: number;
  missed_ticks_today: number;
  last_tick_latency_ms: number;
  free_tier_meters: FreeTierMeters;
}

export interface ConfigEntry {
  key: string;
  label?: string;
  group: string;
  type: ConfigType;
  unit: string | null;
  default: number | string | boolean;
  min: number | null;
  max: number | null;
  /** Slider increment; a whole-number step marks an integer key (contract v0.9.0) */
  step?: number | null;
  /** Allowed values when type is 'select' (contract v0.9.0) */
  options?: string[] | null;
  level: ConfigLevel;
  description: string;
  value: number | string | boolean;
  version: number;
}

export interface PortfolioSummary {
  /** Virtual capital in integer paise (1 INR = 100 paise) */
  initial_capital_paise: number;
  /** Total account equity in paise */
  total_equity_paise: number;
  /** Available cash margin in paise */
  available_margin_paise: number;
  /** Net PnL today in paise */
  day_pnl_paise: number;
  /** Day PnL percentage */
  day_pnl_pct: number;
  currency: string;
  open_positions_count: number;
  /** All-time high / peak portfolio equity in integer paise */
  peak_equity_paise?: number;
}

export interface Profile {
  id: string;
  name: string;
  starting_capital_paise: number;
  mode: Mode;
  is_active: boolean;
  description?: string | null;
  created_at: string;
}

export interface UniverseSymbol {
  symbol: string;
  name: string;
  sector: string;
  ltp: string | null;
  change_pct: number | null;
  last_updated?: string | null;
}

export interface ChartCandle {
  time: number;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: number;
}

export interface ChartIndicators {
  ema_fast?: string | null;
  ema_slow?: string | null;
  rsi_14?: number | null;
  atr_14?: string | null;
  vwap?: string | null;
  volume_avg?: string | null;
  trend?: 'BULLISH' | 'BEARISH' | 'NEUTRAL' | null;
  warmed_up: boolean;
}

export interface ChartCandlesResponse {
  symbol: string;
  timeframe: '1m' | '5m' | '15m' | '1D';
  source: string;
  candles: ChartCandle[];
  ltp?: string | null;
  day_high?: string | null;
  day_low?: string | null;
  day_volume: number;
  indicators: ChartIndicators;
}

export interface Position {
  id: string;
  profile_id?: string;
  symbol: string;
  side: OrderSide;
  horizon?: Horizon;
  quantity: number;
  /** Decimal string to prevent floating point drift */
  entry_price: string;
  current_price: string;
  unrealized_pnl_paise: number;
  unrealized_pnl_pct: number;
  stop_loss: string;
  target: string;
  strategy: string;
  opened_at: string;
}

export type OrderStatus = 'PENDING' | 'FILLED' | 'CANCELLED' | 'REJECTED';
export type OrderType = 'LIMIT' | 'MARKET' | 'STOP_LOSS';
export type ExitReason = 'TARGET_HIT' | 'STOP_LOSS' | 'MANUAL_SQUAREOFF' | 'EOD_SQUAREOFF' | 'TIME_STOP' | 'MAX_HOLD';

export interface Order {
  id: string;
  profile_id?: string;
  symbol: string;
  side: OrderSide;
  horizon?: Horizon;
  order_type: OrderType;
  quantity: number;
  price: string;
  trigger_price?: string | null;
  status: OrderStatus;
  strategy: string;
  placed_at: string;
  filled_at?: string | null;
  filled_price?: string | null;
  slippage_bps?: number | null;
}

export interface ClosedPosition {
  id: string;
  profile_id?: string;
  symbol: string;
  side: OrderSide;
  horizon?: Horizon;
  quantity: number;
  entry_price: string;
  exit_price: string;
  realized_pnl_paise: number;
  realized_pnl_pct: number;
  strategy: string;
  opened_at: string;
  closed_at: string;
  exit_reason: ExitReason;
  r_multiple: number;
}

export type RiskGateStatus = 'PASS' | 'WARNING' | 'BREACHED';

export interface RiskGateCheck {
  id: string;
  name: string;
  limit: string;
  current: string;
  status: RiskGateStatus;
  description: string;
}

export interface SectorExposure {
  sector: string;
  exposure_pct: number;
  limit_pct: number;
  value_paise: number;
}

export interface RiskMetricsResponse {
  gross_leverage: number;
  max_leverage_cap: number;
  daily_drawdown_pct: number;
  daily_loss_limit_pct: number;
  peak_drawdown_pct: number;
  max_drawdown_limit_pct: number;
  portfolio_beta: number;
  var_95_1d_pct: number;
  halt_triggered: boolean;
  sector_exposures: SectorExposure[];
  gates: RiskGateCheck[];
}

export type NewsSource = 'NSE' | 'Reuters' | 'Bloomberg';
export type SentimentLabel = 'BULLISH' | 'BEARISH' | 'NEUTRAL';
export type MaterialityLevel = 'LOW' | 'MEDIUM' | 'HIGH';
export type NewsEventType = 'EARNINGS' | 'CONTRACT_WIN' | 'REGULATORY' | 'MACRO';

export interface NewsItem {
  id: string;
  headline: string;
  source: NewsSource;
  timestamp: string;
  ticker: string;
  sentiment_score: number;
  sentiment_label: SentimentLabel;
  materiality: MaterialityLevel;
  event_type: NewsEventType;
}

export type DecisionAction = 'ENTER_LONG' | 'EXIT_SQUAREOFF' | 'SKIP_ENTRY';
export type RiskGateResult = 'PASSED' | 'BLOCKED';

export interface DecisionJournalEntry {
  id: string;
  timestamp: string;
  symbol: string;
  strategy: string;
  action: DecisionAction;
  risk_gate_result: RiskGateResult;
  confidence_score: number;
  llm_reasoning: string;
}

export type EarningsStatus = 'UPCOMING' | 'ANNOUNCED' | 'BLACKOUT_ACTIVE';

export interface EarningsEvent {
  id: string;
  symbol: string;
  company_name: string;
  announcement_date: string;
  fiscal_quarter: string;
  status: EarningsStatus;
  blackout_active: boolean;
  blackout_start?: string | null;
  blackout_end?: string | null;
  consensus_eps?: number | null;
  actual_eps?: number | null;
  surprise_pct?: number | null;
  post_earnings_move_pct?: number | null;
  llm_summary?: string | null;
}

export interface StreamTickEvent {
  tick_count_today: number;
  last_tick_latency_ms: number;
  last_tick_time: string;
  missed_ticks_today: number;
}

export interface StreamQuoteEvent {
  symbol: string;
  ltp: string;
  change_pct: number;
  timestamp: string;
}

export type ActivityType = 'TICK' | 'SIGNAL' | 'RISK_CHECK' | 'ORDER' | 'NEWS';
export type ActivityLevel = 'INFO' | 'WARNING' | 'ALERT' | 'ERROR';

export interface BotActivityLog {
  id: string;
  timestamp: string;
  type: ActivityType;
  message: string;
  level: ActivityLevel;
}

export type StreamConnectionStatus = 'connected' | 'connecting' | 'disconnected' | 'polling';

export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  request_id: string;
}

export type BacktestExitReason =
  | 'TARGET_HIT'
  | 'STOP_LOSS'
  | 'MANUAL_SQUAREOFF'
  | 'EOD_SQUAREOFF'
  | 'TIME_STOP'
  | 'MAX_HOLD'
  | 'TRAIL_STOP'
  | 'PROFIT_TARGET'
  | 'SQUARE_OFF_1515'
  | 'NEWS_SHOCK_BREAKER';

export interface BacktestTrade {
  id: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  entry_date: string;
  exit_date: string;
  entry_price: string;
  exit_price: string;
  pnl_paise: number;
  pnl_pct: number;
  r_multiple: number;
  exit_reason: BacktestExitReason;
}

export interface BacktestEquityPoint {
  timestamp: string;
  equity_paise: number;
  benchmark_paise: number;
  drawdown_pct: number;
}

export interface MonthlyReturn {
  year: number;
  month: number;
  return_pct: number;
}

export interface MonteCarloBand {
  step: number;
  p05_paise: number;
  p25_paise: number;
  p50_paise: number;
  p75_paise: number;
  p95_paise: number;
}

export interface SensitivityPoint {
  value: number;
  sharpe: number;
  cagr: number;
  max_dd: number;
}

export interface ParameterSensitivity {
  parameter: string;
  values: SensitivityPoint[];
}

export interface BacktestSummary {
  id: string;
  name: string;
  strategy: string;
  date_from: string;
  date_to: string;
  initial_capital_paise: number;
  final_equity_paise: number;
  total_pnl_paise: number;
  cagr_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  max_drawdown_pct: number;
  profit_factor: number;
  win_rate_pct: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  expectancy_r: number;
  slippage_bps: number;
  taxes_and_charges_paise: number;
  gates_passed: boolean;
}

export interface BacktestDetail extends BacktestSummary {
  equity_curve: BacktestEquityPoint[];
  monthly_returns: MonthlyReturn[];
  monte_carlo_bands: MonteCarloBand[];
  trade_log: BacktestTrade[];
  sensitivity: ParameterSensitivity[];
}

export interface BacktestRunRequest {
  name: string;
  strategy: string;
  date_from: string;
  date_to: string;
  slippage_bps?: number;
  use_news_filter?: boolean;
  initial_capital_paise?: number;
  symbols?: string[];
}

export type DailyTokenState = 'NOT_REQUESTED' | 'PENDING_APPROVAL' | 'ACTIVE' | 'EXPIRED' | 'REVOKED';

export interface DailyTokenStatus {
  state: DailyTokenState;
  expires_at: string;
  last_requested_at: string;
  request_channel: string;
  app_name?: string;
  token_fingerprint?: string;
  message?: string;
}

export type LiveGatewayMode = 'PAPER' | 'LIVE_ARMED' | 'LIVE_HALTED';

export interface LiveGatewayStatus {
  mode: LiveGatewayMode;
  static_ip: string;
  backup_static_ip?: string;
  static_ip_status: 'ACTIVE' | 'DEGRADED' | 'OFFLINE';
  static_ip_latency_ms: number;
  upstox_allowlist_registered: boolean;
  daily_token: DailyTokenStatus;
  live_capital_paise: number;
  max_capital_cap_paise: number;
  max_order_value_paise: number;
  max_orders_per_day: number;
  orders_placed_today: number;
  live_orders_count: number;
  unfulfilled_orders_count: number;
  live_reconciliation_status: 'IN_SYNC' | 'DISCREPANCY' | 'AUDITING';
  last_reconciled_at: string;
  kill_switch_tested_at: string;
  hmac_verification_active: boolean;
  stage_name?: string;
}

export type Phase9GateCategory = 'RESEARCH' | 'PAPER_BURN_IN' | 'SAFETY_DRILLS' | 'INFRASTRUCTURE' | 'CAPITAL';
export type Phase9GateStatus = 'PASSED' | 'IN_PROGRESS' | 'FAILED' | 'LOCKED';

export interface Phase9Gate {
  gate_number: number;
  title: string;
  category: Phase9GateCategory;
  status: Phase9GateStatus;
  criteria: string;
  actual_value: string;
  evidence_ref: string;
  last_verified_at: string;
  description?: string;
}

export type BrokerReconciliationStatus = 'MATCHED' | 'DISCREPANCY' | 'PENDING_FILL';

export interface BrokerReconciliationRecord {
  symbol: string;
  side: 'BUY' | 'SELL';
  bot_qty: number;
  db_ledger_qty: number;
  broker_oms_qty: number;
  discrepancy_qty: number;
  status: BrokerReconciliationStatus;
  bot_avg_price: string;
  broker_avg_price: string;
  last_synced_at: string;
  notes?: string;
}

export interface ReconciliationSummary {
  status: 'IN_SYNC' | 'MISMATCH' | 'AUDITING';
  last_reconciled_at: string;
  total_symbols: number;
  matched_count: number;
  mismatch_count: number;
  records: BrokerReconciliationRecord[];
}

export interface LiveArmRequest {
  confirmation_code: string;
  acknowledge_capital_risk: boolean;
  notes?: string;
}

export interface LiveArmResponse {
  success: boolean;
  mode: LiveGatewayMode;
  message: string;
  armed_at: string;
}

export interface ConfigUpdateRequest {
  value: number | string | boolean;
  expected_version: number;
  reason?: string | null;
}

export interface ConfigUpdateResponse {
  status: 'APPLIED' | 'PENDING_CONFIRMATION';
  entry: ConfigEntry;
  change_request_id?: string | null;
  expires_at?: string | null;
}

export interface AuditLogEntry {
  id: number;
  ts: string;
  actor: string;
  action: string;
  target?: string | null;
  before?: unknown;
  after?: unknown;
  detail?: string | null;
}

export interface AuthVerifyResponse {
  ok: boolean;
  actor: string;
}


