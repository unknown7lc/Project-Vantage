import type { HealthResponse, SystemStatusResponse, PortfolioSummary, Position, ConfigEntry } from '../types/api';

export const mockHealth: HealthResponse = {
  status: 'ok',
  mode: 'PAPER',
  session: 'open',
  server_time: new Date().toISOString(),
  db_connected: true,
  last_tick_time: new Date(Date.now() - 45000).toISOString(),
};

export const mockSystemStatus: SystemStatusResponse = {
  tick_count_today: 184,
  missed_ticks_today: 0,
  last_tick_latency_ms: 1840,
  free_tier_meters: {
    render_hours_used: 12.5,
    render_hours_limit: 750,
    neon_cu_hours_used: 4.8,
    neon_cu_hours_limit: 100,
    llm_calls_today: 24,
    llm_calls_limit: 60,
  },
};

export const mockPortfolioSummary: PortfolioSummary = {
  initial_capital_paise: 100000000, // ₹10,00,000.00
  total_equity_paise: 101452000,    // ₹10,14,520.00
  available_margin_paise: 84210000, // ₹8,42,100.00
  day_pnl_paise: 1452000,           // +₹14,520.00
  day_pnl_pct: 1.45,
  currency: 'INR',
  open_positions_count: 2,
};

export const mockPositions: Position[] = [
  {
    id: 'pos_rel_01',
    symbol: 'RELIANCE',
    side: 'BUY',
    quantity: 42,
    entry_price: '2918.40',
    current_price: '2945.10',
    unrealized_pnl_paise: 112140, // +₹1,121.40
    unrealized_pnl_pct: 0.91,
    stop_loss: '2884.10',
    target: '2986.00',
    strategy: 'trend_breakout',
    opened_at: '2026-11-06T10:20:00+05:30',
  },
  {
    id: 'pos_infy_02',
    symbol: 'INFY',
    side: 'BUY',
    quantity: 75,
    entry_price: '1840.50',
    current_price: '1858.20',
    unrealized_pnl_paise: 132750, // +₹1,327.50
    unrealized_pnl_pct: 0.96,
    stop_loss: '1815.00',
    target: '1890.00',
    strategy: 'mean_reversion',
    opened_at: '2026-11-06T11:05:00+05:30',
  },
];

export const mockConfig: ConfigEntry[] = [
  {
    key: 'risk.per_trade_risk_pct',
    group: 'risk',
    type: 'number',
    unit: 'percent_of_equity',
    default: 0.5,
    min: 0.05,
    max: 1.0,
    level: 'sensitive',
    description: 'Maximum loss if the stop is hit, as a share of equity.',
    value: 0.5,
    version: 1,
  },
  {
    key: 'risk.max_open_positions',
    group: 'risk',
    type: 'number',
    unit: 'count',
    default: 8,
    min: 1,
    max: 15,
    level: 'normal',
    description: 'Maximum number of concurrent open positions.',
    value: 8,
    version: 1,
  },
  {
    key: 'strategy.trend_breakout.enabled',
    group: 'strategy',
    type: 'boolean',
    unit: null,
    default: true,
    min: null,
    max: null,
    level: 'sensitive',
    description: 'Enable or disable the trend/breakout strategy engine.',
    value: true,
    version: 1,
  },
];

