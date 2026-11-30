"""Tests for FastAPI Backtest endpoints and BacktestRun Postgres persistence (WP-80)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.market_clock import IST, is_trading_day
from app.models import Candle5m


def _seed_candles_5m_for_breakout(session_factory: sessionmaker, sim_date: date) -> None:
    """Seed >= 115 warmup candles_5m + breakout day candles_5m into SQLite DB."""
    warmup_dates: list[date] = []
    probe = sim_date - timedelta(days=1)
    while len(warmup_dates) < 2:
        if is_trading_day(probe):
            warmup_dates.append(probe)
        probe -= timedelta(days=1)
    warmup_dates.sort()

    rows: list[Candle5m] = []
    for idx_d, d in enumerate(warmup_dates):
        start = datetime.combine(d, time(9, 15), tzinfo=IST)
        for i in range(75):
            if idx_d == 1 and i >= 55:
                px = Decimal("2005.00") + Decimal(i - 55) * Decimal("0.50")
            else:
                px = Decimal("2000.00") + Decimal(i % 20) * Decimal("0.50")
            rows.append(
                Candle5m(
                    symbol="RELIANCE",
                    ts=start + timedelta(minutes=5 * i),
                    open=px,
                    high=px + Decimal("1.50"),
                    low=px - Decimal("1.00"),
                    close=px + Decimal("0.50"),
                    volume=10000,
                )
            )

    s_open = datetime.combine(sim_date, time(9, 15), tzinfo=IST)
    for slot in range(75):
        slot_ts = s_open + timedelta(minutes=5 * slot)
        if slot < 7:
            o, h, lo, c, v = (
                Decimal("2010.00"),
                Decimal("2014.00"),
                Decimal("2008.00"),
                Decimal("2012.00"),
                10000,
            )
        elif slot == 7:
            o, h, lo, c, v = (
                Decimal("2013.00"),
                Decimal("2035.00"),
                Decimal("2012.00"),
                Decimal("2034.00"),
                30000,
            )
        elif slot < 12:
            o, h, lo, c, v = (
                Decimal("2033.00"),
                Decimal("2125.00"),
                Decimal("2030.00"),
                Decimal("2040.00"),
                12000,
            )
        else:
            o, h, lo, c, v = (
                Decimal("2040.00"),
                Decimal("2042.00"),
                Decimal("2038.00"),
                Decimal("2040.00"),
                8000,
            )
        rows.append(
            Candle5m(symbol="RELIANCE", ts=slot_ts, open=o, high=h, low=lo, close=c, volume=v)
        )

    with session_factory() as s:
        s.add_all(rows)
        s.commit()


def test_backtest_api_list_empty_and_404(client: TestClient) -> None:
    res = client.get("/api/v1/backtest/runs")
    assert res.status_code == 200
    assert res.json() == []

    missing = client.get("/api/v1/backtest/runs/does_not_exist")
    assert missing.status_code == 404


def test_backtest_api_post_requires_admin_and_enforces_window_cap(
    client: TestClient, admin: dict[str, str]
) -> None:
    unauth = client.post(
        "/api/v1/backtest/runs",
        json={
            "name": "Unauthorized Run",
            "strategy": "trend_breakout",
            "date_from": "2026-02-20",
            "date_to": "2026-02-20",
        },
    )
    assert unauth.status_code == 401

    bad_dates = client.post(
        "/api/v1/backtest/runs",
        headers=admin,
        json={
            "name": "Reversed Dates",
            "strategy": "trend_breakout",
            "date_from": "2026-02-25",
            "date_to": "2026-02-20",
        },
    )
    assert bad_dates.status_code == 400

    too_wide = client.post(
        "/api/v1/backtest/runs",
        headers=admin,
        json={
            "name": "Too Long Sync Run",
            "strategy": "trend_breakout",
            "date_from": "2025-01-01",
            "date_to": "2025-12-31",
        },
    )
    assert too_wide.status_code == 400
    assert "60 days" in too_wide.json()["detail"]

    empty_db = client.post(
        "/api/v1/backtest/runs",
        headers=admin,
        json={
            "name": "No Data Window",
            "strategy": "trend_breakout",
            "date_from": "2026-02-20",
            "date_to": "2026-02-20",
        },
    )
    assert empty_db.status_code == 422


def test_backtest_api_post_runs_persists_and_returns_detail(
    client: TestClient, session_factory: sessionmaker, admin: dict[str, str]
) -> None:
    sim_date = date(2026, 2, 20)
    _seed_candles_5m_for_breakout(session_factory, sim_date)

    post_res = client.post(
        "/api/v1/backtest/runs",
        headers=admin,
        json={
            "name": "API DB Breakout Replay",
            "strategy": "trend_breakout",
            "date_from": sim_date.isoformat(),
            "date_to": sim_date.isoformat(),
            "slippage_bps": 5,
            "use_news_filter": True,
            "symbols": ["RELIANCE"],
        },
    )
    assert post_res.status_code == 201, post_res.text
    created = post_res.json()
    assert created["name"] == "API DB Breakout Replay"
    assert created["total_trades"] >= 1
    run_id = created["id"]

    runs_res = client.get("/api/v1/backtest/runs")
    assert runs_res.status_code == 200
    runs = runs_res.json()
    assert len(runs) == 1
    assert runs[0]["id"] == run_id

    detail_res = client.get(f"/api/v1/backtest/runs/{run_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["id"] == run_id
    assert len(detail["equity_curve"]) == 1
    assert len(detail["trade_log"]) == created["total_trades"]
    assert len(detail["monte_carlo_bands"]) >= 1
