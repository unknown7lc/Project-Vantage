from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from app.market_clock import IST
from app.models import Candle5m, Order, PaperAccountState, Position, Trade
from app.paper.account import PaperAccount


def test_portfolio_summary_default(client):
    res = client.get("/api/v1/portfolio/summary?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert data["initial_capital_paise"] == 10000000
    assert data["currency"] == "INR"
    assert data["open_positions_count"] == 0
    assert data["peak_equity_paise"] == 10000000


def test_portfolio_summary_not_found(client):
    res = client.get("/api/v1/portfolio/summary?profile_id=nonexistent")
    assert res.status_code == 404


def test_portfolio_summary_with_state(client, session):
    acct = PaperAccount(
        profile_id="default",
        starting_capital_paise=10000000,
    )
    snap = acct.snapshot()
    session.add(PaperAccountState(profile_id="default", snapshot=snap))
    session.commit()

    res = client.get("/api/v1/portfolio/summary?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert data["initial_capital_paise"] == 10000000
    assert data["total_equity_paise"] == 10000000
    assert data["available_margin_paise"] == 10000000
    assert data["day_pnl_paise"] == 0
    assert data["day_pnl_pct"] == 0.0
    assert data["peak_equity_paise"] == 10000000


def test_portfolio_summary_with_wrapped_state(client, session):
    acct = PaperAccount(
        profile_id="default",
        starting_capital_paise=10000000,
    )
    wrapped = {
        "version": 1,
        "last_bar_ts": "2026-11-19T10:00:00+05:30",
        "account": acct.snapshot(),
    }
    row = session.get(PaperAccountState, "default")
    if row:
        row.snapshot = wrapped
    else:
        session.add(PaperAccountState(profile_id="default", snapshot=wrapped))
    session.commit()

    res = client.get("/api/v1/portfolio/summary?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert data["initial_capital_paise"] == 10000000
    assert data["total_equity_paise"] == 10000000


def test_positions_endpoint(client, session):
    now = datetime.now(UTC)
    session.add(
        Position(
            id="pos_def_01",
            profile_id="default",
            symbol="RELIANCE",
            side="BUY",
            quantity=10,
            entry_price=Decimal("2500.00"),
            stop_loss=Decimal("2450.00"),
            target=Decimal("2600.00"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            opened_at=now,
        )
    )
    session.commit()

    res = client.get("/api/v1/positions?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    p = data[0]
    assert p["id"] == "pos_def_01"
    assert p["symbol"] == "RELIANCE"
    assert p["side"] == "BUY"
    assert p["quantity"] == 10
    assert p["entry_price"] == "2500.00"
    assert p["current_price"] == "2500.00"
    assert p["unrealized_pnl_paise"] == 0


def test_orders_endpoint(client, session):
    now = datetime.now(UTC)
    session.add(
        Order(
            id="ord_def_01",
            profile_id="default",
            symbol="TCS",
            side="BUY",
            order_type="LIMIT",
            quantity=5,
            price=Decimal("3500.00"),
            status="FILLED",
            strategy="mean_reversion",
            horizon="INTRADAY",
            placed_at=now,
            filled_at=now,
            filled_price=Decimal("3500.00"),
        )
    )
    session.commit()

    res = client.get("/api/v1/orders?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    o = data[0]
    assert o["id"] == "ord_def_01"
    assert o["symbol"] == "TCS"
    assert o["status"] == "FILLED"
    assert o["price"] == "3500.00"
    assert o["filled_price"] == "3500.00"


def test_trades_history_endpoint(client, session):
    now = datetime.now(UTC)
    session.add(
        Trade(
            id="trd_def_01",
            profile_id="default",
            position_id="pos_def_01",
            symbol="INFY",
            side="BUY",
            quantity=15,
            entry_price=Decimal("1500.00"),
            exit_price=Decimal("1530.00"),
            realized_pnl_paise=45000,
            fees_paise=500,
            r_multiple=Decimal("2.00"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            exit_reason="TARGET_HIT",
            opened_at=now,
            closed_at=now,
        )
    )
    session.commit()

    res = client.get("/api/v1/trades/history?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    t = data[0]
    assert t["id"] == "trd_def_01"
    assert t["symbol"] == "INFY"
    assert t["entry_price"] == "1500.00"
    assert t["exit_price"] == "1530.00"
    assert t["realized_pnl_paise"] == 45000
    assert t["exit_reason"] == "TARGET_HIT"
    assert t["r_multiple"] == 2.0


def test_universe_endpoint_returns_all_50_symbols(client):
    res = client.get("/api/v1/universe")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 50

    symbols = {item["symbol"]: item for item in data}
    assert {"RELIANCE", "TMPV", "BEL", "M&M"}.issubset(symbols.keys())
    assert "TATAMOTORS" not in symbols
    assert "WIPRO" not in symbols

    for item in data:
        assert item["name"]
        assert item["sector"]
        assert item["ltp"] is None
        assert item["change_pct"] is None
        assert item["last_updated"] is None


def test_universe_endpoint_with_snapshot_and_prev_close(client, session):
    acct = PaperAccount(
        profile_id="default",
        starting_capital_paise=10000000,
    )
    snap = acct.snapshot()
    snap["last_close"] = {
        "RELIANCE": "3000.00",
        "TMPV": "800.00",
    }
    wrapped = {
        "version": 1,
        "last_bar_ts": "2026-11-19T14:30:00+05:30",
        "account": snap,
    }
    row = session.get(PaperAccountState, "default")
    if row:
        row.snapshot = wrapped
    else:
        session.add(PaperAccountState(profile_id="default", snapshot=wrapped))

    prev_ts = datetime.combine(datetime(2026, 11, 18).date(), time(15, 25), tzinfo=IST)
    same_day_ts = datetime.combine(datetime(2026, 11, 19).date(), time(9, 20), tzinfo=IST)
    session.add_all(
        [
            Candle5m(
                symbol="RELIANCE",
                ts=prev_ts,
                open=Decimal("2940.00"),
                high=Decimal("2945.00"),
                low=Decimal("2938.00"),
                close=Decimal("2941.18"),
                volume=1000,
            ),
            Candle5m(
                symbol="TCS",
                ts=prev_ts,
                open=Decimal("4090.00"),
                high=Decimal("4110.00"),
                low=Decimal("4085.00"),
                close=Decimal("4100.00"),
                volume=1000,
            ),
            # Same-day candle should be excluded from prev_close reference
            Candle5m(
                symbol="RELIANCE",
                ts=same_day_ts,
                open=Decimal("2980.00"),
                high=Decimal("2995.00"),
                low=Decimal("2975.00"),
                close=Decimal("2990.00"),
                volume=1200,
            ),
        ]
    )
    session.commit()

    res = client.get("/api/v1/universe?profile_id=default")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 50

    by_sym = {item["symbol"]: item for item in data}
    assert by_sym["RELIANCE"]["ltp"] == "3000.00"
    assert by_sym["RELIANCE"]["change_pct"] == 2.0
    assert by_sym["RELIANCE"]["last_updated"] is not None

    assert by_sym["TMPV"]["ltp"] == "800.00"
    assert by_sym["TMPV"]["change_pct"] is None

    assert by_sym["TCS"]["ltp"] == "4100.00"
    assert by_sym["TCS"]["change_pct"] is None


def test_portfolio_summary_day_pnl_vs_lifetime_pnl(client, session):
    """Ensure day_pnl_paise and day_pnl_pct evaluate only today's closed trades, not lifetime."""
    now_utc = datetime.now(UTC)
    yesterday_utc = now_utc - timedelta(days=2)

    # 1. Past trade from 2 days ago (loss of ₹15,000)
    session.add(
        Trade(
            id="tr_past_01",
            profile_id="default",
            position_id="pos_past_01",
            symbol="INFY",
            side="BUY",
            quantity=10,
            entry_price=Decimal("1500.00"),
            exit_price=Decimal("0.00"),
            realized_pnl_paise=-1500000,
            fees_paise=1000,
            r_multiple=Decimal("-1.0"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            exit_reason="STOP_LOSS",
            opened_at=yesterday_utc - timedelta(hours=1),
            closed_at=yesterday_utc,
        )
    )

    # 2. Today's closed trade (profit of ₹2,500)
    session.add(
        Trade(
            id="tr_today_01",
            profile_id="default",
            position_id="pos_today_01",
            symbol="RELIANCE",
            side="BUY",
            quantity=10,
            entry_price=Decimal("2500.00"),
            exit_price=Decimal("2750.00"),
            realized_pnl_paise=250000,
            fees_paise=2000,
            r_multiple=Decimal("2.5"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            exit_reason="TARGET_HIT",
            opened_at=now_utc - timedelta(minutes=30),
            closed_at=now_utc,
        )
    )

    # 3. Paper account state reflecting starting capital 1,00,000, cash 87,500
    # Net realized pnl across lifetime is -12,500 (-15,000 + 2,500)
    acct = PaperAccount(profile_id="default", starting_capital_paise=10000000)
    acct.cash_paise = 8750000
    acct.realized_net_pnl_paise = -1250000
    snap = acct.snapshot()
    session.add(PaperAccountState(profile_id="default", snapshot={"account": snap}))
    session.commit()

    res = client.get("/api/v1/portfolio/summary?profile_id=default")
    assert res.status_code == 200
    data = res.json()

    # Total equity is 87,500 (8750000 paise)
    assert data["total_equity_paise"] == 8750000
    # Day PnL is strictly today's trade (+₹2,500 = 250000 paise), NOT lifetime -12,500
    assert data["day_pnl_paise"] == 250000
    # SOD equity = total_equity - day_pnl = 87,500 - 2,500 = 85,000 (8500000 paise)
    # day_pct = (250,000 / 8,500,000) * 100 = 2.94%
    assert data["day_pnl_pct"] == 2.94


def test_risk_metrics_daily_realized_pnl_isolation(client, session):
    """Gate RC-05 must evaluate session PnL and pass despite lifetime drawdown."""
    now_utc = datetime.now(UTC)
    past_utc = now_utc - timedelta(days=3)

    # Past loss of ₹5,000 (5% drawdown on 1L account)
    session.add(
        Trade(
            id="tr_past_dd",
            profile_id="default",
            position_id="pos_past_dd",
            symbol="HDFCBANK",
            side="BUY",
            quantity=10,
            entry_price=Decimal("1500.00"),
            exit_price=Decimal("1000.00"),
            realized_pnl_paise=-500000,
            fees_paise=1000,
            r_multiple=Decimal("-1.0"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            exit_reason="STOP_LOSS",
            opened_at=past_utc - timedelta(hours=1),
            closed_at=past_utc,
        )
    )

    # Today's profit of ₹1,000 (+1.0%)
    session.add(
        Trade(
            id="tr_today_gain",
            profile_id="default",
            position_id="pos_today_gain",
            symbol="SBIN",
            side="BUY",
            quantity=20,
            entry_price=Decimal("800.00"),
            exit_price=Decimal("850.00"),
            realized_pnl_paise=100000,
            fees_paise=1000,
            r_multiple=Decimal("1.0"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            exit_reason="TARGET_HIT",
            opened_at=now_utc - timedelta(minutes=20),
            closed_at=now_utc,
        )
    )

    acct = PaperAccount(profile_id="default", starting_capital_paise=10000000)
    acct.cash_paise = 9600000  # 100k - 5k + 1k
    acct.realized_net_pnl_paise = -400000  # lifetime cumulative loss
    session.add(PaperAccountState(profile_id="default", snapshot={"account": acct.snapshot()}))
    session.commit()

    res = client.get("/api/v1/risk/metrics?profile_id=default")
    assert res.status_code == 200
    data = res.json()

    # RC-05 gate must PASS because today's PnL is +1,000
    gate_checks = {g["id"]: g for g in data["gates"]}
    rc05 = gate_checks["RC-05"]
    assert rc05["status"] == "PASS"
    assert "+" in rc05["current"]

