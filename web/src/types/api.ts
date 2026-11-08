/**
 * TypeScript API definitions generated from /contract/openapi.yaml (v0.6.0)
 */

export type Mode = 'PAPER' | 'LIVE';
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
}

export interface Position {
  id: string;
  symbol: string;
  side: OrderSide;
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
export type ExitReason = 'TARGET_HIT' | 'STOP_LOSS' | 'MANUAL_SQUAREOFF' | 'EOD_SQUAREOFF';

export interface Order {
  id: string;
  symbol: string;
  side: OrderSide;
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
  symbol: string;
  side: OrderSide;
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

export type BacktestExitReason = 'TRAIL_STOP' | 'PROFIT_TARGET' | 'SQUARE_OFF_1515' | 'NEWS_SHOCK_BREAKER';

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
}


