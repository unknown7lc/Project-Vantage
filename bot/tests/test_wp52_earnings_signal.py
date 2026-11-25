"""Unit and integration tests for WP-52: Post-Announcement Earnings Drift (PEAD) & Blackout."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.earnings.models import (
    EarningsEvent,
    EarningsReport,
    EarningsStatus,
    HeadlineSurprise,
)
from app.earnings.signal import EarningsSignalSnapshot, evaluate_earnings_surprise
from app.earnings.store import (
    load_recent_earnings_signals,
    upsert_earnings_event,
    upsert_earnings_report,
)
from app.indicators import Indicators
from app.market_clock import IST
from app.paper.account import PaperAccount
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.risk.gates import eval_rc09_earnings_blackout
from app.risk.models import GateStatus, MarketRiskState
from app.strategy.base import SignalCandidate
from app.strategy.earnings_drift import EarningsDriftStrategy
from app.strategy.engine import VantageStrategyV1
from app.strategy.fusion import SignalFamily, apply_signal_fusion


def _ist_dt(day: int = 25, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


def _sample_report(
    *,
    symbol: str = "INFY",
    report_date: date = date(2026, 11, 23),
    headline: str = HeadlineSurprise.POSITIVE.value,
    yoy_rev: float = 14.5,
    yoy_pat: float = 22.0,
    ebitda_margin: float = 24.1,
    one_offs: tuple[str, ...] = (),
) -> EarningsReport:
    return EarningsReport(
        id=f"rep_{symbol.lower()}_q2fy27",
        symbol=symbol,
        fiscal_quarter="Q2 FY27",
        report_date=report_date,
        revenue_cr=Decimal("42500.00"),
        ebitda_cr=Decimal("10242.50"),
        pat_cr=Decimal("7150.00"),
        ebitda_margin_pct=Decimal(str(ebitda_margin)),
        yoy_revenue_growth_pct=Decimal(str(yoy_rev)),
        yoy_pat_growth_pct=Decimal(str(yoy_pat)),
        eps=Decimal("17.25"),
        headline_surprise=headline,
        guidance_summary="Raised FY27 guidance.",
        one_offs=list(one_offs),
    )


def _sample_event(
    *,
    symbol: str = "INFY",
    announcement_date: date = date(2026, 11, 23),
    status: str = EarningsStatus.ANNOUNCED.value,
    surprise_pct: float | None = 8.5,
) -> EarningsEvent:
    return EarningsEvent(
        id=f"ev_{symbol.lower()}_q2fy27",
        symbol=symbol,
        company_name=f"{symbol} Limited",
        announcement_date=announcement_date,
        fiscal_quarter="Q2 FY27",
        status=status,
        surprise_pct=surprise_pct,
        llm_summary="Strong deal wins and margin expansion.",
    )


def _sample_indicators(
    *,
    close: Decimal = Decimal("1850.00"),
    vwap: Decimal = Decimal("1835.00"),
    ema_fast: Decimal = Decimal("1842.00"),
    ema_slow: Decimal = Decimal("1830.00"),
    atr: Decimal = Decimal("15.00"),
    volume_avg: Decimal = Decimal("10000"),
    ts: datetime | None = None,
) -> Indicators:
    return Indicators(
        ts=ts or _ist_dt(25, 10, 0),
        close=close,
        ema_fast=ema_fast,
        ema_slow=ema_slow,
        rsi=Decimal("62.0"),
        atr=atr,
        vwap=vwap,
        volume_avg=volume_avg,
    )


def _bullish_bars(ts: datetime | None = None, volume: int = 18000) -> list[Bar]:
    bar_ts = ts or _ist_dt(25, 10, 0)
    return [
        Bar(
            ts=bar_ts - timedelta(minutes=5),
            open=Decimal("1832.00"),
            high=Decimal("1840.00"),
            low=Decimal("1830.00"),
            close=Decimal("1838.00"),
            volume=9500,
        ),
        Bar(
            ts=bar_ts,
            open=Decimal("1838.00"),
            high=Decimal("1854.00"),
            low=Decimal("1836.00"),
            close=Decimal("1850.00"),
            volume=volume,
        ),
    ]


# ---------------------------------------------------------------------------
# 1. Pure signal evaluation tests
# ---------------------------------------------------------------------------


def test_evaluate_earnings_surprise_none_cases():
    assert evaluate_earnings_surprise(None, None, date(2026, 11, 25)) is None
    future_rep = _sample_report(report_date=date(2026, 11, 26))
    assert evaluate_earnings_surprise(future_rep, None, date(2026, 11, 25)) is None


def test_evaluate_earnings_surprise_positive_and_one_offs_discount():
    rep = _sample_report()
    ev = _sample_event()
    snap = evaluate_earnings_surprise(rep, ev, date(2026, 11, 25))
    assert snap is not None
    assert snap.symbol == "INFY"
    assert snap.direction == "BULLISH"
    assert snap.drift_eligible is True
    assert snap.age_days == 2
    assert 0.25 <= snap.surprise_score <= 1.0

    # One-offs should apply a 0.15 quality discount
    rep_oneoff = _sample_report(one_offs=("Exceptional gain from subsidiary sale",))
    snap_oneoff = evaluate_earnings_surprise(rep_oneoff, ev, date(2026, 11, 25))
    assert snap_oneoff is not None
    assert snap_oneoff.surprise_score < snap.surprise_score

    payload = snap.to_dict()
    assert payload["symbol"] == "INFY"
    assert payload["report_date"] == "2026-11-23"
    assert payload["drift_eligible"] is True


def test_evaluate_earnings_surprise_negative_and_window_expiry():
    neg_rep = _sample_report(
        headline=HeadlineSurprise.NEGATIVE.value,
        yoy_rev=-4.0,
        yoy_pat=-18.0,
    )
    neg_ev = _sample_event(surprise_pct=-9.5)
    snap = evaluate_earnings_surprise(neg_rep, neg_ev, date(2026, 11, 24))
    assert snap is not None
    assert snap.direction == "BEARISH"
    assert snap.drift_eligible is False
    assert snap.surprise_score < 0

    # Outside drift_window_days (5 days) -> drift_eligible=False
    old_rep = _sample_report(report_date=date(2026, 11, 15))
    expired = evaluate_earnings_surprise(old_rep, None, date(2026, 11, 25), drift_window_days=5)
    assert expired is not None
    assert expired.age_days == 10
    assert expired.drift_eligible is False


def test_evaluate_earnings_surprise_event_only_fallback():
    ev_pos = _sample_event(surprise_pct=7.5)
    snap_pos = evaluate_earnings_surprise(None, ev_pos, date(2026, 11, 25))
    assert snap_pos is not None
    assert snap_pos.headline_surprise == "POSITIVE"
    assert snap_pos.direction == "BULLISH"
    assert snap_pos.drift_eligible is True

    ev_neg = _sample_event(surprise_pct=-7.5)
    snap_neg = evaluate_earnings_surprise(None, ev_neg, date(2026, 11, 25))
    assert snap_neg is not None
    assert snap_neg.headline_surprise == "NEGATIVE"
    assert snap_neg.direction == "BEARISH"
    assert snap_neg.drift_eligible is False


# ---------------------------------------------------------------------------
# 2. EarningsDriftStrategy unit tests
# ---------------------------------------------------------------------------


def test_earnings_drift_strategy_emits_buy_on_confirmed_accumulation():
    snap = evaluate_earnings_surprise(_sample_report(), _sample_event(), date(2026, 11, 25))
    assert snap is not None
    strat = EarningsDriftStrategy({"INFY": snap})
    cands = strat.evaluate(
        "INFY",
        _sample_indicators(),
        _bullish_bars(),
        {"strategy.earnings_drift.enabled": True, "swing.enabled": False},
    )
    assert len(cands) == 1
    c = cands[0]
    assert c.strategy == "earnings_drift"
    assert c.side is Side.BUY
    assert c.horizon is Horizon.INTRADAY
    assert c.stop_loss < Decimal("1850.00")
    assert c.target > Decimal("1850.00")
    # 2.0R check
    risk = Decimal("1850.00") - c.stop_loss
    assert c.target - Decimal("1850.00") >= Decimal("2.0") * risk - Decimal("0.05")
    # NSE tick alignment
    assert (c.stop_loss * 100) % 5 == 0
    assert (c.target * 100) % 5 == 0


def test_earnings_drift_strategy_filters_and_swing_and_alias():
    snap = evaluate_earnings_surprise(
        _sample_report(symbol="TATAMOTORS"),
        _sample_event(symbol="TATAMOTORS"),
        date(2026, 11, 25),
    )
    assert snap is not None
    strat = EarningsDriftStrategy({"TATAMOTORS": snap})

    # Disabled in config
    assert (
        strat.evaluate(
            "TMPV",
            _sample_indicators(),
            _bullish_bars(),
            {"strategy.earnings_drift.enabled": False},
        )
        == []
    )

    # Opening volatility filter (09:20 IST < 09:30 IST)
    early_ts = _ist_dt(25, 9, 20)
    assert (
        strat.evaluate(
            "TMPV",
            _sample_indicators(ts=early_ts),
            _bullish_bars(ts=early_ts),
            {"strategy.earnings_drift.enabled": True},
        )
        == []
    )

    # Sell-the-news fade (close <= vwap)
    assert (
        strat.evaluate(
            "TMPV",
            _sample_indicators(close=Decimal("1820.00"), vwap=Decimal("1835.00")),
            _bullish_bars(),
            {"strategy.earnings_drift.enabled": True},
        )
        == []
    )

    # Insufficient volume
    assert (
        strat.evaluate(
            "TMPV",
            _sample_indicators(),
            _bullish_bars(volume=9000),
            {"strategy.earnings_drift.enabled": True},
        )
        == []
    )

    # Alias TMPV <-> TATAMOTORS + swing.enabled=True -> Horizon.SWING
    swing_cands = strat.evaluate(
        "TMPV",
        _sample_indicators(),
        _bullish_bars(),
        {"strategy.earnings_drift.enabled": True, "swing.enabled": True},
    )
    assert len(swing_cands) == 1
    assert swing_cands[0].horizon is Horizon.SWING


# ---------------------------------------------------------------------------
# 3. Signal Fusion & Gate RC-09 tests
# ---------------------------------------------------------------------------


def test_fusion_vetoes_negative_earnings_and_boosts_positive_earnings():
    cand = SignalCandidate(
        symbol="INFY",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("1810.00"),
        target=Decimal("1930.00"),
        confidence=0.72,
        horizon=Horizon.INTRADAY,
        reasons=["Breakout above VWAP"],
        limit_price=Decimal("1850.00"),
    )
    now = _ist_dt(25, 10, 0)

    neg_snap = evaluate_earnings_surprise(
        _sample_report(headline=HeadlineSurprise.NEGATIVE.value, yoy_pat=-15.0, yoy_rev=-3.0),
        _sample_event(surprise_pct=-8.0),
        date(2026, 11, 25),
    )
    assert neg_snap is not None
    res_veto = apply_signal_fusion(
        cand,
        [],
        {"strategy.fusion.enabled": True, "strategy.fusion.veto_on_negative_earnings": True},
        now,
        earnings_signals={"INFY": neg_snap},
    )
    assert res_veto.passed is False
    assert "Negative earnings surprise" in (res_veto.rejection_reason or "")

    # Positive earnings surprise boosts trend_breakout confidence and adds EARNINGS_SURPRISE family
    pos_snap = evaluate_earnings_surprise(_sample_report(), _sample_event(), date(2026, 11, 25))
    assert pos_snap is not None
    res_boost = apply_signal_fusion(
        cand,
        [],
        {"strategy.fusion.enabled": True},
        now,
        earnings_signals={"INFY": pos_snap},
    )
    assert res_boost.passed is True
    assert SignalFamily.EARNINGS_SURPRISE.value in res_boost.confirming_families
    assert res_boost.composite_confidence > cand.confidence


def test_rc09_post_earnings_negative_blackout():
    neg_snap = EarningsSignalSnapshot(
        symbol="TATAMOTORS",
        fiscal_quarter="Q2 FY27",
        report_date=date(2026, 11, 24),
        headline_surprise="NEGATIVE",
        surprise_score=-0.65,
        yoy_revenue_growth_pct=-5.0,
        yoy_pat_growth_pct=-22.0,
        ebitda_margin_pct=11.0,
        eps_surprise_pct=-10.0,
        direction="BEARISH",
        drift_eligible=False,
        age_days=1,
    )
    cand_buy = SignalCandidate(
        symbol="TMPV",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("900.00"),
        target=Decimal("960.00"),
        confidence=0.75,
        horizon=Horizon.INTRADAY,
        reasons=["Breakout"],
        limit_price=Decimal("920.00"),
    )
    state = MarketRiskState(
        now=_ist_dt(25, 10, 0),
        earnings_signals={"TATAMOTORS": neg_snap},
    )
    gate_blocked = eval_rc09_earnings_blackout(
        cand_buy,
        state,
        {"universe.post_earnings_negative_blackout_days": 1},
    )
    assert gate_blocked.passed is False
    assert gate_blocked.status is GateStatus.BREACHED
    assert "Negative Earnings Cool-off" in gate_blocked.current

    # If cool-off window is 0 days, T+1 passes
    gate_passed = eval_rc09_earnings_blackout(
        cand_buy,
        state,
        {"universe.post_earnings_negative_blackout_days": 0},
    )
    assert gate_passed.passed is True

    # Lowercase candidate symbol + lowercase signal map key still triggers RC-09 blackout
    cand_lower = SignalCandidate(
        symbol="tmpv",
        side=Side.BUY,
        strategy="trend_breakout",
        stop_loss=Decimal("900.00"),
        target=Decimal("960.00"),
        confidence=0.75,
        horizon=Horizon.INTRADAY,
        reasons=["Breakout"],
        limit_price=Decimal("920.00"),
    )
    state_lower = MarketRiskState(
        now=_ist_dt(25, 10, 0),
        earnings_signals={"tatamotors": neg_snap},
    )
    gate_lower = eval_rc09_earnings_blackout(
        cand_lower,
        state_lower,
        {"universe.post_earnings_negative_blackout_days": 1},
    )
    assert gate_lower.passed is False
    assert gate_lower.status is GateStatus.BREACHED


# ---------------------------------------------------------------------------
# 4. Store, API, and End-to-End Strategy Engine integration tests
# ---------------------------------------------------------------------------


def test_store_and_api_earnings_signals(client, session):
    upsert_earnings_report(session, _sample_report(symbol="INFY", report_date=date.today()))
    upsert_earnings_event(session, _sample_event(symbol="INFY", announcement_date=date.today()))
    upsert_earnings_report(
        session,
        _sample_report(
            symbol="WIPRO",
            report_date=date.today(),
            headline=HeadlineSurprise.NEGATIVE.value,
            yoy_rev=-2.0,
            yoy_pat=-15.0,
        ),
    )
    session.commit()

    signals = load_recent_earnings_signals(
        session, symbols=["INFY", "WIPRO"], as_of=date.today(), drift_window_days=5
    )
    assert "INFY" in signals
    assert signals["INFY"].direction == "BULLISH"
    assert signals["INFY"].drift_eligible is True
    assert "WIPRO" in signals
    assert signals["WIPRO"].direction == "BEARISH"
    assert signals["WIPRO"].drift_eligible is False

    resp = client.get("/api/v1/earnings/signals?eligible_only=true")
    assert resp.status_code == 200
    data = resp.json()
    syms = [row["symbol"] for row in data]
    assert "INFY" in syms
    assert "WIPRO" not in syms

    resp_sym = client.get("/api/v1/earnings/signals?symbol=WIPRO")
    assert resp_sym.status_code == 200
    wipro_rows = resp_sym.json()
    assert len(wipro_rows) == 1
    assert wipro_rows[0]["direction"] == "BEARISH"

    bad_window = client.get("/api/v1/earnings/signals?window_days=99")
    assert bad_window.status_code == 422


def test_strategy_v1_end_to_end_earnings_drift_order():
    now = _ist_dt(25, 10, 0)
    # Build >= 100 warmup bars so IndicatorCalculator converges (WARMUP_BARS=100)
    warmup: list[Bar] = []
    base_ts = _ist_dt(23, 9, 15)
    for i in range(105):
        t = base_ts + timedelta(minutes=5 * i)
        px = Decimal("1820.00") + Decimal(i) * Decimal("0.20")
        warmup.append(
            Bar(
                ts=t,
                open=px,
                high=px + Decimal("3.00"),
                low=px - Decimal("2.00"),
                close=px + Decimal("1.00"),
                volume=10000,
            )
        )

    engine = VantageStrategyV1(
        strategies=[EarningsDriftStrategy()],
        config={
            "strategy.earnings_drift.enabled": True,
            "strategy.fusion.enabled": True,
            "strategy.fusion.min_agreement_families": 2,
            "risk.max_open_positions": 5,
            "risk.max_capital_per_position_pct": 25.0,
            "risk.max_total_deployed_pct": 80.0,
            "risk.max_daily_loss_pct": 5.0,
        },
        warmup_bars={"INFY": warmup},
    )
    snap = evaluate_earnings_surprise(_sample_report(), _sample_event(), now.date())
    assert snap is not None
    engine.update_earnings_signals({"INFY": snap})

    account = PaperAccount("intraday_default", 100_000_000)
    from app.engine.ports import ProfileSpec

    profile = ProfileSpec(id="intraday_default", starting_capital_paise=100_000_000)
    # 5 1m bars forming a strong bullish 5m accumulation candle at 09:55 IST
    tick_bars = [
        (
            "INFY",
            Bar(
                ts=_ist_dt(25, 9, 55) + timedelta(minutes=m),
                open=Decimal("1838.00"),
                high=Decimal("1855.00"),
                low=Decimal("1837.00"),
                close=Decimal("1852.00"),
                volume=5000,
            ),
        )
        for m in range(5)
    ]
    orders = engine.decide(
        now=now.astimezone(UTC),
        bars=tick_bars,
        account=account,
        profile=profile,
    )
    assert len(orders) == 1
    assert orders[0].symbol == "INFY"
    assert orders[0].strategy == "earnings_drift"
    assert orders[0].side is Side.BUY


def test_store_lookback_and_upcoming_event_isolation(session):
    ref_day = date(2026, 11, 25)
    # T-3 negative report: outside drift_window_days=1, inside lookback_days=3
    upsert_earnings_report(
        session,
        _sample_report(
            symbol="TCS",
            report_date=date(2026, 11, 22),
            headline=HeadlineSurprise.NEGATIVE.value,
            yoy_rev=-2.0,
            yoy_pat=-15.0,
        ),
    )
    # T-2 announced event with surprise_pct=8.5, plus a newer T-0 UPCOMING event with None
    upsert_earnings_report(
        session,
        _sample_report(symbol="INFY", report_date=date(2026, 11, 23)),
    )
    upsert_earnings_event(
        session,
        _sample_event(
            symbol="INFY",
            announcement_date=date(2026, 11, 23),
            status=EarningsStatus.ANNOUNCED.value,
            surprise_pct=8.5,
        ),
    )
    upsert_earnings_event(
        session,
        EarningsEvent(
            id="ev_infy_q3fy27_upcoming",
            symbol="INFY",
            company_name="INFY Limited",
            announcement_date=ref_day,
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.UPCOMING.value,
            surprise_pct=None,
        ),
    )
    session.commit()

    sigs = load_recent_earnings_signals(
        session,
        symbols=["TCS", "INFY"],
        as_of=ref_day,
        drift_window_days=1,
        lookback_days=3,
    )
    assert "TCS" in sigs
    assert sigs["TCS"].direction == "BEARISH"
    assert sigs["TCS"].drift_eligible is False

    # INFY should still retain the T-2 ANNOUNCED surprise_pct=8.5 despite T-0 UPCOMING row
    assert "INFY" in sigs
    assert sigs["INFY"].eps_surprise_pct == 8.5
    assert sigs["INFY"].drift_eligible is False  # T+2 > drift_window_days=1


def test_tick_endpoint_wires_earnings_signals_into_strategy(client, session):
    import time

    from app import tick_api
    from app.engine.memory import InMemoryAccountStore, InMemoryBarSource
    from app.settings import Settings, get_settings
    from app.tick_auth import sign

    tick_now = _ist_dt(25, 10, 0)
    upsert_earnings_report(
        session,
        _sample_report(symbol="INFY", report_date=tick_now.date() - timedelta(days=1)),
    )
    upsert_earnings_event(
        session,
        _sample_event(
            symbol="INFY",
            announcement_date=tick_now.date() - timedelta(days=1),
            surprise_pct=9.0,
        ),
    )
    session.commit()

    secret = "wp52-tick-secret"
    store = InMemoryAccountStore()
    overrides = client.app.dependency_overrides
    prev_strat = tick_api._strategy_instance
    tick_api._strategy_instance = None
    overrides[get_settings] = lambda: Settings(database_url="sqlite://", tick_hmac_secret=secret)
    overrides[tick_api.get_bar_source] = lambda: InMemoryBarSource()
    overrides[tick_api.get_account_store] = lambda: store
    overrides[tick_api.get_now] = lambda: tick_now
    try:
        ts = int(time.time())
        body = b"{}"
        headers = {"X-Tick-Timestamp": str(ts), "X-Tick-Signature": sign(secret, ts, body)}
        res = client.post("/api/v1/tick", content=body, headers=headers)
        assert res.status_code == 200
        assert res.json()["status"] == "OK"
        assert tick_api._strategy_instance is not None
        assert "INFY" in tick_api._strategy_instance._earnings_signals
        sig = tick_api._strategy_instance._earnings_signals["INFY"]
        assert sig.drift_eligible is True
        assert sig.eps_surprise_pct == 9.0
    finally:
        tick_api._strategy_instance = prev_strat
        overrides.clear()
