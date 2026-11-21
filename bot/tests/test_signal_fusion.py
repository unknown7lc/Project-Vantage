"""Unit and integration tests for WP-43: Signal Fusion v2 & News-Shock Breaker.

Tests cover:
  1. Multi-family signal fusion: momentum + bullish news boosts confidence and attaches evidence.
  2. Multi-family signal fusion: mean reversion + bullish news confirmation.
  3. Conflicting adverse news: vetoes BUY entries when negative news is detected.
  4. Non-veto mode: applies confidence penalty on conflicting news.
  5. Standalone technical setup with unmentioned ticker: passes in hybrid mode (Price + Volume).
  6. Strict fusion mode: rejects candidate when news confirmation is absent.
  7. Gate RC-10 news-shock breaker: adverse high-materiality shock within 30m blocks longs.
  8. Gate RC-10: old news (>30m), positive news, or non-BUY sides pass without blocking.
  9. Decision Journal formatting: Step 2 displays independent families and confidence progression.
  10. Sizing & audit pipeline (`size_and_audit`): emits orders on passed fusion, skips on blocked.
  11. Database loader (`load_recent_news_scores`): queries and converts DB rows to NewsScoreItem.
  12. End-to-end VantageStrategyV1 tick execution with news scores injected into decision pipeline.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.indicators import Indicators
from app.market_clock import IST
from app.models import Base, NewsItem, NewsScore
from app.news.loader import load_recent_news_scores
from app.paper.account import PaperAccount
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.risk.gates import eval_rc10_news_shock
from app.risk.models import (
    GateStatus,
    MarketRiskState,
    NewsScoreItem,
)
from app.strategy.base import SignalCandidate
from app.strategy.engine import VantageStrategyV1
from app.strategy.fusion import SignalFamily, apply_signal_fusion
from app.strategy.journal import format_reasoning
from app.strategy.sizing import size_and_audit


def _ts(minute: int = 30, hour: int = 10, day: int = 24) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


def _cand(
    symbol: str = "RELIANCE",
    side: Side = Side.BUY,
    stop_loss: Decimal = Decimal("2450.00"),
    target: Decimal = Decimal("2600.00"),
    limit_price: Decimal = Decimal("2500.00"),
    strategy: str = "trend_breakout",
    horizon: Horizon = Horizon.INTRADAY,
    confidence: float = 0.75,
    reasons: list[str] | None = None,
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
        reasons=reasons or ["Donchian 20-bar breakout", "Volume surge 2.1x ADV"],
    )


def _news_item(
    ticker: str = "RELIANCE",
    sentiment_score: float = 0.65,
    sentiment_label: str = "BULLISH",
    materiality: str = "HIGH",
    materiality_score: float = 0.90,
    event_type: str = "CONTRACT_WIN",
    headline: str = "Reliance bags mega green hydrogen export contract",
    age_mins: int = 15,
    now: datetime | None = None,
) -> NewsScoreItem:
    ref = now or _ts()
    return NewsScoreItem(
        ticker=ticker,
        timestamp=ref - timedelta(minutes=age_mins),
        sentiment_score=sentiment_score,
        sentiment_label=sentiment_label,
        materiality=materiality,
        materiality_score=materiality_score,
        event_type=event_type,
        headline=headline,
        rationale="Strong positive earnings accretive expansion deal.",
        source_reliability=0.85,
        news_id="news_rel_01",
    )


# ---------------------------------------------------------------------------
# 1. Multi-Family Signal Fusion Tests
# ---------------------------------------------------------------------------


def test_fusion_boosts_confidence_on_confirming_bullish_news():
    now = _ts()
    cand = _cand(symbol="RELIANCE", confidence=0.75)
    item = _news_item(ticker="RELIANCE", sentiment_score=0.70, age_mins=20, now=now)

    config = {
        "strategy.fusion.enabled": True,
        "strategy.fusion.news_lookback_hours": 24,
        "strategy.fusion.news_sentiment_threshold": 0.20,
        "strategy.fusion.min_agreement_families": 2,
    }

    res = apply_signal_fusion(cand, [item], config, now)

    assert res.passed
    assert res.raw_confidence == 0.75
    assert res.composite_confidence > 0.75
    assert res.composite_confidence <= 0.95
    assert SignalFamily.PRICE_MOMENTUM.value in res.confirming_families
    assert SignalFamily.VOLUME_FLOW.value in res.confirming_families
    assert SignalFamily.NEWS_SENTIMENT.value in res.confirming_families
    assert len(res.confirming_news) == 1
    assert res.fused_candidate is not None
    assert any("News sentiment confirmation" in r for r in res.fused_candidate.reasons)
    assert "Reliance bags mega green hydrogen" in res.fused_candidate.reasons[-1]


def test_fusion_with_mean_reversion_strategy():
    now = _ts()
    cand = SignalCandidate(
        symbol="TCS",
        side=Side.BUY,
        strategy="mean_reversion",
        stop_loss=Decimal("3400.00"),
        target=Decimal("3550.00"),
        confidence=0.70,
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("3450.00"),
        reasons=["RSI(14) oversold at 22", "Bullish reversal candle off lows"],
    )
    item = _news_item(
        ticker="TCS",
        sentiment_score=0.55,
        materiality="MEDIUM",
        event_type="CONTRACT_WIN",
        headline="TCS signs multi-year digital transformation deal with European bank",
        age_mins=60,
        now=now,
    )

    config = {"strategy.fusion.enabled": True}
    res = apply_signal_fusion(cand, [item], config, now)

    assert res.passed
    assert SignalFamily.MEAN_REVERSION.value in res.confirming_families
    assert SignalFamily.PRICE_MOMENTUM.value in res.confirming_families
    assert SignalFamily.NEWS_SENTIMENT.value in res.confirming_families
    assert res.composite_confidence > 0.70


# ---------------------------------------------------------------------------
# 2. Conflicting Adverse News Tests
# ---------------------------------------------------------------------------


def test_fusion_vetoes_buy_candidate_on_adverse_news():
    now = _ts()
    cand = _cand(symbol="ADANIENT", confidence=0.80)
    adverse_news = _news_item(
        ticker="ADANIENT",
        sentiment_score=-0.75,
        sentiment_label="BEARISH",
        materiality="HIGH",
        materiality_score=0.95,
        event_type="REGULATORY",
        headline="Regulator issues show-cause notice over governance queries",
        age_mins=10,
        now=now,
    )

    config = {
        "strategy.fusion.enabled": True,
        "strategy.fusion.veto_on_negative_news": True,
    }

    res = apply_signal_fusion(cand, [adverse_news], config, now)

    assert not res.passed
    assert res.rejection_reason is not None
    assert "Conflicting adverse news on ADANIENT" in res.rejection_reason
    assert "Regulator issues show-cause notice" in res.rejection_reason
    assert res.fused_candidate is None


def test_fusion_applies_penalty_when_veto_is_disabled():
    now = _ts()
    cand = _cand(symbol="SBIN", confidence=0.80)
    mild_bad_news = _news_item(
        ticker="SBIN",
        sentiment_score=-0.35,
        sentiment_label="BEARISH",
        materiality="LOW",
        materiality_score=0.30,
        event_type="MACRO",
        headline="Deposit cost rise seen pressuring banking margins slightly",
        age_mins=120,
        now=now,
    )

    config = {
        "strategy.fusion.enabled": True,
        "strategy.fusion.veto_on_negative_news": False,
    }

    res = apply_signal_fusion(cand, [mild_bad_news], config, now)

    assert res.passed
    assert res.composite_confidence < res.raw_confidence
    assert res.composite_confidence == 0.65  # 0.80 - 0.15


# ---------------------------------------------------------------------------
# 3. Standalone Technical Signals (No News / Strict Mode)
# ---------------------------------------------------------------------------


def test_fusion_passes_standalone_technical_in_hybrid_mode():
    now = _ts()
    cand = _cand(symbol="INFY", confidence=0.75)

    config = {
        "strategy.fusion.enabled": True,
        "strategy.fusion.mode": "hybrid",
        "strategy.fusion.min_agreement_families": 2,
    }

    # No news items at all
    res = apply_signal_fusion(cand, [], config, now)

    assert res.passed
    assert res.composite_confidence == 0.75
    assert SignalFamily.PRICE_MOMENTUM.value in res.confirming_families
    assert SignalFamily.VOLUME_FLOW.value in res.confirming_families
    assert any("standalone technical signal" in r for r in res.fusion_reasons)


def test_fusion_rejects_standalone_technical_in_strict_mode():
    now = _ts()
    cand = _cand(symbol="INFY", confidence=0.75)

    config = {
        "strategy.fusion.enabled": True,
        "strategy.fusion.mode": "strict",
    }

    res = apply_signal_fusion(cand, [], config, now)

    assert not res.passed
    assert "Strict fusion requires news sentiment confirmation" in (res.rejection_reason or "")


def test_fusion_disabled_passes_unchanged():
    now = _ts()
    cand = _cand(symbol="INFY", confidence=0.75)
    config = {"strategy.fusion.enabled": False}

    res = apply_signal_fusion(cand, [], config, now)

    assert res.passed
    assert res.composite_confidence == 0.75
    assert "Signal fusion disabled in config" in res.fusion_reasons[0]


# ---------------------------------------------------------------------------
# 4. Gate RC-10 News-Shock Breaker Tests
# ---------------------------------------------------------------------------


def test_rc10_news_shock_breaker_integration_with_headline():
    now = _ts()
    shock_item = _news_item(
        ticker="RELIANCE",
        sentiment_score=-0.80,
        sentiment_label="BEARISH",
        materiality="HIGH",
        materiality_score=0.92,
        headline="Major fire shuts key refining unit for several weeks",
        age_mins=12,
        now=now,
    )

    market_state = MarketRiskState(now=now, news_scores=[shock_item])
    config = {
        "risk.news_shock_window_sec": 1800,  # 30 min
        "risk.news_shock_min_materiality": 0.70,
    }

    cand = _cand(symbol="RELIANCE", side=Side.BUY)
    res = eval_rc10_news_shock(cand, market_state, config)

    assert not res.passed
    assert res.status == GateStatus.BREACHED
    assert "Major fire shuts key refining unit" in res.message
    assert "12m ago" in res.message


def test_rc10_allows_shorts_or_exits_even_with_shock():
    now = _ts()
    shock_item = _news_item(ticker="RELIANCE", sentiment_score=-0.80, age_mins=10, now=now)
    market_state = MarketRiskState(now=now, news_scores=[shock_item])
    cand_sell = _cand(symbol="RELIANCE", side=Side.SELL)

    res = eval_rc10_news_shock(cand_sell, market_state, {})
    assert res.passed
    assert "Shorts / Exits not blocked by news shock" in res.message


def test_rc10_old_news_shock_outside_window_passes():
    now = _ts()
    old_shock = _news_item(ticker="RELIANCE", sentiment_score=-0.80, age_mins=45, now=now)
    market_state = MarketRiskState(now=now, news_scores=[old_shock])

    cand = _cand(symbol="RELIANCE", side=Side.BUY)
    res = eval_rc10_news_shock(cand, market_state, {"risk.news_shock_window_sec": 1800})
    assert res.passed


# ---------------------------------------------------------------------------
# 5. Decision Journal Formatting Tests
# ---------------------------------------------------------------------------


def test_decision_journal_format_reasoning_renders_fused_evidence():
    now = _ts()
    item = _news_item(
        ticker="RELIANCE",
        sentiment_score=0.68,
        materiality="HIGH",
        event_type="CONTRACT_WIN",
        headline="Reliance secures solar gigawatt tender in Gujarat",
        age_mins=15,
        now=now,
    )

    reasoning = format_reasoning(
        reasons=["Donchian 20-bar breakout above ₹2,500", "Volume surge 2.4x ADV"],
        confidence=0.84,
        raw_confidence=0.74,
        confirming_families=["PRICE_MOMENTUM", "VOLUME_FLOW", "NEWS_SENTIMENT"],
        confirming_news=[item],
        risk_checks=[("RC-01 Per-Trade Risk", "Within 0.50% equity cap", True)],
        verdict="Routed MARKET BUY 20 RELIANCE @ ₹2,500.00.",
    )

    assert "[STEP 1 · TECHNICAL SIGNAL EVALUATION]" in reasoning
    assert "Donchian 20-bar breakout" in reasoning
    assert "[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]" in reasoning
    assert "PRICE_MOMENTUM, VOLUME_FLOW, NEWS_SENTIMENT" in reasoning
    assert "Reliance secures solar gigawatt tender in Gujarat" in reasoning
    assert "sentiment score: +0.68" in reasoning
    assert "Raw conviction: 0.74 → composite confidence: 0.84" in reasoning
    assert "(+0.10 news sentiment adjustment)" in reasoning
    assert "[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]" in reasoning
    assert "[PASS]" in reasoning


# ---------------------------------------------------------------------------
# 6. Sizing and Audit Pipeline (`size_and_audit`) Tests
# ---------------------------------------------------------------------------


def test_size_and_audit_with_fused_bullish_news_succeeds():
    now = _ts()
    account = PaperAccount("default", 100_000_00)
    cand = _cand(symbol="TCS", confidence=0.72)
    news_item = _news_item(
        ticker="TCS",
        sentiment_score=0.75,
        headline="TCS wins $1B cloud transformation contract",
        now=now,
    )

    market_state = MarketRiskState(
        now=now,
        quote_timestamps={"TCS": now},
        latest_prices={"TCS": Decimal("2500.00")},
        news_scores=[news_item],
    )
    config = {
        "risk.per_trade_risk_pct": 0.5,
        "risk.max_position_size_pct": 10.0,
        "risk.max_open_positions": 8,
        "strategy.fusion.enabled": True,
    }

    order, decision = size_and_audit(cand, account, now, config, market_state=market_state)

    assert order is not None
    assert order.symbol == "TCS"
    assert decision.action == "ENTER_LONG"
    assert decision.risk_gate_result == "PASSED"
    assert decision.confidence_score > Decimal("0.72")
    assert "TCS wins $1B cloud transformation" in decision.llm_reasoning


def test_size_and_audit_vetoed_by_adverse_news():
    now = _ts()
    account = PaperAccount("default", 100_000_00)
    cand = _cand(symbol="TCS", confidence=0.75)
    bad_news = _news_item(
        ticker="TCS",
        sentiment_score=-0.70,
        sentiment_label="BEARISH",
        materiality="HIGH",
        headline="Key client cancels multi-year contract citing cost cuts",
        now=now,
    )

    market_state = MarketRiskState(
        now=now,
        quote_timestamps={"TCS": now},
        latest_prices={"TCS": Decimal("2500.00")},
        news_scores=[bad_news],
    )
    config = {
        "strategy.fusion.enabled": True,
        "strategy.fusion.veto_on_negative_news": True,
    }

    order, decision = size_and_audit(cand, account, now, config, market_state=market_state)

    assert order is None
    assert decision.action == "SKIP_ENTRY"
    assert decision.risk_gate_result == "BLOCKED"
    assert "Conflicting adverse news on TCS" in decision.llm_reasoning
    assert "Key client cancels multi-year contract" in decision.llm_reasoning


# ---------------------------------------------------------------------------
# 7. Database News Loader Tests
# ---------------------------------------------------------------------------


def test_load_recent_news_scores_from_database():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    now = datetime(2026, 11, 24, 10, 30, tzinfo=UTC)

    with session_factory() as session:
        # Create news items
        item1 = NewsItem(
            id="item_01",
            title="Reliance announces record quarterly earnings beat",
            published_at=now - timedelta(hours=2),
            fetched_at=now - timedelta(hours=2),
            source="REUTERS",
            primary_ticker="RELIANCE",
            tickers=["RELIANCE"],
            is_relevant=True,
        )
        item2 = NewsItem(
            id="item_02",
            title="Stale news item from 3 days ago",
            published_at=now - timedelta(hours=72),
            fetched_at=now - timedelta(hours=72),
            source="PTI",
            primary_ticker="INFY",
            tickers=["INFY"],
            is_relevant=True,
        )
        session.add_all([item1, item2])
        session.flush()

        score1 = NewsScore(
            id="score_01",
            news_id="item_01",
            ticker="RELIANCE",
            sentiment_score=Decimal("0.75"),
            sentiment_label="BULLISH",
            materiality="HIGH",
            event_type="EARNINGS",
            confidence=Decimal("0.90"),
            rationale="Robust EBITDA growth across retail and oil-to-chemicals.",
            source_reliability=Decimal("0.85"),
        )
        score2 = NewsScore(
            id="score_02",
            news_id="item_02",
            ticker="INFY",
            sentiment_score=Decimal("0.50"),
            sentiment_label="BULLISH",
            materiality="LOW",
            event_type="CONTRACT_WIN",
            confidence=Decimal("0.80"),
            rationale="Routine IT contract.",
            source_reliability=Decimal("0.80"),
        )
        session.add_all([score1, score2])
        session.commit()

        # Query recent news with 48h lookback
        loaded = load_recent_news_scores(
            session, symbols=["RELIANCE", "INFY"], lookback_hours=48, now=now
        )

        assert len(loaded) == 1
        scored = loaded[0]
        assert scored.ticker == "RELIANCE"
        assert scored.sentiment_score == 0.75
        assert scored.materiality == "HIGH"
        assert scored.materiality_score >= 0.70
        assert scored.event_type == "EARNINGS"
        assert scored.headline == "Reliance announces record quarterly earnings beat"
        assert scored.news_id == "item_01"


# ---------------------------------------------------------------------------
# 8. End-to-End VantageStrategyV1 Integration with News Scores
# ---------------------------------------------------------------------------


def test_vantage_strategy_v1_decide_integrates_news_scores():
    now = _ts(minute=45, hour=10)
    account = PaperAccount("default", 100_000_00)

    strat = VantageStrategyV1(
        config={
            "strategy.trend_breakout.enabled": True,
            "strategy.trend_breakout.lookback_bars": 5,
            "strategy.trend_breakout.volume_multiplier": 1.5,
            "strategy.fusion.enabled": True,
            "risk.per_trade_risk_pct": 0.5,
            "risk.max_position_size_pct": 10.0,
        }
    )

    # Inject recent scored news item
    news_item = _news_item(
        ticker="RELIANCE",
        sentiment_score=0.72,
        materiality="HIGH",
        event_type="CONTRACT_WIN",
        headline="Reliance bags major strategic deal",
        age_mins=10,
        now=now,
    )
    strat.update_news([news_item])

    # Seed 5-minute bars to trigger breakout
    bars_5m: list[Bar] = []
    for i in range(5):
        t = _ts(minute=i * 5, hour=9)
        bars_5m.append(
            Bar(
                ts=t,
                open=Decimal("100"),
                high=Decimal("110"),
                low=Decimal("95"),
                close=Decimal("105"),
                volume=1000,
            )
        )

    # Seed warmup
    strat.seed_warmup({"RELIANCE": bars_5m})

    # Breakout bar
    breakout_bar = Bar(
        ts=now,
        open=Decimal("108"),
        high=Decimal("115"),
        low=Decimal("107"),
        close=Decimal("114"),
        volume=2500,
    )
    strat._bars_5m["RELIANCE"].append(breakout_bar)
    strat._latest_indicators["RELIANCE"] = Indicators(
        ts=now,
        close=Decimal("114"),
        ema_fast=Decimal("110"),
        ema_slow=Decimal("105"),
        rsi=Decimal("65"),
        atr=Decimal("3.0"),
        vwap=Decimal("108"),
        volume_avg=Decimal("1000"),
    )

    from app.engine.ports import ProfileSpec
    profile = ProfileSpec(id="default", starting_capital_paise=100_000_00)

    orders = strat.decide(now, profile, account, [])
    decisions = strat.drain_decisions()

    assert len(orders) >= 1
    assert orders[0].symbol == "RELIANCE"
    assert len(decisions) >= 1
    rel_dec = decisions[0]
    assert rel_dec.symbol == "RELIANCE"
    assert rel_dec.action == "ENTER_LONG"
    assert rel_dec.risk_gate_result == "PASSED"
    assert "Reliance bags major strategic deal" in rel_dec.llm_reasoning
    assert "NEWS_SENTIMENT" in rel_dec.llm_reasoning
