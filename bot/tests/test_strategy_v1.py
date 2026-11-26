"""Unit and integration tests for WP-23 Strategy Engine v1 and Decision Journal."""

from datetime import datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.engine.ports import ProfileSpec, ProfileTickResult
from app.indicators import Indicators
from app.main import app
from app.market_clock import IST
from app.models import Base, DecisionJournal, Profile
from app.paper.account import PaperAccount
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.paper_store import PostgresAccountStore
from app.strategy.base import SignalCandidate
from app.strategy.breakout import TrendBreakoutStrategy
from app.strategy.engine import VantageStrategyV1
from app.strategy.journal import DecisionRecord, generate_decision_id
from app.strategy.mean_reversion import MeanReversionStrategy
from app.strategy.sizing import size_and_audit


def _ts(minute: int = 20, hour: int = 10, day: int = 23) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


def _bar(ts: datetime, o: str, h: str, low_val: str, c: str, v: int) -> Bar:
    return Bar(
        ts=ts,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low_val),
        close=Decimal(c),
        volume=v,
    )


# ---------------------------------------------------------------------------
# 1. TrendBreakoutStrategy tests
# ---------------------------------------------------------------------------


def test_trend_breakout_triggers_on_valid_setup():
    strat = TrendBreakoutStrategy()
    bars: list[Bar] = []
    # 20 prior bars oscillating between 100 and 110
    for i in range(20):
        t = _ts(minute=i * 5 % 60, hour=9 + (i * 5 // 60))
        bars.append(_bar(t, "102", "110", "100", "105", 1000))

    # Current bar breaks above 110 at 112 on 2.0x volume surge
    curr_t = _ts(minute=45, hour=10)
    current_bar = _bar(curr_t, "108", "113", "107", "112", 2000)
    bars.append(current_bar)

    ind = Indicators(
        ts=curr_t,
        close=Decimal("112"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),  # EMA 9 > EMA 21
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),  # Close > VWAP
        volume_avg=Decimal("1000"),
    )

    config = {
        "strategy.trend_breakout.enabled": True,
        "strategy.trend_breakout.lookback_bars": 20,
        "strategy.trend_breakout.volume_multiplier": 1.8,
        "swing.enabled": False,
    }

    signals = strat.evaluate("RELIANCE", ind, bars, config)
    assert len(signals) == 1
    sig = signals[0]
    assert sig.symbol == "RELIANCE"
    assert sig.side is Side.BUY
    assert sig.strategy == "trend_breakout"
    assert sig.horizon is Horizon.INTRADAY
    assert sig.confidence >= 0.75
    # stop = floor(112 - 2 * 3.0) = 106.00
    assert sig.stop_loss == Decimal("106.00")
    # target = ceil(112 + 2 * (112 - 106)) = 124.00
    assert sig.target == Decimal("124.00")
    assert any("Donchian high" in r for r in sig.reasons)


def test_trend_breakout_blocked_by_volume_or_ema_or_disabled():
    strat = TrendBreakoutStrategy()
    bars = [_bar(_ts(i), "100", "110", "95", "105", 1000) for i in range(20)]
    curr_t = _ts(20)
    bars.append(_bar(curr_t, "108", "113", "107", "112", 1500))  # 1.5x < 1.8x threshold

    ind = Indicators(
        ts=curr_t,
        close=Decimal("112"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )

    cfg = {"strategy.trend_breakout.volume_multiplier": 1.8}
    assert strat.evaluate("RELIANCE", ind, bars, cfg) == []  # Insufficient volume

    # High volume, but EMA fast <= EMA slow (bearish trend)
    bars[-1] = _bar(curr_t, "108", "113", "107", "112", 2500)
    bad_ema = Indicators(
        ts=curr_t,
        close=Decimal("112"),
        ema_fast=Decimal("102"),
        ema_slow=Decimal("105"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )
    assert strat.evaluate("RELIANCE", bad_ema, bars, cfg) == []

    # Disabled toggle
    assert strat.evaluate("RELIANCE", ind, bars, {"strategy.trend_breakout.enabled": False}) == []


def test_trend_breakout_candle_confirmation_rejects_upper_wick_traps():
    strat = TrendBreakoutStrategy()
    bars: list[Bar] = []
    for i in range(20):
        t = _ts(minute=i * 5 % 60, hour=9 + (i * 5 // 60))
        bars.append(_bar(t, "102", "110", "100", "105", 1000))

    curr_t = _ts(minute=45, hour=10)
    # Shooting star: pierced to 118, but closed at 111 (close > 110 Donchian high, but range = 11,
    # top 25% floor is 107 + 0.75*11 = 115.25. Close 111 is in bottom 36% of bar).
    shooting_star = _bar(curr_t, "108", "118", "107", "111", 2500)
    bars_wick = bars + [shooting_star]

    ind = Indicators(
        ts=curr_t,
        close=Decimal("111"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )
    cfg = {
        "strategy.trend_breakout.lookback_bars": 20,
        "strategy.trend_breakout.volume_multiplier": 1.8,
    }
    assert strat.evaluate("RELIANCE", ind, bars_wick, cfg) == []

    # Valid bullish close in top 25%: High 113, Low 107, Close 112 (range 6, floor 111.5)
    strong_bar = _bar(curr_t, "108", "113", "107", "112", 2500)
    bars_strong = bars + [strong_bar]
    ind_strong = Indicators(
        ts=curr_t,
        close=Decimal("112"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )
    signals = strat.evaluate("RELIANCE", ind_strong, bars_strong, cfg)
    assert len(signals) == 1
    assert signals[0].limit_price == Decimal("112")


def test_trend_breakout_opening_filter_blocks_early_morning_whipsaws():
    strat = TrendBreakoutStrategy()
    bars: list[Bar] = []
    for i in range(20):
        t = datetime(2026, 11, 23, 9, 15, tzinfo=IST) - timedelta(minutes=(20 - i) * 5)
        bars.append(_bar(t, "102", "110", "100", "105", 1000))

    # Bar at 09:15-09:20 (ts = 09:15, close = 09:20)
    early_ts = datetime(2026, 11, 23, 9, 15, tzinfo=IST)
    early_bar = _bar(early_ts, "108", "113", "107", "112", 2000)
    bars_early = bars + [early_bar]

    ind = Indicators(
        ts=early_ts,
        close=Decimal("112"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )

    # Default opening_filter_mins = 30 -> blocks before 09:45 IST
    assert strat.evaluate("RELIANCE", ind, bars_early, {}) == []

    # Disabled opening filter (opening_filter_mins = 0) -> allows entry
    no_filter_cfg = {"strategy.trend_breakout.opening_filter_mins": 0}
    signals = strat.evaluate("RELIANCE", ind, bars_early, no_filter_cfg)
    assert len(signals) == 1

    # Bar closing at 09:45 IST (ts = 09:40) with default opening_filter_mins = 30 -> allowed
    ok_ts = datetime(2026, 11, 23, 9, 40, tzinfo=IST)
    ok_bar = _bar(ok_ts, "108", "113", "107", "112", 2000)
    ind_ok = Indicators(
        ts=ok_ts,
        close=Decimal("112"),
        ema_fast=Decimal("108"),
        ema_slow=Decimal("104"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("106"),
        volume_avg=Decimal("1000"),
    )
    assert len(strat.evaluate("RELIANCE", ind_ok, bars + [ok_bar], {})) == 1


def test_trend_breakout_stop_loss_buffer_handles_sleepy_atr_and_wide_bars():
    strat = TrendBreakoutStrategy()
    bars: list[Bar] = []
    for i in range(20):
        t = _ts(minute=i * 5 % 60, hour=9 + (i * 5 // 60))
        bars.append(_bar(t, "950", "990", "940", "980", 1000))

    curr_t = _ts(minute=45, hour=10)
    # Sleepy ATR scenario: ATR is only 1.0 on a 1000 stock (0.1%), 2x ATR = 2.0
    # min_stop_pct = 1.0 (1.0% = 10.0 pts)
    bar1 = _bar(curr_t, "995", "1002", "994", "1000", 2000)
    ind_sleepy = Indicators(
        ts=curr_t,
        close=Decimal("1000"),
        ema_fast=Decimal("980"),
        ema_slow=Decimal("970"),
        rsi=Decimal("65"),
        atr=Decimal("1.0"),  # sleepy ATR
        vwap=Decimal("985"),
        volume_avg=Decimal("1000"),
    )
    sigs1 = strat.evaluate("TCS", ind_sleepy, bars + [bar1], {})
    assert len(sigs1) == 1
    # stop must be at least 1% = 10 pts away, floor_to_tick(1000 - 10) = 990.00
    assert sigs1[0].stop_loss == Decimal("990.00")

    # Wide bar scenario: candle low is 975 (candle risk = 1000 - 975 = 25 pts), while 2x ATR = 10.0
    bar2 = _bar(curr_t, "980", "1005", "975", "1000", 2000)
    ind_wide = Indicators(
        ts=curr_t,
        close=Decimal("1000"),
        ema_fast=Decimal("980"),
        ema_slow=Decimal("970"),
        rsi=Decimal("65"),
        atr=Decimal("5.0"),
        vwap=Decimal("985"),
        volume_avg=Decimal("1000"),
    )
    sigs2 = strat.evaluate("TCS", ind_wide, bars + [bar2], {})
    assert len(sigs2) == 1
    # stop covers candle low: 1000 - 25 = 975.00
    assert sigs2[0].stop_loss == Decimal("975.00")


def test_trend_breakout_min_stop_pct_uses_percent_unit():
    strat = TrendBreakoutStrategy()
    bars: list[Bar] = []
    for i in range(20):
        t = _ts(minute=i * 5 % 60, hour=9 + (i * 5 // 60))
        bars.append(_bar(t, "950", "990", "940", "980", 1000))

    curr_t = _ts(minute=45, hour=10)
    bar = _bar(curr_t, "995", "1002", "994", "1000", 2000)
    ind = Indicators(
        ts=curr_t,
        close=Decimal("1000"),
        ema_fast=Decimal("980"),
        ema_slow=Decimal("970"),
        rsi=Decimal("65"),
        atr=Decimal("1.0"),
        vwap=Decimal("985"),
        volume_avg=Decimal("1000"),
    )

    # Seeded default is 1.0 (1.0% -> 10.00 pts on a 1000 stock, NOT 100%)
    sigs_1pct = strat.evaluate(
        "TCS", ind, bars + [bar], {"strategy.trend_breakout.min_stop_pct": 1.0}
    )
    assert len(sigs_1pct) == 1
    assert sigs_1pct[0].stop_loss == Decimal("990.00")
    assert sigs_1pct[0].target == Decimal("1020.00")

    # Explicit 2.0 (2.0% -> 20.00 pts on a 1000 stock)
    sigs_2pct = strat.evaluate(
        "TCS", ind, bars + [bar], {"strategy.trend_breakout.min_stop_pct": 2.0}
    )
    assert len(sigs_2pct) == 1
    assert sigs_2pct[0].stop_loss == Decimal("980.00")
    assert sigs_2pct[0].target == Decimal("1040.00")


# ---------------------------------------------------------------------------
# 2. MeanReversionStrategy tests
# ---------------------------------------------------------------------------


def test_mean_reversion_triggers_on_valid_setup():
    strat = MeanReversionStrategy()
    curr_t = _ts(minute=30, hour=11)
    current_bar = _bar(curr_t, "95", "98", "94", "97", 1200)  # Close > Open (bullish candle)

    ind = Indicators(
        ts=curr_t,
        close=Decimal("97"),
        ema_fast=Decimal("102"),
        ema_slow=Decimal("106"),
        rsi=Decimal("24.5"),  # <= 28 oversold
        atr=Decimal("2.5"),
        vwap=Decimal("103.5"),  # Close < VWAP
        volume_avg=Decimal("1000"),
    )

    config = {
        "strategy.mean_reversion.enabled": True,
        "strategy.mean_reversion.rsi_oversold": 28,
        "swing.enabled": True,  # should tag SWING
    }

    signals = strat.evaluate("INFY", ind, [current_bar], config)
    assert len(signals) == 1
    sig = signals[0]
    assert sig.symbol == "INFY"
    assert sig.strategy == "mean_reversion"
    assert sig.horizon is Horizon.SWING
    # stop = floor(97 - 1.5 * 2.5) = floor(93.25) = 93.25
    assert sig.stop_loss == Decimal("93.25")
    # target = max(103.50, 97 + 1.5 * 3.75 = 102.625) -> ceil to 103.50
    assert sig.target == Decimal("103.50")


def test_mean_reversion_filters():
    strat = MeanReversionStrategy()
    curr_t = _ts(30)
    current_bar = _bar(curr_t, "98", "99", "95", "96", 1000)  # Bearish (close < open)
    ind = Indicators(
        ts=curr_t,
        close=Decimal("96"),
        ema_fast=Decimal("100"),
        ema_slow=Decimal("105"),
        rsi=Decimal("25.0"),
        atr=Decimal("2.0"),
        vwap=Decimal("102.0"),
        volume_avg=Decimal("1000"),
    )
    # Fails because candle is bearish
    assert strat.evaluate("INFY", ind, [current_bar], {}) == []

    # Fails because RSI > oversold
    bull_bar = _bar(curr_t, "95", "98", "95", "97", 1000)
    warm_rsi = Indicators(
        ts=curr_t,
        close=Decimal("97"),
        ema_fast=Decimal("100"),
        ema_slow=Decimal("105"),
        rsi=Decimal("35.0"),
        atr=Decimal("2.0"),
        vwap=Decimal("102.0"),
        volume_avg=Decimal("1000"),
    )
    assert strat.evaluate("INFY", warm_rsi, [bull_bar], {}) == []


# ---------------------------------------------------------------------------
# 3. Position Sizing & Pre-Trade Risk Audit tests
# ---------------------------------------------------------------------------


def test_size_and_audit_passes_and_calculates_correct_quantity():
    account = PaperAccount("default", 100_000_00)  # Rs 1,00,000 (100k Rs = 10,000,000 paise)
    cand = SignalCandidate(
        symbol="TCS",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("3400.00"),
        target=Decimal("3600.00"),
        confidence=0.85,
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("3450.00"),
        reasons=["Breakout 20-bar high", "Volume surge 2.1x"],
    )

    config = {
        "risk.per_trade_risk_pct": 0.5,  # 0.5% of 100k = Rs 500 risk
        "risk.max_position_size_pct": 20.0,  # Rs 20,000 max size
        "risk.max_open_positions": 8,
    }
    # Stop distance = 3450 - 3400 = 50 Rs = 5,000 paise
    # Risk budget = 10,000,000 * 0.005 = 50,000 paise = Rs 500
    # Qty = 50,000 // 5,000 = 10 shares
    # Turnover = 10 * 3450 = Rs 34,500 > max_pos (Rs 20,000)
    # Cap by max position = 20,000 // 3450 = 5 shares
    order, decision = size_and_audit(cand, account, _ts(), config)
    assert order is not None
    assert order.symbol == "TCS"
    assert order.quantity == 5
    assert decision.action == "ENTER_LONG"
    assert decision.risk_gate_result == "PASSED"
    assert "[STEP 1 · TECHNICAL SIGNAL EVALUATION]" in decision.llm_reasoning
    assert "RC-01 Per-Trade Risk" in decision.llm_reasoning


def test_size_and_audit_blocks_duplicate_or_max_positions():
    account = PaperAccount("default", 100_000_00)
    cand = SignalCandidate(
        symbol="TCS",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("3400.00"),
        target=Decimal("3600.00"),
        confidence=0.85,
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("3450.00"),
    )

    # 1. Max positions block
    config = {"risk.max_open_positions": 0}
    order, decision = size_and_audit(cand, account, _ts(), config)
    assert order is None
    assert decision.action == "SKIP_ENTRY"
    assert decision.risk_gate_result == "BLOCKED"
    assert "RC-03 Max Open Positions" in decision.llm_reasoning


def test_size_and_audit_uses_session_pnl_not_lifetime_pnl():
    """size_and_audit must evaluate Gate RC-05 on session daily PnL, not lifetime loss."""
    from app.paper.accounting import ClosedTrade
    from app.paper.common import ExitReason

    now = _ts(minute=30, hour=10, day=23)  # Monday morning
    past_ts = _ts(minute=30, hour=14, day=20)  # Friday afternoon

    # Account with -₹5,000 historical loss from Friday (5% of 100k starting capital)
    account = PaperAccount("default", 100_000_00)
    account.cash_paise = 95_000_00
    account.realized_net_pnl_paise = -5000_00

    past_trade = ClosedTrade(
        position_id=1,
        symbol="INFY",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("1500.00"),
        exit_price=Decimal("1000.00"),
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
    account.closed_trades = [past_trade]

    cand = SignalCandidate(
        symbol="TCS",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("3400.00"),
        target=Decimal("3600.00"),
        confidence=0.85,
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("3450.00"),
        reasons=["Breakout 20-bar high"],
    )
    config = {
        "risk.per_trade_risk_pct": 0.5,
        "risk.daily_loss_limit_pct": 2.0,
        "risk.max_position_size_pct": 20.0,
        "risk.max_open_positions": 8,
    }

    # 1. On Monday morning before any trades today, RC-05 passes and trade is approved
    order, decision = size_and_audit(cand, account, now, config)
    assert order is not None
    assert decision.action == "ENTER_LONG"
    assert decision.risk_gate_result == "PASSED"
    assert "RC-05 Daily Loss Circuit Breaker" in decision.llm_reasoning

    # 2. Now simulate a loss occurring TODAY on Monday of ₹2,500 (> 2% circuit breaker)
    today_trade = ClosedTrade(
        position_id=2,
        symbol="RELIANCE",
        side=Side.BUY,
        quantity=10,
        entry_price=Decimal("2500.00"),
        exit_price=Decimal("2250.00"),
        opened_at=now - timedelta(minutes=20),
        closed_at=now - timedelta(minutes=5),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        exit_reason=ExitReason.STOP_LOSS,
        gross_pnl_paise=-2500_00,
        fees_paise=0,
        net_pnl_paise=-2500_00,
        r_multiple=Decimal("-1.0"),
    )
    account.closed_trades.append(today_trade)
    account.cash_paise = 92_500_00
    account.realized_net_pnl_paise = -7500_00

    order_today, decision_today = size_and_audit(cand, account, now, config)
    assert order_today is None
    assert decision_today.action == "SKIP_ENTRY"
    assert decision_today.risk_gate_result == "BLOCKED"
    assert "RC-05 Daily Loss Circuit Breaker" in decision_today.llm_reasoning


# ---------------------------------------------------------------------------
# 4. VantageStrategyV1 Integration
# ---------------------------------------------------------------------------


def test_vantage_strategy_v1_decide_and_drain_decisions():
    account = PaperAccount("default", 100_000_00)
    strategy = VantageStrategyV1(
        config={
            "strategy.trend_breakout.enabled": True,
            "strategy.trend_breakout.lookback_bars": 5,
            "strategy.trend_breakout.volume_multiplier": 1.5,
            "risk.per_trade_risk_pct": 0.5,
            "risk.max_position_size_pct": 10.0,
        }
    )

    bars_5m: list[Bar] = []
    for i in range(5):
        bars_5m.append(_bar(_ts(i * 5), "100", "105", "98", "102", 1000))
    # Seed warmup
    strategy.seed_warmup({"INFY": bars_5m})

    # Breakout bar (high 109, close 108 in top 25% of 103-109 range > prior 105 high)
    curr_t = _ts(30)
    breakout_5m = _bar(curr_t, "104", "109", "103", "108", 2000)
    strategy._bars_5m["INFY"].append(breakout_5m)
    strategy._latest_indicators["INFY"] = Indicators(
        ts=curr_t,
        close=Decimal("108"),
        ema_fast=Decimal("105"),
        ema_slow=Decimal("101"),
        rsi=Decimal("62"),
        atr=Decimal("2.0"),
        vwap=Decimal("103"),
        volume_avg=Decimal("1000"),
    )

    # Run decide
    orders = strategy.decide(curr_t, ProfileSpec("default", 100_000_00), account, [])
    assert len(orders) == 1
    assert orders[0].symbol == "INFY"

    # Decisions accumulated and drained cleanly
    decisions = strategy.drain_decisions()
    assert len(decisions) == 1
    assert decisions[0].symbol == "INFY"
    assert decisions[0].action == "ENTER_LONG"
    assert strategy.drain_decisions() == []  # Drained


# ---------------------------------------------------------------------------
# 5. Database Persistence & API Integration
# ---------------------------------------------------------------------------


def test_decision_journal_db_persistence_and_api():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    with session_factory() as session:
        session.add(
            Profile(id="default", name="Default Profile", starting_capital_paise=10_000_000)
        )
        session.commit()

    store = PostgresAccountStore(session_factory)

    # Persist a ProfileTickResult containing a decision record
    res = ProfileTickResult(profile_id="default")
    res.decisions.append(
        DecisionRecord(
            id="dec_test_01",
            symbol="RELIANCE",
            strategy="trend_breakout",
            action="ENTER_LONG",
            risk_gate_result="PASSED",
            confidence_score=Decimal("0.88"),
            llm_reasoning="Breakout test passed",
            ts=_ts(),
        )
    )

    state = {
        "version": 1,
        "last_bar_ts": None,
        "account": PaperAccount("default", 10_000_000).snapshot(),
    }
    store.save("default", state, res)

    # Verify row in DB
    with session_factory() as session:
        row = session.get(DecisionJournal, "dec_test_01")
        assert row is not None
        assert row.symbol == "RELIANCE"
        assert row.action == "ENTER_LONG"
        assert row.risk_gate_result == "PASSED"
        assert float(row.confidence_score) == 0.88

    # Verify FastAPI endpoint GET /api/v1/journal/decisions
    from app.db import get_session

    def override_get_session():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = override_get_session
    try:
        client = TestClient(app)
        resp = client.get("/api/v1/journal/decisions")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert data[0]["id"] == "dec_test_01"
        assert data[0]["symbol"] == "RELIANCE"
        assert data[0]["strategy"] == "trend_breakout"
        assert data[0]["action"] == "ENTER_LONG"
        assert data[0]["risk_gate_result"] == "PASSED"
        assert data[0]["confidence_score"] == 0.88
    finally:
        app.dependency_overrides.clear()


def test_multi_profile_decision_id_uniqueness_and_store_save():
    """Verify multiple profiles running in the same tick do not collide on decision IDs."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    store = PostgresAccountStore(session_factory)

    now = _ts(minute=20, hour=9)
    # Generate decisions for two profiles at the exact same second
    dec_default = DecisionRecord(
        id=generate_decision_id(now, "APOLLOHOSP", profile_id="default", seq=1),
        symbol="APOLLOHOSP",
        strategy="trend_breakout",
        action="SKIP_ENTRY",
        risk_gate_result="BLOCKED",
        confidence_score=Decimal("0.85"),
        llm_reasoning="Blocked by risk check",
        ts=now,
    )
    dec_live = DecisionRecord(
        id=generate_decision_id(now, "APOLLOHOSP", profile_id="live_pilot", seq=1),
        symbol="APOLLOHOSP",
        strategy="trend_breakout",
        action="SKIP_ENTRY",
        risk_gate_result="BLOCKED",
        confidence_score=Decimal("0.85"),
        llm_reasoning="Blocked by risk check",
        ts=now,
    )
    assert dec_default.id != dec_live.id

    res_default = ProfileTickResult("default", decisions=[dec_default])
    state_default = {
        "version": 1,
        "last_bar_ts": None,
        "account": PaperAccount("default", 10_000_000).snapshot(),
    }
    store.save("default", state_default, res_default)

    res_live = ProfileTickResult("live_pilot", decisions=[dec_live])
    state_live = {
        "version": 1,
        "last_bar_ts": None,
        "account": PaperAccount("live_pilot", 2_500_000).snapshot(),
    }
    # Must save without throwing UniqueViolation
    store.save("live_pilot", state_live, res_live)

    # Calling save again with the same decision record must gracefully skip without UniqueViolation
    store.save("live_pilot", state_live, res_live)

    with session_factory() as s:
        assert s.get(DecisionJournal, dec_default.id) is not None
        assert s.get(DecisionJournal, dec_live.id) is not None


def test_streaming_1m_bars_aggregate_into_5m_and_update_indicators():
    """Verify 1m bars streamed minute-by-minute aggregate into 5m bars and update indicators."""
    strategy = VantageStrategyV1(
        config={"strategy.trend_breakout.enabled": True}
    )
    # Seed 100 warmup bars so IndicatorCalculator is primed past WARMUP_BARS
    warmup: list[Bar] = []
    base_t = datetime(2026, 11, 18, 9, 15, tzinfo=IST)
    for i in range(100):
        t = base_t + timedelta(minutes=5 * i)
        warmup.append(_bar(t, "1500", "1505", "1495", "1500", 1000))
    strategy.seed_warmup({"INFY": warmup})
    assert "INFY" in strategy._latest_indicators
    old_ind_ts = strategy._latest_indicators["INFY"].ts

    # Stream minutes 09:15, 09:16, 09:17, 09:18 one by one for 19 Nov
    for minute in [15, 16, 17, 18]:
        t = datetime(2026, 11, 19, 9, minute, tzinfo=IST)
        bar = _bar(t, "1500", "1505", "1498", "1502", 500)
        strategy.update_bars([("INFY", bar)])
        # Bucket not yet complete: 5m bar count still 100
        assert len(strategy._bars_5m["INFY"]) == 100

    # Stream 5th minute 09:19
    t_19 = datetime(2026, 11, 19, 9, 19, tzinfo=IST)
    bar_19 = _bar(t_19, "1502", "1510", "1501", "1508", 800)
    strategy.update_bars([("INFY", bar_19)])

    # Completed 5m bar (09:15) must now exist and indicators updated
    assert len(strategy._bars_5m["INFY"]) == 101
    bar_5m = strategy._bars_5m["INFY"][-1]
    assert bar_5m.ts == datetime(2026, 11, 19, 9, 15, tzinfo=IST)
    assert bar_5m.close == Decimal("1508")
    assert strategy._latest_indicators["INFY"].ts == bar_5m.ts
    assert strategy._latest_indicators["INFY"].ts > old_ind_ts

