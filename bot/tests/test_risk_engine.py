"""Comprehensive tests for WP-30 Risk Engine v1, RiskApproval, and 11 Autonomous Risk Gates.

Covers:
  - Unit tests proving every gate triggers: RC-01 through RC-11, swing, and cash.
  - Cryptographic HMAC signing, verification, tampering detection, and 30-second TTL expiry.
  - Property test proving PaperBroker raises when called without a valid RiskApproval.
  - Startup self-check failing loudly when any required gate input is missing.
  - Integration test through the tick engine proving inputs are populated.
  - GET /api/v1/risk/metrics API endpoint contract validation.
"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.engine.memory import InMemoryAccountStore, InMemoryBarSource
from app.engine.ports import ProfileSpec
from app.engine.tick import EngineSettings, run_tick
from app.main import app
from app.market_clock import IST
from app.models import Base, Profile
from app.paper.account import EntryOrder, PaperAccount
from app.paper.accounting import Position
from app.paper.broker import PaperBroker
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.risk.engine import MissingRiskInputError, RiskEngine
from app.risk.gates import (
    eval_cash_sufficiency,
    eval_rc01_per_trade_risk,
    eval_rc02_position_size,
    eval_rc03_max_open_positions,
    eval_rc04_sector_allocation,
    eval_rc05_daily_loss,
    eval_rc06_peak_drawdown,
    eval_rc07_quote_freshness,
    eval_rc08_session_timing,
    eval_rc09_earnings_blackout,
    eval_rc10_news_shock,
    eval_rc11_strategy_cooldown,
    eval_swing_eligibility,
)
from app.risk.hmac import (
    DEFAULT_DEV_SECRET,
    InvalidRiskApprovalError,
    RiskApprovalExpiredError,
    RiskApprovalSignatureError,
    sign_approval,
    verify_approval,
)
from app.risk.models import (
    GateStatus,
    MarketRiskState,
    NewsScoreItem,
    PortfolioRiskContext,
    RiskApproval,
    RiskRejection,
)
from app.strategy.base import SignalCandidate
from app.strategy.breakout import TrendBreakoutStrategy
from app.strategy.engine import VantageStrategyV1


def _ts(minute: int = 30, hour: int = 10, day: int = 23) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


def _cand(
    symbol: str = "RELIANCE",
    side: Side = Side.BUY,
    stop_loss: Decimal = Decimal("2450.00"),
    target: Decimal = Decimal("2600.00"),
    limit_price: Decimal = Decimal("2500.00"),
    strategy: str = "trend_breakout",
    horizon: Horizon = Horizon.INTRADAY,
    confidence: float = 0.85,
) -> SignalCandidate:
    return SignalCandidate(
        symbol=symbol,
        side=side,
        strategy=strategy,
        stop_loss=stop_loss,
        target=target,
        confidence=confidence,
        horizon=horizon,
        limit_price=limit_price,
        reasons=["Donchian breakout", "Volume surge 2.1x"],
    )


def _portfolio(
    equity: int = 100_000_00,  # ₹1,00,000
    cash: int = 100_000_00,
    sod_equity: int = 100_000_00,
    peak_equity: int = 100_000_00,
    daily_realized: int = 0,
    unrealized: int = 0,
    positions: dict[int, Position] | None = None,
    closed_trades: list | None = None,
    pending_entries: list | None = None,
) -> PortfolioRiskContext:
    return PortfolioRiskContext(
        equity_paise=equity,
        cash_paise=cash,
        positions=positions or {},
        start_of_day_equity_paise=sod_equity,
        peak_equity_paise=peak_equity,
        daily_realized_pnl_paise=daily_realized,
        unrealized_pnl_paise=unrealized,
        closed_trades=closed_trades or [],
        pending_entries=pending_entries or [],
    )


def _market(
    now: datetime | None = None,
    symbol: str = "RELIANCE",
) -> MarketRiskState:
    t = now or _ts()
    return MarketRiskState(
        now=t,
        quote_timestamps={symbol: t},
    )


# ===========================================================================
# 1. Unit Tests for the 11 Autonomous Risk Gates
# ===========================================================================


def test_rc01_per_trade_risk_triggers_on_zero_stop_or_excessive_risk():
    cand = _cand(stop_loss=Decimal("2500.00"), limit_price=Decimal("2500.00"))
    res, stop_dist, qty = eval_rc01_per_trade_risk(
        cand, _portfolio(), {"risk.per_trade_risk_pct": 0.5}, cand.limit_price
    )
    assert not res.passed
    assert res.status == GateStatus.BREACHED
    assert "Invalid stop distance <= 0" in res.message
    assert qty == 0

    # Stop distance too wide for single share within risk budget (₹500 risk)
    # Stop distance ₹600 > ₹500 risk budget
    cand_wide = _cand(stop_loss=Decimal("1900.00"), limit_price=Decimal("2500.00"))
    res_wide, _, qty_wide = eval_rc01_per_trade_risk(
        cand_wide, _portfolio(), {"risk.per_trade_risk_pct": 0.5}, cand_wide.limit_price
    )
    assert not res_wide.passed
    assert qty_wide == 0
    assert "exceeds risk budget" in res_wide.message

    # Valid stop distance ₹50 allows up to 10 shares (₹500 budget)
    cand_ok = _cand(stop_loss=Decimal("2450.00"), limit_price=Decimal("2500.00"))
    res_ok, _, qty_ok = eval_rc01_per_trade_risk(
        cand_ok, _portfolio(), {"risk.per_trade_risk_pct": 0.5}, cand_ok.limit_price
    )
    assert res_ok.passed
    assert qty_ok == 10


def test_rc02_position_size_triggers_when_share_price_exceeds_cap():
    # Capital allocated to single position capped at 10% (₹10,000)
    # Share price ₹15,000 exceeds ₹10,000 cap
    cand_expensive = _cand(limit_price=Decimal("15000.00"), stop_loss=Decimal("14900.00"))
    res, qty = eval_rc02_position_size(
        cand_expensive,
        _portfolio(),
        {"risk.max_position_size_pct": 10.0},
        cand_expensive.limit_price,
    )
    assert not res.passed
    assert res.status == GateStatus.BREACHED
    assert "exceeds position cap" in res.message
    assert qty == 0

    # Normal share price ₹2,500 allows up to 4 shares within ₹10,000 cap
    cand_normal = _cand(limit_price=Decimal("2500.00"), stop_loss=Decimal("2450.00"))
    res_ok, qty_ok = eval_rc02_position_size(
        cand_normal,
        _portfolio(),
        {"risk.max_position_size_pct": 10.0},
        cand_normal.limit_price,
    )
    assert res_ok.passed
    assert qty_ok == 4


def test_rc03_max_open_positions_triggers_at_cap_and_on_duplicates():
    # 1. Existing position duplicate
    pos = Position(
        id=1,
        symbol="RELIANCE",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("2500.00"),
        stop_loss=Decimal("2450.00"),
        target=Decimal("2600.00"),
        initial_stop_loss=Decimal("2450.00"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        opened_at=_ts(),
        entry_fees_paise=100,
    )
    port_with_pos = _portfolio(positions={1: pos})
    res_dup = eval_rc03_max_open_positions(_cand(symbol="RELIANCE"), port_with_pos, {})
    assert not res_dup.passed
    assert "Position already open for RELIANCE" in res_dup.message

    # 2. Portfolio count at cap
    dummy_positions = {
        i: Position(
            id=i,
            symbol=f"SYM{i}",
            side=Side.BUY,
            quantity=1,
            entry_price=Decimal("100.00"),
            stop_loss=Decimal("90.00"),
            target=Decimal("110.00"),
            initial_stop_loss=Decimal("90.00"),
            strategy="test",
            horizon=Horizon.INTRADAY,
            opened_at=_ts(),
            entry_fees_paise=10,
        )
        for i in range(1, 9)
    }
    port_full = _portfolio(positions=dummy_positions)
    res_cap = eval_rc03_max_open_positions(
        _cand(symbol="TCS"), port_full, {"risk.max_open_positions": 8}
    )
    assert not res_cap.passed
    assert "Active positions (8) at portfolio cap (8)" in res_cap.message

    # 3. Under cap allows entry
    res_ok = eval_rc03_max_open_positions(
        _cand(symbol="TCS"), _portfolio(), {"risk.max_open_positions": 8}
    )
    assert res_ok.passed


def test_rc04_sector_allocation_triggers_when_sector_cap_exceeded():
    # RELIANCE is Energy. Max sector cap is 30% = ₹30,000 on ₹1,00,000 equity.
    # Existing Energy position is ₹28,000.
    pos_energy = Position(
        id=1,
        symbol="ONGC",
        side=Side.BUY,
        quantity=100,
        entry_price=Decimal("280.00"),  # ₹28,000
        stop_loss=Decimal("270.00"),
        target=Decimal("300.00"),
        initial_stop_loss=Decimal("270.00"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        opened_at=_ts(),
        entry_fees_paise=50,
    )
    port = _portfolio(positions={1: pos_energy})
    market = _market(symbol="RELIANCE")

    # Order for 2 shares of RELIANCE @ ₹2,500 = ₹5,000.
    # Projected Energy exposure = ₹28,000 + ₹5,000 = ₹33,000 (33% > 30% cap)
    res = eval_rc04_sector_allocation(
        _cand(symbol="RELIANCE"),
        port,
        market,
        {"universe.sector_cap_pct": 30.0},
        entry_price=Decimal("2500.00"),
        quantity=2,
    )
    assert not res.passed
    assert "exceeds 30.0% cap" in res.message

    # Diversified sector order (TCS is IT) passes
    res_it = eval_rc04_sector_allocation(
        _cand(symbol="TCS"),
        port,
        market,
        {"universe.sector_cap_pct": 30.0},
        entry_price=Decimal("3450.00"),
        quantity=2,
    )
    assert res_it.passed


def test_rc05_daily_loss_circuit_breaker_triggers():
    # 2.0% of SOD equity ₹1,00,000 = ₹2,000 loss limit.
    # Daily realized loss = ₹2,500
    port_loss = _portfolio(sod_equity=100_000_00, daily_realized=-2500_00)
    res = eval_rc05_daily_loss(port_loss, {"risk.daily_loss_limit_pct": 2.0})
    assert not res.passed
    assert res.status == GateStatus.BREACHED
    assert "Daily loss ₹2500.00 (2.50%) reached 2.0% circuit breaker" in res.message

    # Positive or small loss passes
    port_ok = _portfolio(sod_equity=100_000_00, daily_realized=1500_00)
    res_ok = eval_rc05_daily_loss(port_ok, {"risk.daily_loss_limit_pct": 2.0})
    assert res_ok.passed


def test_rc05_session_pnl_vs_lifetime_cumulative_pnl():
    """Gate RC-05 evaluates session-scoped daily PnL and does not trip on historical drawdowns."""
    from app.paper.accounting import ClosedTrade
    from app.paper.common import ExitReason

    now = _ts(hour=10, minute=0, day=23)  # Monday morning
    past_ts = _ts(hour=14, minute=0, day=20)  # Friday afternoon

    # 1. Account with -₹5,000 historical drawdown from Friday (5% loss on ₹1,00,000 starting cap)
    acct = PaperAccount("default", 100_000_00)
    acct.cash_paise = 95_000_00
    acct.realized_net_pnl_paise = -5000_00

    past_trade = ClosedTrade(
        position_id=1,
        symbol="TCS",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("3500.00"),
        exit_price=Decimal("3000.00"),
        opened_at=past_ts - timedelta(hours=1),
        closed_at=past_ts,
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        exit_reason=ExitReason.STOP_LOSS,
        gross_pnl_paise=-5000_00,
        fees_paise=0,
        net_pnl_paise=-5000_00,
        r_multiple=Decimal("-1.0"),
    )
    acct.closed_trades = [past_trade]

    # Context constructed as_of Monday morning:
    # daily_realized_pnl_paise must be 0, start_of_day_equity_paise must be 95,000
    port = PortfolioRiskContext.from_account(acct, as_of=now)
    assert port.daily_realized_pnl_paise == 0
    assert port.start_of_day_equity_paise == 95_000_00
    assert port.equity_paise == 95_000_00

    # RC-05 daily circuit breaker (2.0%) MUST PASS because Monday has 0 loss
    res = eval_rc05_daily_loss(port, {"risk.daily_loss_limit_pct": 2.0})
    assert res.passed
    assert res.status == GateStatus.PASS

    # 2. Now simulate a new loss occurring TODAY on Monday of ₹2,500 (> 2% of ₹95,000 = ₹1,900)
    today_trade = ClosedTrade(
        position_id=2,
        symbol="INFY",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("1500.00"),
        exit_price=Decimal("1250.00"),
        opened_at=now - timedelta(minutes=30),
        closed_at=now - timedelta(minutes=5),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        exit_reason=ExitReason.STOP_LOSS,
        gross_pnl_paise=-2500_00,
        fees_paise=0,
        net_pnl_paise=-2500_00,
        r_multiple=Decimal("-1.0"),
    )
    acct.closed_trades.append(today_trade)
    acct.cash_paise = 92_500_00
    acct.realized_net_pnl_paise = -7500_00

    port_breached = PortfolioRiskContext.from_account(acct, as_of=now)
    assert port_breached.daily_realized_pnl_paise == -2500_00
    assert port_breached.start_of_day_equity_paise == 95_000_00
    res_breach = eval_rc05_daily_loss(port_breached, {"risk.daily_loss_limit_pct": 2.0})
    assert not res_breach.passed
    assert res_breach.status == GateStatus.BREACHED
    assert "2.63%" in res_breach.message


def test_portfolio_risk_context_robustness_dict_trades_and_sod_calc():
    """PortfolioRiskContext.from_account handles dict trades, naive timestamps, and auto-sod."""
    now = _ts(hour=10, minute=0, day=23)  # Monday morning
    acct = PaperAccount("default", 100_000_00)
    acct.cash_paise = 96_000_00

    # 1. Dict-based trade representation (from JSON snapshot)
    dict_trade_today = {
        "symbol": "INFY",
        "closed_at": now.isoformat(),
        "net_pnl_paise": -2000_00,
    }
    dict_trade_past = {
        "symbol": "TCS",
        "closed_at": (now - timedelta(days=2)).isoformat(),
        "net_pnl_paise": 5000_00,
    }

    port = PortfolioRiskContext.from_account(
        acct,
        as_of=now,
        closed_trades=[dict_trade_today, dict_trade_past],
    )
    assert port.daily_realized_pnl_paise == -2000_00
    # SOD equity = current equity (96k) - day pnl (-2k) = 98k
    assert port.start_of_day_equity_paise == 98_000_00

    # 2. When daily_realized_pnl_paise is explicitly passed without start_of_day_equity_paise
    port_explicit = PortfolioRiskContext.from_account(
        acct,
        daily_realized_pnl_paise=-1000_00,
    )
    # SOD equity auto-computes: 96k - (-1k) = 97k (not starting_capital_paise fallback)
    assert port_explicit.start_of_day_equity_paise == 97_000_00

    # 3. Explicit empty list closed_trades=[] does not fall back to account.closed_trades
    from app.paper.accounting import ClosedTrade
    from app.paper.common import ExitReason

    acct.closed_trades = [
        ClosedTrade(
            position_id=1,
            symbol="INFY",
            side=Side.BUY,
            quantity=10,
            entry_price=Decimal("1500.00"),
            exit_price=Decimal("1250.00"),
            opened_at=now - timedelta(minutes=30),
            closed_at=now,
            strategy="trend_breakout",
            horizon=Horizon.INTRADAY,
            exit_reason=ExitReason.STOP_LOSS,
            gross_pnl_paise=-2500_00,
            fees_paise=0,
            net_pnl_paise=-2500_00,
            r_multiple=Decimal("-1.0"),
        )
    ]
    port_empty = PortfolioRiskContext.from_account(
        acct,
        as_of=now,
        closed_trades=[],  # Explicit empty sequence
    )
    assert port_empty.daily_realized_pnl_paise == 0
    assert len(port_empty.closed_trades) == 0


def test_rc06_max_peak_drawdown_breaker_triggers():
    # Peak equity ₹1,00,000, current equity ₹91,000 (drawdown ₹9,000 = 9.0% > 8.0% breaker)
    port_dd = _portfolio(equity=91_000_00, peak_equity=100_000_00)
    res = eval_rc06_peak_drawdown(port_dd, {"risk.max_drawdown_limit_pct": 8.0})
    assert not res.passed
    assert res.status == GateStatus.BREACHED
    assert "Peak drawdown ₹9000.00 (9.00%) exceeds 8.0% circuit breaker" in res.message

    # Minor drawdown passes
    port_ok = _portfolio(equity=98_000_00, peak_equity=100_000_00)
    res_ok = eval_rc06_peak_drawdown(port_ok, {"risk.max_drawdown_limit_pct": 8.0})
    assert res_ok.passed


def test_rc07_quote_freshness_gate_triggers_on_stale_data():
    now = _ts()
    # 1. Stale quote (120 seconds old > 90s limit)
    stale_ts = now - timedelta(seconds=120)
    market_stale = MarketRiskState(now=now, quote_timestamps={"RELIANCE": stale_ts})
    res_stale = eval_rc07_quote_freshness(
        _cand(symbol="RELIANCE"), market_stale, {"risk.quote_freshness_sec": 90}
    )
    assert not res_stale.passed
    assert "latency 120s exceeds 90s limit" in res_stale.message

    # 2. Missing quote timestamp
    market_missing = MarketRiskState(now=now, quote_timestamps={})
    res_missing = eval_rc07_quote_freshness(
        _cand(symbol="RELIANCE"), market_missing, {"risk.quote_freshness_sec": 90}
    )
    assert not res_missing.passed
    assert "Missing market quote timestamp" in res_missing.message

    # 3. Fresh quote (15s latency)
    fresh_ts = now - timedelta(seconds=15)
    market_fresh = MarketRiskState(now=now, quote_timestamps={"RELIANCE": fresh_ts})
    res_ok = eval_rc07_quote_freshness(
        _cand(symbol="RELIANCE"), market_fresh, {"risk.quote_freshness_sec": 90}
    )
    assert res_ok.passed


def test_rc08_session_timing_rules_trigger():
    # 1. Opening 5m (09:17 IST)
    market_open = MarketRiskState(now=_ts(hour=9, minute=17))
    res_open = eval_rc08_session_timing(market_open, {})
    assert not res_open.passed
    assert "opening 5m volatility window" in res_open.message

    # 2. After square-off cutoff (15:12 IST >= 15:10 cutoff)
    market_close = MarketRiskState(now=_ts(hour=15, minute=12))
    res_close = eval_rc08_session_timing(market_close, {"intraday.squareoff_time": "15:10"})
    assert not res_close.passed
    assert "after square-off cutoff" in res_close.message

    # 3. Outside market hours (08:30 IST)
    market_early = MarketRiskState(now=_ts(hour=8, minute=30))
    res_early = eval_rc08_session_timing(market_early, {})
    assert not res_early.passed
    assert "closed" in res_early.message

    # 4. Active window (10:30 IST)
    market_ok = MarketRiskState(now=_ts(hour=10, minute=30))
    res_ok = eval_rc08_session_timing(market_ok, {"intraday.squareoff_time": "15:10"})
    assert res_ok.passed


def test_rc09_earnings_blackout_triggers_on_t_minus_1_and_swing_hold():
    now = _ts(day=23)  # 2026-11-23
    today_d = now.date()

    # 1. Results tomorrow (T-1) blocks technical entry
    tomorrow_d = today_d + timedelta(days=1)
    market_t1 = MarketRiskState(now=now, earnings_calendar={"RELIANCE": tomorrow_d})
    res_t1 = eval_rc09_earnings_blackout(
        _cand(symbol="RELIANCE"), market_t1, {"universe.earnings_blackout_days": 1}
    )
    assert not res_t1.passed
    assert "in T-1 blackout" in res_t1.message

    # 2. Earnings strategy owns the trade and bypasses blackout
    cand_strat = _cand(symbol="RELIANCE", strategy="earnings_event")
    res_strat = eval_rc09_earnings_blackout(cand_strat, market_t1, {})
    assert res_strat.passed
    assert "specialized earnings strategy" in res_strat.message

    # 3. Swing hold: results in 5 days inside 10-day hold window blocks swing
    in_5d = today_d + timedelta(days=5)
    market_swing = MarketRiskState(now=now, earnings_calendar={"RELIANCE": in_5d})
    cand_swing = _cand(symbol="RELIANCE", horizon=Horizon.SWING)
    res_swing = eval_rc09_earnings_blackout(cand_swing, market_swing, {"swing.max_hold_days": 10})
    assert not res_swing.passed
    assert "inside swing hold window (10 days)" in res_swing.message

    # 4. Results in 45 days is clean
    in_45d = today_d + timedelta(days=45)
    market_clean = MarketRiskState(now=now, earnings_calendar={"RELIANCE": in_45d})
    res_clean = eval_rc09_earnings_blackout(_cand(symbol="RELIANCE"), market_clean, {})
    assert res_clean.passed


def test_rc10_news_shock_breaker_triggers_on_negative_high_materiality():
    now = _ts()

    # 1. High materiality negative news 10 minutes ago blocks BUY
    item_shock = NewsScoreItem(
        ticker="RELIANCE",
        timestamp=now - timedelta(minutes=10),
        sentiment_score=-0.85,
        sentiment_label="BEARISH",
        materiality="HIGH",
        materiality_score=0.92,
    )
    market_shock = MarketRiskState(now=now, news_scores=[item_shock])
    res_shock = eval_rc10_news_shock(_cand(symbol="RELIANCE", side=Side.BUY), market_shock, {})
    assert not res_shock.passed
    assert "Adverse news on RELIANCE 10m ago" in res_shock.message

    # 2. News 45m ago (> 30m window) passes
    item_old = NewsScoreItem(
        ticker="RELIANCE",
        timestamp=now - timedelta(minutes=45),
        sentiment_score=-0.85,
        sentiment_label="BEARISH",
        materiality="HIGH",
    )
    market_old = MarketRiskState(now=now, news_scores=[item_old])
    res_old = eval_rc10_news_shock(_cand(symbol="RELIANCE"), market_old, {})
    assert res_old.passed

    # 3. Positive news passes
    item_pos = NewsScoreItem(
        ticker="RELIANCE",
        timestamp=now - timedelta(minutes=5),
        sentiment_score=0.75,
        sentiment_label="BULLISH",
        materiality="HIGH",
    )
    market_pos = MarketRiskState(now=now, news_scores=[item_pos])
    res_pos = eval_rc10_news_shock(_cand(symbol="RELIANCE"), market_pos, {})
    assert res_pos.passed


def test_rc11_strategy_cooldown_triggers_after_3_consecutive_losses():
    now = _ts()

    class _MockTrade:
        def __init__(self, strategy: str, net_pnl: int, closed_at: datetime | None = None):
            self.strategy = strategy
            self.realized_pnl_paise = net_pnl
            self.closed_at = closed_at or now

    # 3 consecutive losses for trend_breakout today
    trades_losses = [
        _MockTrade("trend_breakout", -500_00, now - timedelta(minutes=30)),
        _MockTrade("trend_breakout", -700_00, now - timedelta(minutes=20)),
        _MockTrade("trend_breakout", -350_00, now - timedelta(minutes=10)),
    ]
    port_cool = _portfolio(closed_trades=trades_losses)
    res_cool = eval_rc11_strategy_cooldown(
        _cand(strategy="trend_breakout"),
        port_cool,
        MarketRiskState(now=now),
        {"risk.strategy_cooldown_losses": 3},
    )
    assert not res_cool.passed
    assert "paused after 3 consecutive losses" in res_cool.message

    # Win breaks streak
    trades_mixed = [
        _MockTrade("trend_breakout", -500_00, now - timedelta(minutes=30)),
        _MockTrade("trend_breakout", 1200_00, now - timedelta(minutes=20)),
        _MockTrade("trend_breakout", -350_00, now - timedelta(minutes=10)),
    ]
    port_ok = _portfolio(closed_trades=trades_mixed)
    res_ok = eval_rc11_strategy_cooldown(
        _cand(strategy="trend_breakout"),
        port_ok,
        MarketRiskState(now=now),
        {"risk.strategy_cooldown_losses": 3},
    )
    assert res_ok.passed

    # Cross-day expiry: 3 consecutive losses from yesterday do NOT block today
    yesterday = now - timedelta(days=1)
    trades_yesterday = [
        _MockTrade("trend_breakout", -500_00, yesterday - timedelta(minutes=30)),
        _MockTrade("trend_breakout", -700_00, yesterday - timedelta(minutes=20)),
        _MockTrade("trend_breakout", -350_00, yesterday - timedelta(minutes=10)),
    ]
    port_yest = _portfolio(closed_trades=trades_yesterday)
    res_yest = eval_rc11_strategy_cooldown(
        _cand(strategy="trend_breakout"),
        port_yest,
        MarketRiskState(now=now),
        {"risk.strategy_cooldown_losses": 3},
    )
    assert res_yest.passed
    assert "0 consecutive losses" in res_yest.current

    # Cross-strategy isolation in compute_risk_metrics + cross-day expiry
    engine = RiskEngine()
    mixed_strats_today = [
        _MockTrade("trend_breakout", -500_00, yesterday),
        _MockTrade("trend_breakout", -700_00, yesterday),
        _MockTrade("trend_breakout", -350_00, yesterday),
        _MockTrade("trend_breakout", -100_00, now - timedelta(minutes=40)),
        _MockTrade("mean_reversion", -200_00, now - timedelta(minutes=30)),
        _MockTrade("trend_breakout", -150_00, now - timedelta(minutes=20)),
        _MockTrade("mean_reversion", -250_00, now - timedelta(minutes=10)),
    ]
    metrics_ok = engine.compute_risk_metrics(
        _portfolio(closed_trades=mixed_strats_today),
        MarketRiskState(now=now),
        {"risk.strategy_cooldown_losses": 3},
    )
    rc11_gate = next(g for g in metrics_ok.gates if g.id == "RC-11")
    assert rc11_gate.status == "PASS"
    assert rc11_gate.current == "2 consecutive"

    # 3 consecutive losses in one strategy today trips RC-11 in compute_risk_metrics
    breached_today = mixed_strats_today + [
        _MockTrade("trend_breakout", -120_00, now - timedelta(minutes=5)),
    ]
    metrics_breached = engine.compute_risk_metrics(
        _portfolio(closed_trades=breached_today),
        MarketRiskState(now=now),
        {"risk.strategy_cooldown_losses": 3},
    )
    rc11_breached = next(g for g in metrics_breached.gates if g.id == "RC-11")
    assert rc11_breached.status == "BREACHED"
    assert rc11_breached.current == "3 consecutive"


def test_swing_eligibility_triggers_when_swing_disabled():
    cand_swing = _cand(horizon=Horizon.SWING)
    # 1. swing.enabled = false blocks
    res_dis = eval_swing_eligibility(cand_swing, _portfolio(), _market(), {"swing.enabled": False})
    assert res_dis is not None
    assert not res_dis.passed
    assert "swing.enabled=false" in res_dis.message

    # 2. swing.enabled = true allows
    res_en = eval_swing_eligibility(cand_swing, _portfolio(), _market(), {"swing.enabled": True})
    assert res_en is not None
    assert res_en.passed


def test_cash_sufficiency_triggers_when_cash_is_too_low():
    # Share price ₹2,500. Cash is only ₹500.
    port_poor = _portfolio(cash=500_00)
    res, qty = eval_cash_sufficiency(_cand(), port_poor, Decimal("2500.00"), quantity=5)
    assert not res.passed
    assert qty == 0
    assert "insufficient for min lot" in res.message


# ===========================================================================
# 2. RiskEngine Comprehensive Assessment & HMAC Signing
# ===========================================================================


def test_risk_engine_assess_produces_signed_approval_on_valid_setup():
    engine = RiskEngine()
    cand = _cand(limit_price=Decimal("2500.00"), stop_loss=Decimal("2450.00"))
    port = _portfolio(equity=100_000_00, cash=100_000_00)
    market = _market()

    result = engine.assess(cand, port, market)
    assert isinstance(result, RiskApproval)
    assert result.symbol == "RELIANCE"
    # Sizing: risk ₹500 / stop ₹50 = 10 shares; cap 10% = 4 shares; final = 4 shares
    assert result.quantity == 4
    assert result.stop_loss == Decimal("2450.00")
    assert result.risk_paise == 5000 * 4  # ₹200
    assert result.signature is not None
    assert verify_approval(result, DEFAULT_DEV_SECRET, now=market.now)


def test_risk_engine_assess_returns_rejection_when_any_gate_trips():
    engine = RiskEngine()
    # Stale data trips RC-07
    now = _ts()
    market = MarketRiskState(
        now=now,
        quote_timestamps={"RELIANCE": now - timedelta(seconds=200)},
    )
    result = engine.assess(_cand(), _portfolio(), market)
    assert isinstance(result, RiskRejection)
    assert result.failed_gate == "RC-07"
    assert "latency 200s exceeds 90s limit" in result.reasons[0]


# ===========================================================================
# 3. HMAC Cryptographic Signing, Verification, Tampering, and Expiry
# ===========================================================================


def test_hmac_tamper_detection():
    now = _ts()
    sig = sign_approval(
        approval_id="ra_01",
        symbol="RELIANCE",
        side_value="BUY",
        quantity=10,
        entry_price=Decimal("2500.00"),
        stop_loss=Decimal("2450.00"),
        target=Decimal("2600.00"),
        strategy="trend_breakout",
        horizon_value="INTRADAY",
        approved_at=now,
        expires_at=now + timedelta(seconds=30),
        risk_paise=50000,
        secret="secret-123",
    )
    appr = RiskApproval(
        approval_id="ra_01",
        symbol="RELIANCE",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("2500.00"),
        stop_loss=Decimal("2450.00"),
        target=Decimal("2600.00"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        approved_at=now,
        expires_at=now + timedelta(seconds=30),
        risk_paise=50000,
        risk_pct=Decimal("0.50"),
        size_pct=Decimal("5.00"),
        signature=sig,
    )
    # Valid signature passes
    assert verify_approval(appr, "secret-123", now=now)

    # 1. Invalid secret raises
    with pytest.raises(RiskApprovalSignatureError):
        verify_approval(appr, "wrong-secret", now=now)

    # 2. Tampered quantity raises
    tampered_qty = RiskApproval(
        approval_id=appr.approval_id,
        symbol=appr.symbol,
        side=appr.side,
        quantity=999,  # tampered!
        entry_price=appr.entry_price,
        stop_loss=appr.stop_loss,
        target=appr.target,
        strategy=appr.strategy,
        horizon=appr.horizon,
        approved_at=appr.approved_at,
        expires_at=appr.expires_at,
        risk_paise=appr.risk_paise,
        risk_pct=appr.risk_pct,
        size_pct=appr.size_pct,
        signature=appr.signature,
    )
    with pytest.raises(RiskApprovalSignatureError):
        verify_approval(tampered_qty, "secret-123", now=now)


def test_hmac_30_second_expiry_enforcement():
    now = _ts()
    expires_at = now + timedelta(seconds=30)
    sig = sign_approval(
        approval_id="ra_02",
        symbol="INFY",
        side_value="BUY",
        quantity=5,
        entry_price=Decimal("1800.00"),
        stop_loss=Decimal("1750.00"),
        target=Decimal("1900.00"),
        strategy="trend_breakout",
        horizon_value="INTRADAY",
        approved_at=now,
        expires_at=expires_at,
        risk_paise=25000,
        secret="secret-123",
    )
    appr = RiskApproval(
        approval_id="ra_02",
        symbol="INFY",
        side=Side.BUY,
        quantity=5,
        entry_price=Decimal("1800.00"),
        stop_loss=Decimal("1750.00"),
        target=Decimal("1900.00"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        approved_at=now,
        expires_at=expires_at,
        risk_paise=25000,
        risk_pct=Decimal("0.25"),
        size_pct=Decimal("9.00"),
        signature=sig,
    )
    # At t + 25s: valid
    assert verify_approval(appr, "secret-123", now=now + timedelta(seconds=25))

    # At t + 31s: expired!
    with pytest.raises(RiskApprovalExpiredError):
        verify_approval(appr, "secret-123", now=now + timedelta(seconds=31))


# ===========================================================================
# 4. Property Test: PaperBroker & Strict PaperAccount Enforce RiskApproval
# ===========================================================================


def test_paper_broker_accepts_only_valid_risk_approval():
    acct = PaperAccount("default", 100_000_00)
    broker = PaperBroker(acct, secret=DEFAULT_DEV_SECRET)
    engine = RiskEngine()

    cand = _cand(limit_price=Decimal("2500.00"), stop_loss=Decimal("2450.00"))
    approval = engine.assess(cand, _portfolio(), _market())
    assert isinstance(approval, RiskApproval)

    # 1. Valid approval executes and queues entry order
    order_id = broker.submit(approval, now=_ts())
    assert order_id == 1
    assert acct.pending_entry_count == 1

    # 2. Raw EntryOrder without approval is rejected
    raw_order = EntryOrder(
        symbol="INFY",
        side=Side.BUY,
        quantity=5,
        stop_loss=Decimal("1750.00"),
        target=Decimal("1900.00"),
        strategy="test",
        horizon=Horizon.INTRADAY,
    )
    with pytest.raises(InvalidRiskApprovalError):
        broker.submit(raw_order)

    # 3. None is rejected
    with pytest.raises(InvalidRiskApprovalError):
        broker.submit(None)

    # 4. Expired approval is rejected
    with pytest.raises(RiskApprovalExpiredError):
        broker.submit(approval, now=_ts() + timedelta(seconds=45))


def test_paper_account_strict_mode_rejects_unapproved_order():
    strict_acct = PaperAccount(
        "default",
        100_000_00,
        enforce_approval=True,
        approval_secret=DEFAULT_DEV_SECRET,
    )
    raw_order = EntryOrder(
        symbol="INFY",
        side=Side.BUY,
        quantity=5,
        stop_loss=Decimal("1750.00"),
        target=Decimal("1900.00"),
        strategy="test",
        horizon=Horizon.INTRADAY,
    )
    with pytest.raises(InvalidRiskApprovalError):
        strict_acct.submit_entry(raw_order)


# ===========================================================================
# 5. Startup Self-Check Tests
# ===========================================================================


def test_startup_self_check_passes_when_inputs_healthy():
    engine = RiskEngine()
    port = _portfolio()
    market = _market()
    errors = engine.self_check(port, market)
    assert errors == []
    engine.verify_inputs_or_raise(port, market)


def test_startup_self_check_fails_loudly_on_missing_inputs():
    engine = RiskEngine()

    # 1. Missing portfolio
    with pytest.raises(MissingRiskInputError) as exc_info:
        engine.verify_inputs_or_raise(None, _market())
    assert "Missing portfolio risk context" in str(exc_info.value)

    # 2. Missing market state
    with pytest.raises(MissingRiskInputError) as exc_info2:
        engine.verify_inputs_or_raise(_portfolio(), None)
    assert "Missing market risk state" in str(exc_info2.value)

    # 3. Non-positive equity
    port_zero = _portfolio(equity=0)
    with pytest.raises(MissingRiskInputError) as exc_info3:
        engine.verify_inputs_or_raise(port_zero, _market())
    assert "Non-positive equity" in str(exc_info3.value)

    # 4. Missing earnings calendar
    market_no_earn = MarketRiskState(
        now=_ts(),
        quote_timestamps={"RELIANCE": _ts()},
        earnings_calendar=None,  # type: ignore[arg-type]
    )
    with pytest.raises(MissingRiskInputError) as exc_info4:
        engine.verify_inputs_or_raise(_portfolio(), market_no_earn)
    assert "Missing earnings calendar input" in str(exc_info4.value)


# ===========================================================================
# 6. Integration Test: Populated Inputs Through Tick Engine
# ===========================================================================


def test_integration_through_tick_engine_evaluates_risk_gates():
    acct_store = InMemoryAccountStore()
    strat = VantageStrategyV1(
        strategies=[TrendBreakoutStrategy()],
        config={
            "strategy.trend_breakout.enabled": True,
            "strategy.trend_breakout.lookback_bars": 20,
            "strategy.trend_breakout.volume_multiplier": 1.5,
            "risk.per_trade_risk_pct": 0.5,
            "risk.max_position_size_pct": 10.0,
        },
    )
    now = _ts(hour=10, minute=30)  # active window

    # 20 prior 5m bars oscillating between 100 and 110
    bars_5m: list[Bar] = []
    for i in range(20):
        t = now - timedelta(minutes=(20 - i) * 5)
        bars_5m.append(
            Bar(
                ts=t,
                open=Decimal("102"),
                high=Decimal("110"),
                low=Decimal("100"),
                close=Decimal("105"),
                volume=1000,
            )
        )
    strat._bars_5m["RELIANCE"] = bars_5m

    # Breakout 5m bar with close 112 on 2000 volume (2.0x surge)
    curr_5m = Bar(
        ts=now,
        open=Decimal("108"),
        high=Decimal("113"),
        low=Decimal("107"),
        close=Decimal("112"),
        volume=2000,
    )
    strat._bars_5m["RELIANCE"].append(curr_5m)
    from app.indicators import Indicators

    strat._latest_indicators["RELIANCE"] = Indicators(
        ts=now,
        close=Decimal("112"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )

    # 1-minute bar processed by the tick
    bar_1m = Bar(
        ts=now - timedelta(minutes=1),
        open=Decimal("111"),
        high=Decimal("113"),
        low=Decimal("111"),
        close=Decimal("112"),
        volume=500,
    )
    bar_source = InMemoryBarSource()
    bar_source.add([("RELIANCE", bar_1m)])

    result = run_tick(
        now,
        profiles=[ProfileSpec("default", 100_000_00)],
        settings=EngineSettings(decision_timeframe="5m"),
        halted=False,
        bars=bar_source,
        store=acct_store,
        strategy=strat,
        universe=["RELIANCE"],
    )

    assert result.status == "OK"
    assert len(result.profiles) == 1
    p_res = result.profiles[0]
    # Entry order submitted
    assert len(p_res.submitted) == 1
    sub = p_res.submitted[0]
    assert sub.order.symbol == "RELIANCE"
    # Order carries valid signed RiskApproval!
    assert sub.order.approval is not None
    assert isinstance(sub.order.approval, RiskApproval)
    assert sub.order.approval.symbol == "RELIANCE"
    assert verify_approval(sub.order.approval, DEFAULT_DEV_SECRET, now=now)

    # Decision journal recorded
    assert len(p_res.decisions) == 1
    dec = p_res.decisions[0]
    assert dec.symbol == "RELIANCE"
    assert dec.risk_gate_result == "PASSED"
    passed_pretrade = "Passed pre-trade risk checks" in dec.llm_reasoning
    passed_all_m8 = "Passed all 11 M8 safety gates" in dec.llm_reasoning
    assert passed_pretrade or passed_all_m8


# ===========================================================================
# 7. API Contract Test: GET /api/v1/risk/metrics
# ===========================================================================


def test_get_risk_metrics_api_endpoint_contract():
    test_db = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_db)
    session_factory = sessionmaker(bind=test_db)

    with session_factory() as session, session.begin():
        session.add(
            Profile(
                id="default",
                name="Paper Default ₹1L",
                starting_capital_paise=100_000_00,
                mode="PAPER",
                is_active=True,
            )
        )

    from app.db import get_session

    def override_get_session():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = override_get_session
    try:
        client = TestClient(app)
        resp = client.get("/api/v1/risk/metrics")
        assert resp.status_code == 200
        data = resp.json()

        assert "gross_leverage" in data
        assert "max_leverage_cap" in data
        assert "daily_drawdown_pct" in data
        assert "daily_loss_limit_pct" in data
        assert "peak_drawdown_pct" in data
        assert "max_drawdown_limit_pct" in data
        assert "portfolio_beta" in data
        assert "var_95_1d_pct" in data
        assert "halt_triggered" in data
        assert "sector_exposures" in data
        assert "gates" in data

        # Check all 11 gates are present
        gate_ids = [g["id"] for g in data["gates"]]
        for expected_id in [f"RC-{i:02d}" for i in range(1, 12)]:
            assert expected_id in gate_ids, f"Gate {expected_id} missing from /risk/metrics"

        # Check sector exposures contain Cash & Free Margin
        sectors = [s["sector"] for s in data["sector_exposures"]]
        assert "Cash & Free Margin" in sectors
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 8. Skeptical Hardening Tests: Edge Cases, Bugs & Deep Tick Integration
# ===========================================================================


def test_expired_risk_approval_rejected_when_now_is_none():
    """Verify Bug 1 fix: verify_approval must reject expired approvals even if now is None."""
    now = datetime(2025, 1, 1, 10, 0, tzinfo=IST)
    exp = now + timedelta(seconds=30)
    sig = sign_approval(
        "ra_exp",
        "RELIANCE",
        "BUY",
        10,
        Decimal("2500"),
        Decimal("2450"),
        Decimal("2600"),
        "trend_breakout",
        "INTRADAY",
        now,
        exp,
        50000,
        DEFAULT_DEV_SECRET,
    )
    appr = RiskApproval(
        approval_id="ra_exp",
        symbol="RELIANCE",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("2500"),
        stop_loss=Decimal("2450"),
        target=Decimal("2600"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        approved_at=now,
        expires_at=exp,
        risk_paise=50000,
        risk_pct=Decimal("0.5"),
        size_pct=Decimal("2.5"),
        signature=sig,
    )
    # 1. verify_approval without now raises RiskApprovalExpiredError
    with pytest.raises(RiskApprovalExpiredError):
        verify_approval(appr, DEFAULT_DEV_SECRET)

    # 2. PaperBroker.submit without now raises RiskApprovalExpiredError
    acct = PaperAccount("test", 100_000_00)
    broker = PaperBroker(acct, secret=DEFAULT_DEV_SECRET)
    with pytest.raises(RiskApprovalExpiredError):
        broker.submit(appr)

    # 3. PaperAccount.submit_entry with enforce_approval raises RiskApprovalExpiredError
    strict_acct = PaperAccount(
        "test_strict", 100_000_00, enforce_approval=True, approval_secret=DEFAULT_DEV_SECRET
    )
    with pytest.raises(RiskApprovalExpiredError):
        strict_acct.submit_entry(appr.to_order())


def test_market_order_assessed_and_sized_with_latest_market_price():
    """Verify Fatal Bug 1 fix: candidate with limit_price=None uses market price, not stop loss."""
    cand = SignalCandidate(
        symbol="RELIANCE",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("2450.00"),
        target=Decimal("2600.00"),
        confidence=0.8,
        horizon=Horizon.INTRADAY,
        limit_price=None,  # Market order!
    )
    now = _ts(hour=11, minute=0)
    market = MarketRiskState(
        now=now,
        quote_timestamps={"RELIANCE": now},
        latest_prices={"RELIANCE": Decimal("2500.00")},
    )
    engine = RiskEngine()
    result = engine.assess(cand, _portfolio(), market)

    assert isinstance(result, RiskApproval)
    assert result.limit_price is None  # Remains a market order
    assert result.entry_price == Decimal("2500.00")  # Evaluated against ₹2500, not stop ₹2450!
    assert result.quantity > 0
    order = result.to_order()
    assert order.order_type.value == "MARKET"


def test_inverted_stop_loss_or_target_bracket_rejected():
    """Verify Gate RC-01 bracket direction validation."""
    engine = RiskEngine()
    market = _market()
    port = _portfolio()

    # 1. BUY stop loss above entry price
    cand_bad_buy_stop = _cand(
        side=Side.BUY,
        stop_loss=Decimal("2600.00"),  # Above entry!
        limit_price=Decimal("2500.00"),
        target=Decimal("2700.00"),
    )
    res = engine.assess(cand_bad_buy_stop, port, market)
    assert isinstance(res, RiskRejection)
    assert res.failed_gate == "RC-01"
    assert "Invalid stop distance <= 0" in res.reasons[0]

    # 2. BUY target below entry price
    cand_bad_buy_target = _cand(
        side=Side.BUY,
        stop_loss=Decimal("2400.00"),
        limit_price=Decimal("2500.00"),
        target=Decimal("2300.00"),  # Below entry!
    )
    res2 = engine.assess(cand_bad_buy_target, port, market)
    assert isinstance(res2, RiskRejection)
    assert res2.failed_gate == "RC-01"
    assert "Invalid target" in res2.reasons[0]

    # 3. SHORT stop loss below entry price
    cand_bad_sell_stop = _cand(
        side=Side.SELL,
        stop_loss=Decimal("2400.00"),  # Below entry!
        limit_price=Decimal("2500.00"),
        target=Decimal("2300.00"),
    )
    res3 = engine.assess(cand_bad_sell_stop, port, market)
    assert isinstance(res3, RiskRejection)
    assert res3.failed_gate == "RC-01"
    assert "Invalid stop distance <= 0" in res3.reasons[0]


def test_sector_allocation_accounts_for_pending_orders_in_same_sector():
    """Verify Gate RC-04 includes pending queued orders in projected sector exposure."""
    engine = RiskEngine()
    market = _market()  # TCS and INFY are both in IT sector
    market.quote_timestamps["INFY"] = market.now

    # TCS pending entry: 100 shares @ ₹2500 = ₹2.5L (25% of ₹10L equity)
    pending_order = EntryOrder(
        symbol="TCS",
        side=Side.BUY,
        quantity=100,
        stop_loss=Decimal("2400.00"),
        target=Decimal("2700.00"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("2500.00"),
    )
    port = PortfolioRiskContext(
        equity_paise=10_000_000,
        cash_paise=10_000_000,
        positions={},
        start_of_day_equity_paise=10_000_000,
        peak_equity_paise=10_000_000,
        daily_realized_pnl_paise=0,
        unrealized_pnl_paise=0,
        pending_entries=[pending_order],
    )

    # Candidate order in INFY (also IT): 50 shares @ ₹1500 = ₹75,000 (7.5% equity)
    # Projected sector: 25% + 7.5% = 32.5% > 30% cap!
    cand_infy = _cand(symbol="INFY", limit_price=Decimal("1500.00"), stop_loss=Decimal("1480.00"))
    res = engine.assess(cand_infy, port, market)

    assert isinstance(res, RiskRejection)
    assert res.failed_gate == "RC-04"
    assert "exceeds 30.0% cap" in res.reasons[0]


def test_startup_self_check_validates_config_bounds():
    """Verify startup self-check validates config tunables and reports invalid bounds."""
    engine = RiskEngine()
    port = _portfolio()
    market = _market()

    # Non-positive or out-of-bounds config values
    bad_cfg = {
        "risk.per_trade_risk_pct": -0.5,
        "risk.max_open_positions": "NOT_A_NUMBER",
    }
    errors = engine.self_check(port, market, config=bad_cfg)
    assert any("risk.per_trade_risk_pct" in e for e in errors)
    assert any("risk.max_open_positions" in e for e in errors)


def test_tick_integration_stale_quote_trips_rc07():
    """Integration test: Stale bar data trips RC-07 inside run_tick execution."""
    from app.indicators import Indicators
    from app.strategy.breakout import TrendBreakoutStrategy
    from app.strategy.engine import VantageStrategyV1

    acct_store = InMemoryAccountStore()
    strat = VantageStrategyV1(
        strategies=[TrendBreakoutStrategy()],
        config={
            "strategy.trend_breakout.enabled": True,
            "strategy.trend_breakout.lookback_bars": 20,
            "strategy.trend_breakout.volume_multiplier": 1.5,
            "risk.quote_freshness_sec": 90,
        },
    )
    now = _ts(hour=11, minute=0)

    # Feed breakout setup where the indicator's latest bar is 10 minutes stale
    stale_ts = now - timedelta(minutes=10)
    strat._latest_indicators["RELIANCE"] = Indicators(
        ts=stale_ts,  # 10m old!
        close=Decimal("2500"),
        ema_fast=Decimal("2480"),
        ema_slow=Decimal("2450"),
        rsi=Decimal("60"),
        atr=Decimal("15.0"),
        vwap=Decimal("2470"),
        volume_avg=Decimal("1000"),
    )
    bars_5m = [
        Bar(
            ts=stale_ts - timedelta(minutes=(20 - i) * 5),
            open=Decimal("2450"),
            high=Decimal("2490"),
            low=Decimal("2440"),
            close=Decimal("2480"),
            volume=1000,
        )
        for i in range(20)
    ]
    bars_5m.append(
        Bar(ts=stale_ts, open=Decimal("2485"), high=Decimal("2505"),
            low=Decimal("2480"), close=Decimal("2500"), volume=2000)
    )
    strat._bars_5m["RELIANCE"] = bars_5m

    bar_source = InMemoryBarSource()
    result = run_tick(
        now,
        profiles=[ProfileSpec("default", 100_000_00)],
        settings=EngineSettings(decision_timeframe="5m"),
        halted=False,
        bars=bar_source,
        store=acct_store,
        strategy=strat,
        universe=["RELIANCE"],
    )

    assert result.status == "OK"
    p_res = result.profiles[0]
    # No order submitted due to stale quote!
    assert len(p_res.submitted) == 0
    assert len(p_res.decisions) == 1
    dec = p_res.decisions[0]
    assert dec.action == "SKIP_ENTRY"
    assert dec.risk_gate_result == "BLOCKED"
    assert "Quote Freshness Gate" in dec.llm_reasoning or "latency" in dec.llm_reasoning


def test_tick_integration_strategy_cooldown_trips_rc11():
    """Integration test: 3 consecutive losses pause strategy via RC-11 in run_tick."""
    from app.indicators import Indicators
    from app.paper.accounting import ClosedTrade
    from app.paper.common import ExitReason
    from app.strategy.breakout import TrendBreakoutStrategy
    from app.strategy.engine import VantageStrategyV1

    acct_store = InMemoryAccountStore()
    strat = VantageStrategyV1(
        strategies=[TrendBreakoutStrategy()],
        config={
            "strategy.trend_breakout.enabled": True,
            "strategy.trend_breakout.lookback_bars": 20,
            "strategy.trend_breakout.volume_multiplier": 1.5,
            "risk.strategy_cooldown_losses": 3,
        },
    )
    now = _ts(hour=11, minute=0)

    # Setup 3 prior closed losing trades for trend_breakout
    losing_trades = [
        ClosedTrade(
            position_id=i,
            symbol="RELIANCE",
            side=Side.BUY,
            quantity=10,
            entry_price=Decimal("2500"),
            exit_price=Decimal("2450"),
            opened_at=now - timedelta(hours=i + 1),
            closed_at=now - timedelta(hours=i),
            strategy="trend_breakout",
            horizon=Horizon.INTRADAY,
            exit_reason=ExitReason.STOP_LOSS,
            gross_pnl_paise=-50000,
            fees_paise=1000,
            net_pnl_paise=-51000,
            r_multiple=Decimal("-1.0"),
        )
        for i in range(1, 4)
    ]
    # Pre-populate account with these closed trades in snapshot
    init_acct = PaperAccount("default", 100_000_00)
    init_acct.closed_trades = list(losing_trades)
    acct_store.save(
        "default",
        {"version": 1, "last_bar_ts": None, "account": init_acct.snapshot()},
        ProfileSpec("default", 100_000_00),
    )

    # Setup valid fresh indicators
    strat._latest_indicators["RELIANCE"] = Indicators(
        ts=now,
        close=Decimal("2500"),
        ema_fast=Decimal("2480"),
        ema_slow=Decimal("2450"),
        rsi=Decimal("60"),
        atr=Decimal("15.0"),
        vwap=Decimal("2470"),
        volume_avg=Decimal("1000"),
    )
    bars_5m = [
        Bar(ts=now - timedelta(minutes=(20 - i) * 5), open=Decimal("2450"), high=Decimal("2490"),
            low=Decimal("2440"), close=Decimal("2480"), volume=1000)
        for i in range(20)
    ]
    bars_5m.append(
        Bar(ts=now, open=Decimal("2485"), high=Decimal("2505"), low=Decimal("2480"),
            close=Decimal("2500"), volume=2000)
    )
    strat._bars_5m["RELIANCE"] = bars_5m

    result = run_tick(
        now,
        profiles=[ProfileSpec("default", 100_000_00)],
        settings=EngineSettings(decision_timeframe="5m"),
        halted=False,
        bars=InMemoryBarSource(),
        store=acct_store,
        strategy=strat,
        universe=["RELIANCE"],
    )

    assert result.status == "OK"
    p_res = result.profiles[0]
    assert len(p_res.submitted) == 0
    assert len(p_res.decisions) == 1
    dec = p_res.decisions[0]
    assert dec.action == "SKIP_ENTRY"
    assert dec.risk_gate_result == "BLOCKED"
    cooldown_blocked = (
        "Strategy Cooldown Breaker" in dec.llm_reasoning
        or "consecutive losses" in dec.llm_reasoning
    )
    assert cooldown_blocked


def test_tick_integration_earnings_blackout_trips_rc09():
    """Integration test: Upcoming earnings release trips Gate RC-09 inside run_tick execution."""
    from app.indicators import Indicators
    from app.strategy.breakout import TrendBreakoutStrategy
    from app.strategy.engine import VantageStrategyV1

    acct_store = InMemoryAccountStore()
    strat = VantageStrategyV1(
        strategies=[TrendBreakoutStrategy()],
        config={
            "strategy.trend_breakout.enabled": True,
            "strategy.trend_breakout.lookback_bars": 20,
            "strategy.trend_breakout.volume_multiplier": 1.5,
            "universe.earnings_blackout_days": 1,
        },
    )
    now = _ts(hour=11, minute=0)
    tomorrow_d = now.date() + timedelta(days=1)

    # Wire active blackout (T-1) into strategy's earnings calendar
    strat.update_earnings_calendar({"RELIANCE": tomorrow_d})

    # Setup valid fresh indicators and breakout setup
    strat._latest_indicators["RELIANCE"] = Indicators(
        ts=now,
        close=Decimal("2500"),
        ema_fast=Decimal("2480"),
        ema_slow=Decimal("2450"),
        rsi=Decimal("60"),
        atr=Decimal("15.0"),
        vwap=Decimal("2470"),
        volume_avg=Decimal("1000"),
    )
    bars_5m = [
        Bar(ts=now - timedelta(minutes=(20 - i) * 5), open=Decimal("2450"), high=Decimal("2490"),
            low=Decimal("2440"), close=Decimal("2480"), volume=1000)
        for i in range(20)
    ]
    bars_5m.append(
        Bar(ts=now, open=Decimal("2485"), high=Decimal("2505"), low=Decimal("2480"),
            close=Decimal("2500"), volume=2000)
    )
    strat._bars_5m["RELIANCE"] = bars_5m

    result = run_tick(
        now,
        profiles=[ProfileSpec("default", 100_000_00)],
        settings=EngineSettings(decision_timeframe="5m"),
        halted=False,
        bars=InMemoryBarSource(),
        store=acct_store,
        strategy=strat,
        universe=["RELIANCE"],
    )

    assert result.status == "OK"
    p_res = result.profiles[0]
    # No order submitted due to Gate RC-09 blackout!
    assert len(p_res.submitted) == 0
    assert len(p_res.decisions) == 1
    dec = p_res.decisions[0]
    assert dec.action == "SKIP_ENTRY"
    assert dec.risk_gate_result == "BLOCKED"
    assert "RC-09" in dec.llm_reasoning
    assert "blackout" in dec.llm_reasoning.lower()


def test_tick_integration_enforces_paper_broker_approval():
    """Integration test: run_tick rejects orders without valid signed RiskApproval when enforced."""
    class BadStrategy:
        def decide(self, now, profile, account, bars):
            return [
                EntryOrder(
                    symbol="RELIANCE",
                    side=Side.BUY,
                    quantity=10,
                    stop_loss=Decimal("2400"),
                    target=Decimal("2600"),
                    strategy="rogue",
                    horizon=Horizon.INTRADAY,
                    approval=None,  # No approval!
                )
            ]

    acct_store = InMemoryAccountStore()
    now = _ts(hour=11, minute=0)

    # When enforce_approval=True, paper broker rejects the unapproved order
    result = run_tick(
        now,
        profiles=[ProfileSpec("default", 100_000_00)],
        settings=EngineSettings(decision_timeframe="5m", enforce_approval=True),
        halted=False,
        bars=InMemoryBarSource(),
        store=acct_store,
        strategy=BadStrategy(),
        universe=["RELIANCE"],
    )
    assert "default" in result.errors
    err = result.errors["default"]
    assert "InvalidRiskApprovalError" in err or "PaperBroker requires signed RiskApproval" in err

