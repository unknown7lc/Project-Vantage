"""Pydantic response/request models. Field names and enums match contract/openapi.yaml."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ConfigValue = float | int | str | bool


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "halted"]
    mode: Literal["PAPER", "LIVE"]
    session: Literal["pre_open", "open", "closing", "closed"]
    server_time: datetime
    db_connected: bool
    last_tick_time: datetime | None = None


class FreeTierMeters(BaseModel):
    render_hours_used: float
    render_hours_limit: float
    neon_cu_hours_used: float
    neon_cu_hours_limit: float
    llm_calls_today: int
    llm_calls_limit: int


class SystemStatusResponse(BaseModel):
    tick_count_today: int
    missed_ticks_today: int
    last_tick_latency_ms: int
    free_tier_meters: FreeTierMeters


class ConfigEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    label: str
    group: str
    type: Literal["number", "string", "boolean", "select"]
    unit: str | None = None
    default: ConfigValue
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list[str] | None = None
    level: Literal["normal", "sensitive"]
    description: str
    value: ConfigValue
    version: int


class ConfigUpdateRequest(BaseModel):
    value: ConfigValue
    expected_version: int = Field(description="Version the client edited; 409 if stale.")
    reason: str | None = Field(default=None, max_length=500)


class ConfigUpdateResponse(BaseModel):
    status: Literal["APPLIED", "PENDING_CONFIRMATION"]
    entry: ConfigEntry
    change_request_id: str | None = None
    expires_at: datetime | None = None


class AuditLogEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ts: datetime
    actor: str
    action: str
    target: str | None = None
    before: Any | None = None
    after: Any | None = None
    detail: str | None = None


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    starting_capital_paise: int
    mode: Literal["PAPER", "LIVE"]
    is_active: bool
    description: str | None = None
    created_at: datetime


class TradeAlertRequest(BaseModel):
    symbol: str
    side: Literal["BUY", "SELL"]
    quantity: int
    entry_price: str | float
    stop_loss: str | float
    target: str | float
    risk_paise: int
    risk_pct: float
    size_pct: float
    strategy: str
    confidence: float = 1.0
    reasons: list[str] = Field(default_factory=list)
    risk_gate_status: str = "APPROVED (all 11 checks passed)"
    journal_id: str | None = None
    tick_time: str | None = None
    profile_id: str = "default"
    horizon: Literal["INTRADAY", "SWING"] = "INTRADAY"
    mode: Literal["PAPER", "LIVE"] = "PAPER"


class ExitAlertRequest(BaseModel):
    symbol: str
    side: Literal["BUY", "SELL"]
    quantity: int
    entry_price: str | float
    exit_price: str | float
    realized_pnl_paise: int
    realized_pnl_pct: float
    exit_reason: str
    strategy: str
    r_multiple: float | None = None
    holding_time: str | None = None
    profile_id: str = "default"
    horizon: Literal["INTRADAY", "SWING"] = "INTRADAY"
    mode: Literal["PAPER", "LIVE"] = "PAPER"


class DailyDigestRequest(BaseModel):
    target_date: str | None = Field(
        default=None, description="Optional ISO date string YYYY-MM-DD; defaults to today"
    )


class DecisionJournalEntry(BaseModel):
    id: str
    timestamp: datetime
    symbol: str
    strategy: str
    action: Literal["ENTER_LONG", "EXIT_SQUAREOFF", "SKIP_ENTRY"]
    risk_gate_result: Literal["PASSED", "BLOCKED"]
    confidence_score: float
    llm_reasoning: str


class RiskGateCheck(BaseModel):
    id: str
    name: str
    limit: str
    current: str
    status: Literal["PASS", "WARNING", "BREACHED"]
    description: str


class SectorExposure(BaseModel):
    sector: str
    exposure_pct: float
    limit_pct: float
    value_paise: int


class RiskMetricsResponse(BaseModel):
    gross_leverage: float
    max_leverage_cap: float
    daily_drawdown_pct: float
    daily_loss_limit_pct: float
    peak_drawdown_pct: float
    max_drawdown_limit_pct: float
    portfolio_beta: float
    var_95_1d_pct: float
    halt_triggered: bool
    sector_exposures: list[SectorExposure]
    gates: list[RiskGateCheck]


class NewsItemResponse(BaseModel):
    id: str
    headline: str
    source: str
    timestamp: datetime
    ticker: str
    sentiment_score: float
    sentiment_label: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    materiality: Literal["LOW", "MEDIUM", "HIGH"]
    event_type: str


class NewsFetchResponse(BaseModel):
    fetched_count: int
    normalized_count: int
    linked_count: int
    relevant_count: int
    duplicate_count: int
    persisted_count: int
    errors: list[str] = []


class NewsScoreResponse(BaseModel):
    items_evaluated: int
    items_scored: int
    scores_created: int
    batches_executed: int
    llm_calls: int
    quota_exceeded: bool
    errors: list[str] = []


class PortfolioSummaryResponse(BaseModel):
    initial_capital_paise: int
    total_equity_paise: int
    available_margin_paise: int
    day_pnl_paise: int
    day_pnl_pct: float
    currency: str = "INR"
    open_positions_count: int
    peak_equity_paise: int = 0


class PositionResponse(BaseModel):
    id: str
    profile_id: str | None = None
    symbol: str
    side: str
    horizon: str | None = "INTRADAY"
    quantity: int
    entry_price: str
    current_price: str
    unrealized_pnl_paise: int
    unrealized_pnl_pct: float
    stop_loss: str
    target: str
    strategy: str
    opened_at: datetime


class OrderResponse(BaseModel):
    id: str
    profile_id: str | None = None
    symbol: str
    side: str
    horizon: str | None = "INTRADAY"
    order_type: str
    quantity: int
    price: str
    trigger_price: str | None = None
    status: str
    strategy: str
    placed_at: datetime
    filled_at: datetime | None = None
    filled_price: str | None = None
    slippage_bps: float | None = None


class ClosedTradeResponse(BaseModel):
    id: str
    profile_id: str | None = None
    symbol: str
    side: str
    horizon: str | None = "INTRADAY"
    quantity: int
    entry_price: str
    exit_price: str
    realized_pnl_paise: int
    realized_pnl_pct: float
    strategy: str
    opened_at: datetime
    closed_at: datetime
    exit_reason: str
    r_multiple: float


class UniverseSymbolResponse(BaseModel):
    symbol: str
    name: str
    sector: str
    ltp: str | None = None
    change_pct: float | None = None
    last_updated: datetime | None = None


class ChartCandleItem(BaseModel):
    time: int
    open: str
    high: str
    low: str
    close: str
    volume: int


class ChartIndicatorsResponse(BaseModel):
    ema_fast: str | None = None
    ema_slow: str | None = None
    rsi_14: float | None = None
    atr_14: str | None = None
    vwap: str | None = None
    volume_avg: str | None = None
    trend: str | None = None
    warmed_up: bool = False


class ChartCandlesResponse(BaseModel):
    symbol: str
    timeframe: str
    source: str
    candles: list[ChartCandleItem]
    ltp: str | None = None
    day_high: str | None = None
    day_low: str | None = None
    day_volume: int = 0
    indicators: ChartIndicatorsResponse


class EarningsEventResponse(BaseModel):
    """Quarterly earnings announcement event conforming to OpenAPI schema (WP-50)."""

    id: str
    symbol: str
    company_name: str
    announcement_date: str
    fiscal_quarter: str
    status: str
    blackout_active: bool
    blackout_start: str | None = None
    blackout_end: str | None = None
    consensus_eps: float | None = None
    actual_eps: float | None = None
    surprise_pct: float | None = None
    post_earnings_move_pct: float | None = None
    llm_summary: str | None = None


class EarningsDetectionResponse(BaseModel):
    """Response returned when triggering announcement detection."""

    detected_count: int
    events: list[EarningsEventResponse]


class EarningsReportResponse(BaseModel):
    """Detailed quarterly financial statements and extracted metrics (WP-51)."""

    id: str
    event_id: str | None = None
    symbol: str
    fiscal_quarter: str
    report_date: str
    revenue_cr: float
    ebitda_cr: float
    pat_cr: float
    ebitda_margin_pct: float
    yoy_revenue_growth_pct: float
    yoy_pat_growth_pct: float
    qoq_revenue_growth_pct: float | None = None
    qoq_pat_growth_pct: float | None = None
    eps: float | None = None
    headline_surprise: str
    guidance_summary: str | None = None
    one_offs: list[str] = Field(default_factory=list)
    raw_text_snippet: str | None = None
    source_url: str | None = None
    source_type: str = "EXCHANGE_FILING"
    extraction_model: str | None = None


class EarningsReportListResponse(BaseModel):
    """Response returned when fetching earnings reports."""

    count: int
    reports: list[EarningsReportResponse]


class EarningsExtractRequest(BaseModel):
    """Request payload for extracting quarterly financials from filing/announcement."""

    ticker: str = Field(min_length=1, max_length=32)
    text: str | None = Field(default=None, max_length=500_000)
    pdf_base64: str | None = Field(default=None, max_length=4_000_000)
    xbrl_xml: str | None = Field(default=None, max_length=1_000_000)
    quarter: str | None = Field(default=None, max_length=32)
    save: bool = True
    use_llm: bool = True


class EarningsExtractResponse(BaseModel):
    """Result of quarterly report forensic extraction."""

    report: EarningsReportResponse
    extraction_model: str
    elapsed_ms: float
    fallback_used: bool
    blackout_lifted: bool


class EarningsDriftSignalResponse(BaseModel):
    """Post-announcement earnings surprise & drift signal (WP-52)."""

    symbol: str
    fiscal_quarter: str
    report_date: str
    headline_surprise: str
    surprise_score: float
    yoy_revenue_growth_pct: float
    yoy_pat_growth_pct: float
    ebitda_margin_pct: float
    eps_surprise_pct: float | None = None
    direction: str
    drift_eligible: bool
    age_days: int
    guidance_summary: str | None = None
    one_offs: list[str] = Field(default_factory=list)
    rationale: str


class BacktestRunRequest(BaseModel):
    """Request payload to trigger a backtest simulation run (WP-80)."""

    name: str = Field(min_length=1, max_length=200)
    strategy: Literal["all", "trend_breakout", "mean_reversion", "earnings_drift"] = "all"
    date_from: date
    date_to: date
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    use_news_filter: bool = True
    initial_capital_paise: int = Field(default=10_000_000, gt=0)
    symbols: list[str] | None = None


class BacktestEquityPointSchema(BaseModel):
    timestamp: str
    equity_paise: int
    benchmark_paise: int
    drawdown_pct: float


class MonthlyReturnSchema(BaseModel):
    year: int
    month: int
    return_pct: float


class MonteCarloBandSchema(BaseModel):
    step: int
    p05_paise: int
    p25_paise: int
    p50_paise: int
    p75_paise: int
    p95_paise: int


class BacktestTradeSchema(BaseModel):
    id: str
    symbol: str
    side: Literal["BUY", "SELL"]
    quantity: int
    entry_date: str
    exit_date: str
    entry_price: str
    exit_price: str
    pnl_paise: int
    pnl_pct: float
    r_multiple: float
    exit_reason: str


class SensitivityPointSchema(BaseModel):
    value: float
    sharpe: float
    cagr: float
    max_dd: float


class ParameterSensitivitySchema(BaseModel):
    parameter: str
    values: list[SensitivityPointSchema]


class BacktestSummaryResponse(BaseModel):
    """High-level summary metrics for one historical backtest run."""

    id: str
    name: str
    strategy: str
    date_from: str
    date_to: str
    initial_capital_paise: int
    final_equity_paise: int
    total_pnl_paise: int
    cagr_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown_pct: float
    profit_factor: float
    win_rate_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    expectancy_r: float
    slippage_bps: float
    taxes_and_charges_paise: int
    gates_passed: bool


class BacktestDetailResponse(BacktestSummaryResponse):
    """Full backtest evaluation including equity curves, Monte Carlo, trades & sensitivity."""

    equity_curve: list[BacktestEquityPointSchema]
    monthly_returns: list[MonthlyReturnSchema]
    monte_carlo_bands: list[MonteCarloBandSchema]
    trade_log: list[BacktestTradeSchema]
    sensitivity: list[ParameterSensitivitySchema]


class BurnInCheckSchema(BaseModel):
    """Single M1 readiness check inside a burn-in report (WP-70)."""

    name: str
    status: Literal["PASS", "WARN", "FAIL"]
    detail: str


class BurnInErrorSchema(BaseModel):
    """Recent failed tick entry."""

    started_at: str
    error: str


class BurnInOperationalSchema(BaseModel):
    """Operational reliability metrics for the burn-in window."""

    total_ticks: int
    ok_ticks: int
    skipped_ticks: int
    failed_ticks: int
    running_ticks: int
    uptime_pct: float
    trading_days_observed: int
    cold_starts: int
    latency_ms_median: float | None = None
    latency_ms_p95: float | None = None
    latency_ms_max: int | None = None
    rss_mb_max: int | None = None
    rss_mb_avg: float | None = None
    rss_budget_mb: int
    system_mode: str
    system_halted: bool
    recent_errors: list[BurnInErrorSchema] = Field(default_factory=list)


class BurnInQuotasSchema(BaseModel):
    """Free-tier compute, LLM cap, and audit guardrail metrics."""

    render_hours_used: float
    neon_cu_hours_used: float
    llm_calls_total: int
    llm_calls_failed: int
    llm_calls_quota_exceeded: int
    llm_calls_cache_hits: int
    llm_max_daily_calls: int
    llm_daily_cap: int
    audit_events_total: int
    kill_switch_events: int
    config_changes: int
    quota_alerts: int


class BurnInTradingSchema(BaseModel):
    """Execution quality and closed-trade summary metrics."""

    fee_drag_pct: float
    avg_entry_slippage_bps: float | None = None
    avg_exit_slippage_bps: float | None = None
    order_fill_rate_pct: float
    blocked_decisions_count: int
    summary: dict[str, Any]


class BurnInReportResponse(BaseModel):
    """Read-only burn-in monitoring and weekly review report (WP-70)."""

    generated_at: str
    profile_id: str
    since: str
    until: str
    days: int
    overall_status: Literal["PASS", "WARN", "FAIL"]
    checks: list[BurnInCheckSchema]
    operational: BurnInOperationalSchema
    quotas: BurnInQuotasSchema
    trading: BurnInTradingSchema





