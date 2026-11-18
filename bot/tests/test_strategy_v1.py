"""Unit and integration tests for WP-23 Strategy Engine v1 and Decision Journal."""

from datetime import datetime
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
from app.strategy.journal import DecisionRecord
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

    # Breakout bar
    curr_t = _ts(30)
    breakout_5m = _bar(curr_t, "104", "110", "103", "108", 2000)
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
