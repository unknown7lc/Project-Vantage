import type {
  HealthResponse,
  SystemStatusResponse,
  PortfolioSummary,
  Position,
  ConfigEntry,
  Order,
  ClosedPosition,
  RiskMetricsResponse,
  NewsItem,
  DecisionJournalEntry,
} from '../types/api';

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

export const mockOrders: Order[] = [
  {
    id: 'ord_tcs_01',
    symbol: 'TCS',
    side: 'BUY',
    order_type: 'LIMIT',
    quantity: 20,
    price: '4132.00',
    trigger_price: '4130.00',
    status: 'PENDING',
    strategy: 'trend_breakout',
    placed_at: '2026-11-06T11:42:00+05:30',
  },
  {
    id: 'ord_hdfc_02',
    symbol: 'HDFCBANK',
    side: 'BUY',
    order_type: 'LIMIT',
    quantity: 50,
    price: '1722.00',
    trigger_price: '1720.00',
    status: 'PENDING',
    strategy: 'mean_reversion',
    placed_at: '2026-11-06T11:45:00+05:30',
  },
  {
    id: 'ord_rel_03',
    symbol: 'RELIANCE',
    side: 'BUY',
    order_type: 'LIMIT',
    quantity: 42,
    price: '2918.40',
    status: 'FILLED',
    strategy: 'trend_breakout',
    placed_at: '2026-11-06T10:19:55+05:30',
    filled_at: '2026-11-06T10:20:00+05:30',
    filled_price: '2918.40',
    slippage_bps: 1.2,
  },
  {
    id: 'ord_infy_04',
    symbol: 'INFY',
    side: 'BUY',
    order_type: 'LIMIT',
    quantity: 75,
    price: '1840.50',
    status: 'FILLED',
    strategy: 'mean_reversion',
    placed_at: '2026-11-06T11:04:50+05:30',
    filled_at: '2026-11-06T11:05:00+05:30',
    filled_price: '1840.50',
    slippage_bps: 0.8,
  },
  {
    id: 'ord_icici_05',
    symbol: 'ICICIBANK',
    side: 'BUY',
    order_type: 'LIMIT',
    quantity: 60,
    price: '1250.00',
    status: 'CANCELLED',
    strategy: 'trend_breakout',
    placed_at: '2026-11-06T09:40:00+05:30',
  },
];

export const mockClosedPositions: ClosedPosition[] = [
  {
    id: 'trade_c01',
    symbol: 'TATAMOTORS',
    side: 'BUY',
    quantity: 100,
    entry_price: '985.20',
    exit_price: '1004.80',
    realized_pnl_paise: 196000,
    realized_pnl_pct: 1.99,
    strategy: 'trend_breakout',
    opened_at: '2026-11-06T09:25:00+05:30',
    closed_at: '2026-11-06T10:48:00+05:30',
    exit_reason: 'TARGET_HIT',
    r_multiple: 2.2,
  },
  {
    id: 'trade_c02',
    symbol: 'SBIN',
    side: 'BUY',
    quantity: 120,
    entry_price: '812.00',
    exit_price: '804.50',
    realized_pnl_paise: -90000,
    realized_pnl_pct: -0.92,
    strategy: 'mean_reversion',
    opened_at: '2026-11-06T09:40:00+05:30',
    closed_at: '2026-11-06T10:15:00+05:30',
    exit_reason: 'STOP_LOSS',
    r_multiple: -1.0,
  },
  {
    id: 'trade_c03',
    symbol: 'LT',
    side: 'BUY',
    quantity: 25,
    entry_price: '3620.00',
    exit_price: '3685.00',
    realized_pnl_paise: 162500,
    realized_pnl_pct: 1.80,
    strategy: 'trend_breakout',
    opened_at: '2026-11-06T10:00:00+05:30',
    closed_at: '2026-11-06T11:20:00+05:30',
    exit_reason: 'TARGET_HIT',
    r_multiple: 1.9,
  },
];

export const mockConfig: ConfigEntry[] = [
  // 1. RISK PARAMETERS
  {
    key: 'risk.per_trade_risk_pct',
    label: 'Per-Trade Risk Cap',
    group: 'risk',
    type: 'number',
    unit: 'percent_of_equity',
    default: 0.5,
    min: 0.05,
    max: 1.0,
    level: 'sensitive',
    description: 'Maximum loss if the stop is hit, as a share of equity (hard cap 1.0%).',
    value: 0.5,
    version: 7,
  },
  {
    key: 'risk.max_position_size_pct',
    label: 'Max Single Position Size',
    group: 'risk',
    type: 'number',
    unit: 'percent_of_equity',
    default: 10.0,
    min: 1.0,
    max: 25.0,
    level: 'sensitive',
    description: 'Maximum capital allocated to any single instrument position.',
    value: 10.0,
    version: 2,
  },
  {
    key: 'risk.max_open_positions',
    label: 'Max Open Positions',
    group: 'risk',
    type: 'number',
    unit: 'count',
    default: 8,
    min: 1,
    max: 15,
    level: 'normal',
    description: 'Maximum number of concurrent open positions in the portfolio.',
    value: 8,
    version: 1,
  },
  {
    key: 'risk.daily_loss_limit_pct',
    label: 'Daily Loss Circuit Breaker',
    group: 'risk',
    type: 'number',
    unit: 'percent_of_equity',
    default: 2.0,
    min: 0.5,
    max: 5.0,
    level: 'sensitive',
    description: 'Daily drawdown circuit breaker: halt new entries for remainder of session.',
    value: 2.0,
    version: 3,
  },
  {
    key: 'risk.max_drawdown_limit_pct',
    label: 'Max Drawdown Circuit Breaker',
    group: 'risk',
    type: 'number',
    unit: 'percent_of_equity',
    default: 8.0,
    min: 2.0,
    max: 15.0,
    level: 'sensitive',
    description: 'Peak equity drawdown circuit breaker: halt all bot trading until manual reset.',
    value: 8.0,
    version: 1,
  },
  {
    key: 'risk.quote_freshness_sec',
    label: 'Quote Freshness Threshold',
    group: 'risk',
    type: 'number',
    unit: 'seconds',
    default: 90,
    min: 15,
    max: 300,
    level: 'normal',
    description: 'Stale quote threshold: block new entries if market data latency exceeds limit.',
    value: 90,
    version: 1,
  },

  // 2. STRATEGY KNOBS
  {
    key: 'strategy.trend_breakout.enabled',
    label: 'Trend / Breakout Momentum Engine',
    group: 'strategy',
    type: 'boolean',
    unit: null,
    default: true,
    min: null,
    max: null,
    level: 'sensitive',
    description: 'Toggle the Trend/Breakout momentum strategy engine.',
    value: true,
    version: 4,
  },
  {
    key: 'strategy.trend_breakout.lookback_bars',
    label: 'Breakout Lookback Window',
    group: 'strategy',
    type: 'number',
    unit: 'bars (5m)',
    default: 20,
    min: 5,
    max: 50,
    level: 'normal',
    description: 'Lookback window for highest high / lowest low breakout detection.',
    value: 20,
    version: 2,
  },
  {
    key: 'strategy.trend_breakout.volume_multiplier',
    label: 'Volume Surge Multiplier',
    group: 'strategy',
    type: 'number',
    unit: 'x 20-day ADV',
    default: 1.8,
    min: 1.0,
    max: 4.0,
    level: 'normal',
    description: 'Minimum volume confirmation surge multiplier required for breakout candidate.',
    value: 1.8,
    version: 3,
  },
  {
    key: 'strategy.mean_reversion.enabled',
    label: 'Mean Reversion Engine',
    group: 'strategy',
    type: 'boolean',
    unit: null,
    default: true,
    min: null,
    max: null,
    level: 'sensitive',
    description: 'Toggle the Mean Reversion (RSI / Bollinger) strategy engine.',
    value: true,
    version: 1,
  },
  {
    key: 'strategy.mean_reversion.rsi_oversold',
    label: 'RSI Oversold Level',
    group: 'strategy',
    type: 'number',
    unit: 'RSI value',
    default: 28,
    min: 15,
    max: 40,
    level: 'normal',
    description: 'RSI threshold below which candidate enters oversold buy evaluation.',
    value: 28,
    version: 2,
  },
  {
    key: 'strategy.mean_reversion.rsi_overbought',
    label: 'RSI Overbought Level',
    group: 'strategy',
    type: 'number',
    unit: 'RSI value',
    default: 72,
    min: 60,
    max: 85,
    level: 'normal',
    description: 'RSI threshold above which candidate enters overbought exit evaluation.',
    value: 72,
    version: 1,
  },

  // 3. UNIVERSE & SECTORS
  {
    key: 'universe.sector_cap_pct',
    label: 'Sector Allocation Cap',
    group: 'universe',
    type: 'number',
    unit: 'percent_of_equity',
    default: 30.0,
    min: 10.0,
    max: 50.0,
    level: 'sensitive',
    description: 'Maximum aggregate exposure across all stocks in any single sector.',
    value: 30.0,
    version: 2,
  },
  {
    key: 'universe.earnings_blackout_days',
    label: 'Earnings Blackout Window',
    group: 'universe',
    type: 'number',
    unit: 'days before results',
    default: 1,
    min: 1,
    max: 5,
    level: 'normal',
    description: 'Pre-announcement blackout window: block new discretionary trade entries.',
    value: 1,
    version: 1,
  },

  // 4. EXECUTION
  {
    key: 'execution.order_type',
    label: 'Order Routing Type',
    group: 'execution',
    type: 'string',
    unit: 'order mode',
    default: 'LIMIT',
    min: null,
    max: null,
    level: 'sensitive',
    description: 'Order routing mode: LIMIT orders with price protection vs MARKET.',
    value: 'LIMIT',
    version: 1,
  },
  {
    key: 'execution.slippage_model_bps',
    label: 'Simulated Slippage Model',
    group: 'execution',
    type: 'number',
    unit: 'basis points',
    default: 5,
    min: 0,
    max: 25,
    level: 'normal',
    description: 'Simulated slippage model penalty added to every paper order fill.',
    value: 5,
    version: 1,
  },
  {
    key: 'execution.intraday_squareoff_time',
    label: 'Intraday Auto-Squareoff Time',
    group: 'execution',
    type: 'string',
    unit: 'IST time',
    default: '15:15',
    min: null,
    max: null,
    level: 'sensitive',
    description: 'Mandatory session time to close all intraday paper positions.',
    value: '15:15',
    version: 1,
  },
];

export const mockRiskMetrics: RiskMetricsResponse = {
  gross_leverage: 0.26,
  max_leverage_cap: 1.0,
  daily_drawdown_pct: 0.0,
  daily_loss_limit_pct: 2.0,
  peak_drawdown_pct: 0.42,
  max_drawdown_limit_pct: 8.0,
  portfolio_beta: 1.08,
  var_95_1d_pct: 1.40,
  halt_triggered: false,
  sector_exposures: [
    {
      sector: 'Energy / Oil & Gas',
      exposure_pct: 12.2,
      limit_pct: 30.0,
      value_paise: 12371200,
    },
    {
      sector: 'IT & Technology',
      exposure_pct: 13.7,
      limit_pct: 30.0,
      value_paise: 13936500,
    },
    {
      sector: 'Financials & Banking',
      exposure_pct: 0.0,
      limit_pct: 30.0,
      value_paise: 0,
    },
    {
      sector: 'Automotive',
      exposure_pct: 0.0,
      limit_pct: 30.0,
      value_paise: 0,
    },
    {
      sector: 'Infrastructure',
      exposure_pct: 0.0,
      limit_pct: 30.0,
      value_paise: 0,
    },
    {
      sector: 'Cash & Free Margin',
      exposure_pct: 74.1,
      limit_pct: 100.0,
      value_paise: 75144300,
    },
  ],
  gates: [
    {
      id: 'RC-01',
      name: 'Per-Trade Risk Cap',
      limit: '0.50% of equity',
      current: '0.14%',
      status: 'PASS',
      description: 'Stop distance × quantity max equity risk (hard cap 1.0%).',
    },
    {
      id: 'RC-02',
      name: 'Max Single Position Size',
      limit: '10.00% of equity',
      current: '7.85%',
      status: 'PASS',
      description: 'Maximum capital allocated to any single instrument position.',
    },
    {
      id: 'RC-03',
      name: 'Max Open Positions',
      limit: '8 positions',
      current: '2 positions',
      status: 'PASS',
      description: 'Concurrent active portfolio trades cap.',
    },
    {
      id: 'RC-04',
      name: 'Sector Allocation Limit',
      limit: '30.00% max per sector',
      current: '13.70% (IT)',
      status: 'PASS',
      description: 'Concentration limit across all stocks in any single sector.',
    },
    {
      id: 'RC-05',
      name: 'Daily Loss Circuit Breaker',
      limit: '2.00% SOD equity',
      current: '+1.45% (Net Gain)',
      status: 'PASS',
      description: 'Halt new trade entries for the remainder of the session.',
    },
    {
      id: 'RC-06',
      name: 'Max Peak Drawdown Breaker',
      limit: '8.00% peak equity',
      current: '0.42%',
      status: 'PASS',
      description: 'Peak equity circuit breaker: halt all bot trading until manual reset.',
    },
    {
      id: 'RC-07',
      name: 'Quote Freshness Gate',
      limit: '< 90 seconds',
      current: '18s latency',
      status: 'PASS',
      description: 'Block new entries if market quote data latency exceeds limit.',
    },
    {
      id: 'RC-08',
      name: 'Session Timing Rules',
      limit: '09:20 - 15:10 IST',
      current: 'Inside Active Window',
      status: 'PASS',
      description: 'No entries in first 5m / last 20m; mandatory square-off at 15:15 IST.',
    },
    {
      id: 'RC-09',
      name: 'Earnings Blackout Gate',
      limit: 'T-1 before results',
      current: 'Clean (No Blackouts)',
      status: 'PASS',
      description: 'Pre-announcement blackout: block new discretionary trade entries.',
    },
    {
      id: 'RC-10',
      name: 'News-Shock Breaker',
      limit: 'Materiality score > 0.70',
      current: 'Armed & Clear',
      status: 'PASS',
      description: 'Negative LLM sentiment shock freezes entries on affected ticker for 30m.',
    },
    {
      id: 'RC-11',
      name: 'Strategy Cooldown Breaker',
      limit: '3 consecutive losses',
      current: '0 consecutive',
      status: 'PASS',
      description: 'Pauses offending strategy engine for 1 trading session.',
    },
  ],
};

export const mockNews: NewsItem[] = [
  {
    id: 'news_01',
    headline: 'Reliance Industries reports 14% jump in Jamnagar gross refining margins ahead of consensus; O2C export realizations expand',
    source: 'Reuters',
    timestamp: '2026-11-06T10:14:22+05:30',
    ticker: 'RELIANCE',
    sentiment_score: 0.78,
    sentiment_label: 'BULLISH',
    materiality: 'HIGH',
    event_type: 'EARNINGS',
  },
  {
    id: 'news_02',
    headline: 'Infosys signs multi-year $450M cloud & generative AI transformation mandate with European tier-1 financial institution',
    source: 'NSE',
    timestamp: '2026-11-06T10:58:10+05:30',
    ticker: 'INFY',
    sentiment_score: 0.84,
    sentiment_label: 'BULLISH',
    materiality: 'HIGH',
    event_type: 'CONTRACT_WIN',
  },
  {
    id: 'news_03',
    headline: 'TCS bags ₹2,900 Cr core banking modernization extension from North American regional banking consortium',
    source: 'Bloomberg',
    timestamp: '2026-11-06T11:18:45+05:30',
    ticker: 'TCS',
    sentiment_score: 0.65,
    sentiment_label: 'BULLISH',
    materiality: 'MEDIUM',
    event_type: 'CONTRACT_WIN',
  },
  {
    id: 'news_04',
    headline: 'SEBI issues consultation paper on tightening intraday index derivatives position monitoring for institutional desks',
    source: 'NSE',
    timestamp: '2026-11-06T11:32:00+05:30',
    ticker: 'HDFCBANK',
    sentiment_score: -0.42,
    sentiment_label: 'BEARISH',
    materiality: 'MEDIUM',
    event_type: 'REGULATORY',
  },
  {
    id: 'news_05',
    headline: 'European Union Carbon Border Adjustment Mechanism (CBAM) compliance audit flags higher tariff exposure on Indian flat steel exports',
    source: 'Reuters',
    timestamp: '2026-11-06T11:41:15+05:30',
    ticker: 'TATASTEEL',
    sentiment_score: -0.76,
    sentiment_label: 'BEARISH',
    materiality: 'HIGH',
    event_type: 'REGULATORY',
  },
  {
    id: 'news_06',
    headline: 'RBI MPC minutes indicate neutral liquidity stance with overnight weighted call rate anchored near repo rate of 6.25%',
    source: 'Bloomberg',
    timestamp: '2026-11-06T12:05:30+05:30',
    ticker: 'RELIANCE',
    sentiment_score: 0.08,
    sentiment_label: 'NEUTRAL',
    materiality: 'LOW',
    event_type: 'MACRO',
  },
  {
    id: 'news_07',
    headline: 'TCS Q3 mid-quarter analyst briefing reiterates 26-28% operating margin band despite seasonal furloughs in BFSI vertical',
    source: 'NSE',
    timestamp: '2026-11-06T12:24:10+05:30',
    ticker: 'TCS',
    sentiment_score: 0.14,
    sentiment_label: 'NEUTRAL',
    materiality: 'MEDIUM',
    event_type: 'EARNINGS',
  },
  {
    id: 'news_08',
    headline: 'US department of labor weekly jobless claims print inline with consensus; Indian IT ADR implied open steady',
    source: 'Reuters',
    timestamp: '2026-11-06T12:40:00+05:30',
    ticker: 'INFY',
    sentiment_score: -0.05,
    sentiment_label: 'NEUTRAL',
    materiality: 'LOW',
    event_type: 'MACRO',
  },
];

export const mockDecisionJournal: DecisionJournalEntry[] = [
  {
    id: 'dec_01J9X8',
    timestamp: '2026-11-06T10:20:00+05:30',
    symbol: 'RELIANCE',
    strategy: 'trend_breakout',
    action: 'ENTER_LONG',
    risk_gate_result: 'PASSED',
    confidence_score: 0.88,
    llm_reasoning: `[STEP 1 · TECHNICAL SIGNAL EVALUATION]
• 5-minute bar closed at ₹2,918.40, breaking above the 20-bar Donchian high (₹2,912.00).
• Relative volume surge confirmed at 1.92x 20-day average volume (threshold: 1.80x).
• ATR(14) = ₹17.15; initial hard stop placed at 2.0x ATR (₹2,884.10), R-target at ₹2,986.00 (2.0R).

[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]
• Matched Reuters dispatch (news_01) at 10:14:22 IST: "Jamnagar gross refining margins jump 14% ahead of consensus".
• LLM Scorer output: sentiment_score = +0.78 (BULLISH), materiality = HIGH, event_type = EARNINGS.
• Signal Fusion v2 boosted raw technical conviction (0.72) by +0.16 → composite confidence = 0.88.

[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]
• RC-01 Per-Trade Risk: Stop distance ₹34.30 × 42 qty = ₹1,440.60 risk (0.14% of ₹10.14L equity <= 0.50% cap) [PASS]
• RC-04 Sector Cap: Energy exposure post-fill = 12.2% (<= 30.0% limit) [PASS]
• RC-10 News-Shock Breaker: Positive polarity (+0.78); no negative shock freeze active [PASS]
• Verdict: Issued HMAC-SHA256 signed RiskApproval #ra_9921_rel. Routed LIMIT BUY 42 RELIANCE @ ₹2,918.40.`,
  },
  {
    id: 'dec_01J9X5',
    timestamp: '2026-11-06T10:48:00+05:30',
    symbol: 'TATAMOTORS',
    strategy: 'trend_breakout',
    action: 'EXIT_SQUAREOFF',
    risk_gate_result: 'PASSED',
    confidence_score: 0.94,
    llm_reasoning: `[STEP 1 · TARGET & MOMENTUM EXHAUSTION CHECK]
• Active long position (100 qty @ ₹985.20 entry) reached upper profit target band at ₹1,004.80 (+1.99% / +2.2R).
• 5-minute RSI(14) printed 76.4 with upper wick rejection at psychological ₹1,005.00 resistance.

[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]
• No adverse breaking headlines in the last 30m window; sector sentiment neutral (+0.11).
• Profit lock rule triggered: full take-profit execution preferred over trailing stop in high-beta auto component.

[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]
• Risk-reducing exit order bypasses exposure caps by design (RC-00 Exit Priority Rule).
• Verdict: Executed square-off of 100 TATAMOTORS @ ₹1,004.80. Realized net profit: +₹1,960.00 (+2.2R).`,
  },
  {
    id: 'dec_01J9X2',
    timestamp: '2026-11-06T11:05:00+05:30',
    symbol: 'INFY',
    strategy: 'mean_reversion',
    action: 'ENTER_LONG',
    risk_gate_result: 'PASSED',
    confidence_score: 0.83,
    llm_reasoning: `[STEP 1 · TECHNICAL SIGNAL EVALUATION]
• Intraday pullback brought RSI(14) to 26.8 (below 28.0 oversold threshold) with price touching lower 2.0σ Bollinger Band at ₹1,840.50.
• 5m bullish engulfing reversal bar formed on declining sell volume; ADX(14) = 18.4 indicates mean-reverting regime.

[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]
• NSE corporate filing (news_02) at 10:58:10 IST: "$450M cloud & generative AI transformation mandate".
• LLM Scorer output: sentiment_score = +0.84 (BULLISH), materiality = HIGH, event_type = CONTRACT_WIN.
• Fundamental catalyst confirms dip is liquidity-driven rather than fundamental deterioration. Composite confidence = 0.83.

[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]
• RC-01 Per-Trade Risk: Stop ₹1,815.00 (₹25.50 risk × 75 qty = ₹1,912.50 / 0.19% of equity <= 0.50% cap) [PASS]
• RC-04 Sector Cap: IT sector exposure post-fill = 13.7% (<= 30.0% limit) [PASS]
• RC-09 Earnings Blackout: Next quarterly release in 42 days (outside T-1 blackout) [PASS]
• Verdict: Issued HMAC-SHA256 signed RiskApproval #ra_9925_infy. Routed LIMIT BUY 75 INFY @ ₹1,840.50.`,
  },
  {
    id: 'dec_01J9W9',
    timestamp: '2026-11-06T11:34:00+05:30',
    symbol: 'HDFCBANK',
    strategy: 'mean_reversion',
    action: 'SKIP_ENTRY',
    risk_gate_result: 'BLOCKED',
    confidence_score: 0.41,
    llm_reasoning: `[STEP 1 · TECHNICAL SIGNAL EVALUATION]
• Candidate flagged by mean_reversion scanner as RSI(14) touched 27.9 at ₹1,722.00.

[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]
• Detected regulatory headline (news_04) at 11:32:00 IST: "SEBI consultation paper on tightening intraday index derivatives monitoring".
• LLM Scorer output: sentiment_score = -0.42 (BEARISH), materiality = MEDIUM, event_type = REGULATORY.
• Negative regulatory drift penalized base technical score from 0.64 down to 0.41 (below 0.65 minimum entry threshold).

[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]
• RC-04 Sector Concentration & Signal Threshold Gate: Composite fusion confidence 0.41 < 0.65 minimum required conviction.
• Verdict: BLOCKED entry. Working limit order held in staging; no RiskApproval signature issued.`,
  },
  {
    id: 'dec_01J9W5',
    timestamp: '2026-11-06T11:45:00+05:30',
    symbol: 'TATASTEEL',
    strategy: 'trend_breakout',
    action: 'SKIP_ENTRY',
    risk_gate_result: 'BLOCKED',
    confidence_score: 0.29,
    llm_reasoning: `[STEP 1 · TECHNICAL SIGNAL EVALUATION]
• Nominal 5-minute high breakout flicker detected at ₹154.80 on 1.85x volume.

[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]
• Critical alert from Reuters (news_05) at 11:41:15 IST: "EU CBAM compliance audit flags higher tariff exposure on Indian flat steel exports".
• LLM Scorer output: sentiment_score = -0.76 (BEARISH), materiality = HIGH, event_type = REGULATORY.
• Severe negative polarity (-0.76) with HIGH materiality (>0.70 threshold) immediately tripped M6 News-Shock Breaker.

[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]
• RC-10 News-Shock Breaker: BREACHED — Adverse high-materiality news event (-0.76 sentiment) freezes new long entries on TATASTEEL for 30 minutes (until 12:11:15 IST).
• Verdict: BLOCKED by RC-10. Candidate discarded and logged to immutable audit trail.`,
  },
];

