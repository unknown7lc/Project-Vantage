"""Seed definitions for the config registry.

Mirrors web/src/mocks/fixtures.ts (mockConfig) so the Strategy Controls screen renders the same
keys against the live API. New keys: add here, then run `python -m app.seed` (idempotent; it
never overwrites an operator-edited value).
"""

from typing import Any

CONFIG_SEED: list[dict[str, Any]] = [
    # 1. risk
    dict(key="risk.per_trade_risk_pct", label="Per-Trade Risk Cap", group="risk", type="number",
         unit="percent_of_equity", default=0.5, min=0.05, max=1.0, step=0.05, level="sensitive",
         description="Maximum loss if the stop is hit, as a share of equity (hard cap 1.0%)."),
    dict(key="risk.max_position_size_pct", label="Max Single Position Size", group="risk",
         type="number", unit="percent_of_equity", default=10.0, min=1.0, max=25.0,
         step=0.5, level="sensitive",
         description="Maximum capital allocated to any single instrument position."),
    dict(key="risk.max_open_positions", label="Max Open Positions", group="risk", type="number",
         unit="count", default=10, min=1, max=15, step=1, level="normal",
         description="Maximum number of concurrent open positions in the portfolio."),
    dict(key="risk.daily_loss_limit_pct", label="Daily Loss Circuit Breaker", group="risk",
         type="number", unit="percent_of_equity", default=2.0, min=0.5, max=5.0,
         step=0.1, level="sensitive",
         description="Daily drawdown circuit breaker: halt new entries for remainder of session."),
    dict(key="risk.max_drawdown_limit_pct", label="Max Drawdown Circuit Breaker", group="risk",
         type="number", unit="percent_of_equity", default=8.0, min=2.0, max=15.0,
         step=0.5, level="sensitive",
         description="Peak equity drawdown circuit breaker: halt all bot trading until manual "
                     "reset."),
    dict(key="risk.quote_freshness_sec", label="Quote Freshness Threshold", group="risk",
         type="number", unit="seconds", default=90, min=15, max=300, step=1, level="normal",
         description="Stale quote threshold: block new entries if market data latency exceeds "
                     "limit."),
    # 2. strategy
    dict(key="strategy.trend_breakout.enabled", label="Trend / Breakout Momentum Engine",
         group="strategy", type="boolean", unit=None, default=True, level="sensitive",
         description="Toggle the Trend/Breakout momentum strategy engine."),
    dict(key="strategy.trend_breakout.lookback_bars", label="Breakout Lookback Window",
         group="strategy", type="number", unit="bars (5m)", default=20, min=5, max=50,
         step=1, level="normal",
         description="Lookback window for highest high / lowest low breakout detection."),
    dict(key="strategy.trend_breakout.volume_multiplier", label="Volume Surge Multiplier",
         group="strategy", type="number", unit="x 20-day ADV", default=1.8, min=1.0, max=4.0,
         step=0.1, level="normal",
         description="Minimum volume confirmation surge multiplier required for breakout "
                     "candidate."),
    dict(key="strategy.trend_breakout.opening_filter_mins", label="Opening Filter Window",
         group="strategy", type="number", unit="minutes after open", default=30, min=0, max=60,
         step=5, level="normal",
         description="Minutes after session open (09:15 IST) during which new breakout entries "
                     "are suppressed to avoid opening whipsaws."),
    dict(key="strategy.trend_breakout.min_stop_pct", label="Minimum Breakout Stop Loss %",
         group="strategy", type="number", unit="percent", default=1.0, min=0.25, max=3.0,
         step=0.05, level="normal",
         description="Minimum stop loss distance as a percentage of entry price to protect against "
                     "tight morning noise stop-outs."),
    dict(key="strategy.mean_reversion.enabled", label="Mean Reversion Engine", group="strategy",
         type="boolean", unit=None, default=True, level="sensitive",
         description="Toggle the Mean Reversion (RSI / Bollinger) strategy engine."),
    dict(key="strategy.mean_reversion.rsi_oversold", label="RSI Oversold Level",
         group="strategy", type="number", unit="RSI value", default=25, min=15, max=40,
         step=1, level="normal",
         description="RSI threshold below which candidate enters oversold buy evaluation."),
    dict(key="strategy.mean_reversion.rsi_overbought", label="RSI Overbought Level",
         group="strategy", type="number", unit="RSI value", default=72, min=60, max=85,
         step=1, level="normal",
         description="RSI threshold above which candidate enters overbought exit evaluation."),
    dict(key="strategy.decision_timeframe", label="Decision Evaluation Timeframe",
         group="strategy", type="select", unit="bar interval", default="5m",
         options=["1m", "5m"], level="normal",
         description="Timeframe for strategy entry signal evaluation (5m default, 1m alternate)."),
    dict(key="swing.enabled", label="Swing Trading Engine",
         group="strategy", type="boolean", unit=None, default=False, level="sensitive",
         description="Toggle multi-day swing holding strategy (disabled until intraday runs "
                     "clean)."),
    dict(key="swing.max_hold_days", label="Swing Max Hold Duration",
         group="strategy", type="number", unit="trading days", default=10, min=1, max=10,
         step=1, level="normal",
         description="Maximum holding duration for swing positions before forced exit."),
    # 3. universe
    dict(key="universe.sector_cap_pct", label="Sector Allocation Cap", group="universe",
         type="number", unit="percent_of_equity", default=30.0, min=10.0, max=50.0,
         step=0.5, level="sensitive",
         description="Maximum aggregate exposure across all stocks in any single sector."),
    dict(key="universe.earnings_blackout_days", label="Earnings Blackout Window",
         group="universe", type="number", unit="days before results", default=1, min=1, max=5,
         step=1, level="normal",
         description="Pre-announcement blackout window: block new discretionary trade entries."),
    # 4. execution
    dict(key="execution.order_type", label="Order Routing Type", group="execution",
         type="select", unit="order mode", default="LIMIT", options=["LIMIT", "MARKET"],
         level="sensitive",
         description="Order routing mode: LIMIT orders with price protection vs MARKET."),
    dict(key="execution.slippage_model_bps", label="Simulated Slippage Model", group="execution",
         type="number", unit="basis points", default=5, min=0, max=25, step=1, level="normal",
         description="Simulated slippage model penalty added to every paper order fill."),
    dict(key="intraday.squareoff_time", label="Intraday Mandatory Square-Off Time",
         group="execution", type="string", unit="IST time", default="15:10", level="sensitive",
         description="Mandatory session time to close all intraday positions (default 15:10 IST)."),
    dict(key="intraday.carry_to_swing_enabled", label="Intraday Carry-to-Swing Promotion",
         group="execution", type="boolean", unit=None, default=False, level="sensitive",
         description="Allow qualifying intraday breakout winners to transition into "
                     "swing positions."),
    # 5. llm
    dict(key="llm.daily_call_cap", label="Daily LLM Call Quota Cap", group="llm",
         type="number", unit="calls/day", default=60, min=10, max=100, step=5,
         level="sensitive",
         description="Hard daily cap for LLM provider API calls across all features."),
    dict(key="llm.provider_priority", label="Provider Priority Chain", group="llm",
         type="string", unit=None, default="gemini,groq,openrouter", level="normal",
         description="Comma-separated ordered fallback chain of LLM providers."),
    dict(key="llm.cache_enabled", label="Response Cache Enabled", group="llm",
         type="boolean", unit=None, default=True, level="normal",
         description="Cache structured LLM responses by content hash to conserve daily quota."),
    dict(key="llm.temperature", label="Sampling Temperature", group="llm",
         type="number", unit="float", default=0.1, min=0.0, max=1.0, step=0.05, level="normal",
         description="Sampling temperature for deterministic structured reasoning."),
]
