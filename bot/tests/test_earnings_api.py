"""Tests for corporate earnings calendar and announcement detection API endpoints (WP-50)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.earnings.models import EarningsEvent, EarningsStatus
from app.earnings.store import seed_default_earnings, upsert_earnings_event
from app.market_clock import IST
from app.models import NewsItem
from app.paper.account import PaperAccount
from app.paper.common import Horizon, Side
from app.risk import MarketRiskState, PortfolioRiskContext, RiskEngine
from app.risk.models import RiskRejection
from app.strategy.base import SignalCandidate


def test_get_earnings_calendar(client, session):
    # Initial call auto-seeds default calendar
    resp = client.get("/api/v1/earnings/calendar")
    assert resp.status_code == 200
    events = resp.json()
    assert len(events) == 13

    # Validate structure against OpenAPI EarningsEvent schema
    sample = events[0]
    required_keys = [
        "id",
        "symbol",
        "company_name",
        "announcement_date",
        "fiscal_quarter",
        "status",
        "blackout_active",
    ]
    for k in required_keys:
        assert k in sample, f"Missing required OpenAPI key: {k}"

    # Filter by symbol
    resp_rel = client.get("/api/v1/earnings/calendar?symbol=RELIANCE")
    assert resp_rel.status_code == 200
    rel_events = resp_rel.json()
    assert len(rel_events) == 1
    assert rel_events[0]["symbol"] == "RELIANCE"


def test_get_earnings_blackouts(client, session):
    # Ensure seed is loaded
    seed_default_earnings(session)
    session.commit()

    resp = client.get("/api/v1/earnings/blackouts")
    assert resp.status_code == 200
    blackouts = resp.json()
    # Every returned item must have blackout_active == True
    for item in blackouts:
        assert item["blackout_active"] is True
        assert item["status"] == "BLACKOUT_ACTIVE"


def test_detect_earnings_announcements_api(client, session, admin):
    now = datetime(2026, 11, 21, 10, 0, 0, tzinfo=UTC)

    # Insert announcement news item
    news_item = NewsItem(
        id="ann_tcs_bm_01",
        title="TCS Board Meeting scheduled on 2026-11-28 to consider Q3 financial results",
        summary=(
            "Tata Consultancy Services Ltd intimates meeting on "
            "November 28, 2026 for quarterly results."
        ),
        source="NSE",
        published_at=now,
        fetched_at=now,
        primary_ticker="TCS",
        tickers=["TCS"],
        is_relevant=True,
        is_duplicate=False,
        category="EXCHANGE",
    )
    session.add(news_item)
    session.commit()

    resp = client.post("/api/v1/earnings/detect?limit=10", headers=admin)
    assert resp.status_code == 200
    data = resp.json()
    assert data["detected_count"] >= 1

    detected = next(e for e in data["events"] if e["symbol"] == "TCS")
    assert detected["fiscal_quarter"] == "Q3 FY27"
    assert detected["announcement_date"] == "2026-11-28"

    # Verify detected event was committed to database
    from sqlalchemy import select

    from app.models import EarningsEvent as EarningsEventModel
    db_row = session.execute(
        select(EarningsEventModel).where(EarningsEventModel.symbol == "TCS")
    ).scalar_one_or_none()
    assert db_row is not None
    assert db_row.fiscal_quarter == "Q3 FY27"
    assert db_row.announcement_date.isoformat() == "2026-11-28"


def test_risk_metrics_reflects_earnings_blackout(client, session):
    now = datetime.now(IST)
    today_d = now.date()

    # Insert an event with announcement today (T-0) -> active blackout
    ev = EarningsEvent(
        id="earn_test_active",
        symbol="BAJAJFINSV",
        company_name="Bajaj Finserv Ltd",
        announcement_date=today_d,
        fiscal_quarter="Q3 FY27",
        status=EarningsStatus.UPCOMING.value,
    )
    upsert_earnings_event(session, ev)
    session.commit()

    resp = client.get("/api/v1/risk/metrics?profile_id=default")
    assert resp.status_code == 200
    data = resp.json()

    rc09_check = next(c for c in data["gates"] if c["id"] == "RC-09")
    assert rc09_check["status"] == "WARNING"
    assert "in Blackout" in rc09_check["current"]
    assert "BAJAJFINSV" in rc09_check["current"]


def test_risk_engine_rc09_blackout_rejection():
    """Verify Gate RC-09 in RiskEngine blocks candidate trades on a blackout symbol."""
    now = datetime(2026, 11, 21, 10, 0, 0, tzinfo=IST)
    today_d = now.date()
    tomorrow_d = today_d + timedelta(days=1)

    market_state = MarketRiskState(
        now=now,
        quote_timestamps={"RELIANCE": now},
        latest_prices={"RELIANCE": Decimal("2900.00")},
        earnings_calendar={"RELIANCE": tomorrow_d},  # RELIANCE results tomorrow (T-1)
    )

    acct = PaperAccount(profile_id="default", starting_capital_paise=10_000_000)
    portfolio = PortfolioRiskContext.from_account(acct)
    engine = RiskEngine()

    candidate = SignalCandidate(
        symbol="RELIANCE",
        side=Side.BUY,
        horizon=Horizon.INTRADAY,
        strategy="trend_breakout",
        confidence=0.85,
        target=Decimal("2950.00"),
        stop_loss=Decimal("2850.00"),
    )

    result = engine.assess(candidate, portfolio, market_state=market_state)
    assert isinstance(result, RiskRejection)
    assert result.failed_gate == "RC-09"
    assert any("T-1 blackout" in r for r in result.reasons)

