/**
 * TypeScript API definitions generated from /contract/openapi.yaml (v0.1.0)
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

export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  request_id: string;
}

