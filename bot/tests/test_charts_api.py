"""Tests for GET /api/v1/charts/candles and app.charts_service."""

from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest

from app.charts_service import clear_intraday_cache, get_chart_candles_data
from app.market_clock import IST
from app.models import Candle5m
from app.paper.fills import Bar
from app.upstox_bars import BarSourceError


@pytest.fixture(autouse=True)
def _reset_chart_cache():
    clear_intraday_cache()
    yield
    clear_intraday_cache()


def _seed_5m_session(
    session,
    symbol: str,
    day: datetime,
    bars_count: int = 6,
    base_price: Decimal = Decimal("2900.00"),
) -> None:
    start = datetime.combine(day.date(), time(9, 15), tzinfo=IST)
    for i in range(bars_count):
        ts = start + timedelta(minutes=5 * i)
        op = base_price + Decimal(i)
        session.add(
            Candle5m(
                symbol=symbol,
                ts=ts,
                open=op,
                high=op + Decimal("3.00"),
                low=op - Decimal("2.00"),
                close=op + Decimal("1.50"),
                volume=1000 + i * 100,
            )
        )


def test_chart_candles_unknown_symbol_returns_404(client):
    res = client.get("/api/v1/charts/candles?symbol=INVALID_TICKER&timeframe=5m")
    assert res.status_code == 404


def test_chart_candles_invalid_timeframe_returns_422(client):
    res = client.get("/api/v1/charts/candles?symbol=RELIANCE&timeframe=4h")
    assert res.status_code == 422


def test_chart_candles_db_5m_15m_and_1d_aggregation(client, session):
    day1 = datetime(2026, 11, 18, 9, 15, tzinfo=IST)
    day2 = datetime(2026, 11, 19, 9, 15, tzinfo=IST)
    _seed_5m_session(session, "RELIANCE", day1, bars_count=6, base_price=Decimal("2900.00"))
    _seed_5m_session(session, "RELIANCE", day2, bars_count=3, base_price=Decimal("2950.00"))
    session.commit()

    res_5m = client.get("/api/v1/charts/candles?symbol=RELIANCE&timeframe=5m")
    assert res_5m.status_code == 200
    d5 = res_5m.json()
    assert d5["symbol"] == "RELIANCE"
    assert d5["timeframe"] == "5m"
    assert d5["source"] == "db_candles_5m"
    assert len(d5["candles"]) == 9
    assert d5["ltp"] == "2953.50"
    assert d5["day_high"] == "2955.00"
    assert d5["day_low"] == "2948.00"
    assert d5["day_volume"] == 1000 + 1100 + 1200
    assert d5["indicators"]["warmed_up"] is False

    res_15m = client.get("/api/v1/charts/candles?symbol=RELIANCE&timeframe=15m")
    assert res_15m.status_code == 200
    d15 = res_15m.json()
    assert len(d15["candles"]) == 3
    first_15m = d15["candles"][0]
    assert first_15m["open"] == "2900.00"
    assert first_15m["high"] == "2905.00"
    assert first_15m["low"] == "2898.00"
    assert first_15m["close"] == "2903.50"
    assert first_15m["volume"] == 1000 + 1100 + 1200

    res_1d = client.get("/api/v1/charts/candles?symbol=RELIANCE&timeframe=1D")
    assert res_1d.status_code == 200
    d1d = res_1d.json()
    assert len(d1d["candles"]) == 2
    assert d1d["candles"][0]["open"] == "2900.00"
    assert d1d["candles"][0]["close"] == "2906.50"
    assert d1d["candles"][1]["open"] == "2950.00"
    assert d1d["candles"][1]["close"] == "2953.50"


def test_chart_candles_live_intraday_merge_and_60s_cache(session):
    day1 = datetime(2026, 11, 18, 9, 15, tzinfo=IST)
    _seed_5m_session(session, "INFY", day1, bars_count=3, base_price=Decimal("1800.00"))
    session.commit()

    calls = 0

    def fake_fetcher(symbol: str, token: str, now_dt: datetime) -> list[Bar]:
        nonlocal calls
        calls += 1
        assert symbol == "INFY"
        assert token == "tok"
        base = datetime(2026, 11, 19, 9, 15, tzinfo=IST)
        # 5 complete bars + 1 partial bar at 09:20
        return [
            Bar(
                ts=base + timedelta(minutes=i),
                open=Decimal("1850.00") + Decimal(i),
                high=Decimal("1852.00") + Decimal(i),
                low=Decimal("1849.00") + Decimal(i),
                close=Decimal("1851.00") + Decimal(i),
                volume=500,
            )
            for i in range(6)
        ]

    now_market = datetime(2026, 11, 19, 9, 22, tzinfo=IST)
    t_clock = [100.0]

    res1 = get_chart_candles_data(
        session,
        "INFY",
        timeframe="1m",
        limit=200,
        upstox_token="tok",
        now=now_market,
        intraday_fetcher=fake_fetcher,
        monotonic_fn=lambda: t_clock[0],
    )
    assert calls == 1
    assert res1.source == "live_intraday+db"
    assert len(res1.candles) == 6
    assert res1.ltp == "1856.00"
    assert res1.day_volume == 3000

    # Within 60s TTL, second call uses cache (no duplicate upstream fetch)
    t_clock[0] = 140.0
    res2 = get_chart_candles_data(
        session,
        "INFY",
        timeframe="5m",
        limit=200,
        upstox_token="tok",
        now=now_market,
        intraday_fetcher=fake_fetcher,
        monotonic_fn=lambda: t_clock[0],
    )
    assert calls == 1
    # 3 DB bars + 2 today 5m buckets (09:15 complete, 09:20 trailing partial)
    assert len(res2.candles) == 5
    assert res2.candles[-1].open == "1855.00"
    assert res2.candles[-1].close == "1856.00"


def test_chart_candles_falls_back_to_db_on_upstox_error(session):
    day1 = datetime(2026, 11, 18, 9, 15, tzinfo=IST)
    _seed_5m_session(session, "TCS", day1, bars_count=4, base_price=Decimal("4100.00"))
    session.commit()

    def broken_fetcher(symbol: str, token: str, now_dt: datetime) -> list[Bar]:
        raise BarSourceError("upstream timeout")

    res = get_chart_candles_data(
        session,
        "TCS",
        timeframe="5m",
        limit=200,
        upstox_token="tok",
        now=datetime(2026, 11, 19, 10, 0, tzinfo=IST),
        intraday_fetcher=broken_fetcher,
    )
    assert res.source == "db_candles_5m"
    assert len(res.candles) == 4
    assert res.ltp == "4104.50"


def test_chart_candles_indicators_after_warmup(session):
    day1 = datetime(2026, 11, 17, 9, 15, tzinfo=IST)
    day2 = datetime(2026, 11, 18, 9, 15, tzinfo=IST)
    _seed_5m_session(session, "HDFCBANK", day1, bars_count=60, base_price=Decimal("1650.00"))
    _seed_5m_session(session, "HDFCBANK", day2, bars_count=60, base_price=Decimal("1710.00"))
    session.commit()

    res = get_chart_candles_data(
        session,
        "HDFCBANK",
        timeframe="5m",
        limit=200,
        now=datetime(2026, 11, 18, 16, 10, tzinfo=IST),
    )
    assert res.indicators.warmed_up is True
    assert res.indicators.ema_fast is not None
    assert res.indicators.ema_slow is not None
    assert res.indicators.rsi_14 is not None
    assert res.indicators.atr_14 is not None
    assert res.indicators.vwap is not None
    assert res.indicators.volume_avg is not None
    assert res.indicators.trend == "BULLISH"
