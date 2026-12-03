"""Tests for /api/v1/news and /api/v1/news/fetch API endpoints."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import NewsItem, NewsScore
from app.news.pipeline import NewsIngestionPipeline


def test_get_news_empty(client):
    resp = client.get("/api/v1/news")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_news_returns_openapi_schema(client, session):
    now = datetime(2026, 11, 18, 14, 0, 0, tzinfo=UTC)

    # Insert an unscored item (WP-41 defaults)
    item1 = NewsItem(
        id="news_api_1",
        title="Reliance Industries expands green hydrogen capacity",
        source="Reuters",
        published_at=now - timedelta(hours=1),
        fetched_at=now,
        primary_ticker="RELIANCE",
        tickers=["RELIANCE"],
        is_relevant=True,
        is_duplicate=False,
        category="BUSINESS_NEWS",
    )

    # Insert a scored item (simulating WP-42 score presence)
    item2 = NewsItem(
        id="news_api_2",
        title="Infosys wins $450M transformation mandate",
        source="NSE",
        published_at=now - timedelta(minutes=30),
        fetched_at=now,
        primary_ticker="INFY",
        tickers=["INFY"],
        is_relevant=True,
        is_duplicate=False,
        category="EXCHANGE",
    )
    score2 = NewsScore(
        id="score_2",
        news_id="news_api_2",
        ticker="INFY",
        sentiment_score=Decimal("0.84"),
        sentiment_label="BULLISH",
        materiality="HIGH",
        event_type="CONTRACT_WIN",
        horizon="INTRADAY",
        confidence=Decimal("0.90"),
        rationale="Multi-year Tier-1 cloud transformation contract.",
    )

    # Insert a duplicate item (should be filtered out)
    item_dup = NewsItem(
        id="news_api_dup",
        title="Duplicate headline already reported",
        source="Other",
        published_at=now - timedelta(minutes=25),
        fetched_at=now,
        tickers=["INFY"],
        is_relevant=True,
        is_duplicate=True,
        duplicate_of_id="news_api_2",
    )

    session.add_all([item1, item2, score2, item_dup])
    session.commit()

    resp = client.get("/api/v1/news")
    assert resp.status_code == 200
    data = resp.json()

    # Duplicate must be filtered out
    assert len(data) == 2

    # Most recent first
    first = data[0]
    assert first["id"] == "news_api_2"
    assert first["headline"] == "Infosys wins $450M transformation mandate"
    assert first["ticker"] == "INFY"
    assert first["sentiment_score"] == 0.84
    assert first["sentiment_label"] == "BULLISH"
    assert first["materiality"] == "HIGH"
    assert first["event_type"] == "CONTRACT_WIN"
    assert "2026-11-18" in first["timestamp"]

    second = data[1]
    assert second["id"] == "news_api_1"
    assert second["headline"] == "Reliance Industries expands green hydrogen capacity"
    assert second["ticker"] == "RELIANCE"
    assert second["sentiment_score"] == 0.0
    assert second["sentiment_label"] == "NEUTRAL"
    assert second["materiality"] == "LOW"


def test_get_news_filters_by_ticker(client, session):
    now = datetime(2026, 11, 18, 14, 0, 0, tzinfo=UTC)
    item_rel = NewsItem(
        id="n_rel",
        title="Reliance retail reaches 18,000 stores",
        source="Bloomberg",
        published_at=now - timedelta(hours=2),
        fetched_at=now,
        primary_ticker="RELIANCE",
        tickers=["RELIANCE"],
        is_relevant=True,
        is_duplicate=False,
    )
    item_tcs = NewsItem(
        id="n_tcs",
        title="TCS announces enterprise AI deployment",
        source="Bloomberg",
        published_at=now - timedelta(hours=1),
        fetched_at=now,
        primary_ticker="TCS",
        tickers=["TCS"],
        is_relevant=True,
        is_duplicate=False,
    )
    item_multi = NewsItem(
        id="n_multi",
        title="Reliance and Infosys announce strategic cloud infrastructure collaboration",
        source="Bloomberg",
        published_at=now - timedelta(minutes=30),
        fetched_at=now,
        primary_ticker="RELIANCE",
        tickers=["RELIANCE", "INFY"],
        is_relevant=True,
        is_duplicate=False,
    )
    session.add_all([item_rel, item_tcs, item_multi])
    session.commit()

    resp = client.get("/api/v1/news?ticker=RELIANCE")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 2
    assert all(i["ticker"] == "RELIANCE" for i in items)

    # Querying by secondary linked ticker must also return the collaboration article
    resp_infy = client.get("/api/v1/news?ticker=INFY")
    assert resp_infy.status_code == 200
    infy_items = resp_infy.json()
    assert len(infy_items) == 1
    assert infy_items[0]["id"] == "n_multi"
    assert infy_items[0]["ticker"] == "INFY"


def test_get_news_limit_and_since(client, session):
    now = datetime(2026, 11, 18, 14, 0, 0, tzinfo=UTC)
    for i in range(5):
        session.add(
            NewsItem(
                id=f"item_{i}",
                title=f"Market dispatch {i}",
                source="NSE",
                published_at=now - timedelta(minutes=i * 10),
                fetched_at=now,
                tickers=["NIFTY50"],
                is_relevant=True,
                is_duplicate=False,
            )
        )
    session.commit()

    resp = client.get("/api/v1/news?limit=2")
    assert resp.status_code == 200
    assert len(resp.json()) == 2

    since_str = (now - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp_since = client.get(f"/api/v1/news?since={since_str}")
    assert resp_since.status_code == 200
    # Items at 0m and 10m ago match
    assert len(resp_since.json()) == 2


def test_post_news_fetch(client, monkeypatch, admin):
    from app.news.models import NewsPipelineStats

    def fake_run(self, session, sources=None, pre_fetched_items=None, fetched_at=None):
        return NewsPipelineStats(
            fetched_count=5,
            normalized_count=5,
            linked_count=3,
            relevant_count=3,
            duplicate_count=1,
            persisted_count=4,
            errors=[],
        )

    monkeypatch.setattr(NewsIngestionPipeline, "run", fake_run)

    resp = client.post("/api/v1/news/fetch", headers=admin)
    assert resp.status_code == 200
    body = resp.json()
    assert body["fetched_count"] == 5
    assert body["persisted_count"] == 4

