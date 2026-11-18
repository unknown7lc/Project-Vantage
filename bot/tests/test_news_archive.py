"""Tests for news archival: Parquet export, sha256 checksums, and DB retention pruning."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, NewsItem, NewsScore
from app.news.archive import (
    export_news_to_parquet,
    load_news_parquet,
    prune_old_news,
)


def make_test_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_export_news_to_parquet_and_manifest(tmp_path):
    session = make_test_db()
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=UTC)

    # Insert sample items
    item1 = NewsItem(
        id="news_arch_1",
        title="Reliance launches new solar giga-factory",
        summary="Renewable energy push in Gujarat",
        content="Full article details",
        url="https://example.com/rel-solar",
        url_hash="hash_solar_1",
        source="Economic Times",
        published_at=now - timedelta(days=5),
        fetched_at=now - timedelta(days=5),
        primary_ticker="RELIANCE",
        tickers=["RELIANCE"],
        is_relevant=True,
        is_duplicate=False,
        duplicate_of_id=None,
        category="BUSINESS_NEWS",
    )
    item2 = NewsItem(
        id="news_arch_2",
        title="TCS announces Q2 dividend of Rs 10 per share",
        summary="Interim dividend payout",
        content=None,
        url="https://example.com/tcs-div",
        url_hash="hash_tcs_2",
        source="NSE",
        published_at=now - timedelta(days=2),
        fetched_at=now - timedelta(days=2),
        primary_ticker="TCS",
        tickers=["TCS"],
        is_relevant=True,
        is_duplicate=False,
        duplicate_of_id=None,
        category="EXCHANGE",
    )
    session.add_all([item1, item2])
    session.commit()

    archive_dir = tmp_path / "news_parquet"
    parquet_path = export_news_to_parquet(session, archive_dir=archive_dir)
    assert parquet_path is not None
    assert parquet_path.exists()

    # Verify manifest.json
    manifest_path = archive_dir / "news_manifest.json"
    assert manifest_path.exists()
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    assert manifest["total_records"] == 2
    assert len(manifest["files"]) == 1
    assert manifest["files"][0]["records"] == 2
    assert "sha256" in manifest["files"][0]

    # Verify round-trip load
    loaded = load_news_parquet(parquet_path)
    assert len(loaded) == 2
    assert loaded[0]["id"] == "news_arch_1"
    assert loaded[0]["primary_ticker"] == "RELIANCE"
    assert loaded[0]["tickers"] == ["RELIANCE"]
    assert loaded[1]["id"] == "news_arch_2"
    assert loaded[1]["source"] == "NSE"


def test_export_news_with_date_filter_and_db_removal(tmp_path):
    session = make_test_db()
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=UTC)

    old_item = NewsItem(
        id="news_old",
        title="Old article from 70 days ago",
        source="Reuters",
        published_at=now - timedelta(days=70),
        fetched_at=now - timedelta(days=70),
        tickers=[],
        is_relevant=False,
        is_duplicate=False,
        category="BUSINESS_NEWS",
    )
    new_item = NewsItem(
        id="news_recent",
        title="Recent article from 2 days ago",
        source="Reuters",
        published_at=now - timedelta(days=2),
        fetched_at=now - timedelta(days=2),
        tickers=["INFY"],
        is_relevant=True,
        is_duplicate=False,
        category="BUSINESS_NEWS",
    )
    session.add_all([old_item, new_item])
    session.commit()

    cutoff = now - timedelta(days=60)
    archive_dir = tmp_path / "prune_test"
    exported_path = export_news_to_parquet(
        session,
        archive_dir=archive_dir,
        before_date=cutoff,
        remove_from_db=True,
    )
    assert exported_path is not None

    # Database must now contain only the recent item
    remaining = session.scalars(select(NewsItem)).all()
    assert len(remaining) == 1
    assert remaining[0].id == "news_recent"


def test_prune_old_news():
    session = make_test_db()
    now = datetime.now(UTC)

    item1 = NewsItem(
        id="n1",
        title="Article 90 days old",
        source="NSE",
        published_at=now - timedelta(days=90),
        fetched_at=now - timedelta(days=90),
        tickers=[],
        is_relevant=True,
        category="BUSINESS_NEWS",
    )
    item2 = NewsItem(
        id="n2",
        title="Article 10 days old",
        source="NSE",
        published_at=now - timedelta(days=10),
        fetched_at=now - timedelta(days=10),
        tickers=[],
        is_relevant=True,
        category="BUSINESS_NEWS",
    )
    session.add_all([item1, item2])
    session.commit()

    deleted = prune_old_news(session, retention_days=60)
    assert deleted == 1

    remaining = session.scalars(select(NewsItem)).all()
    assert len(remaining) == 1
    assert remaining[0].id == "n2"


def test_prune_old_news_preserves_news_scores():
    session = make_test_db()
    now = datetime.now(UTC)

    # News item from 80 days ago
    old_item = NewsItem(
        id="news_to_prune",
        title="Historical Q1 result",
        source="Reuters",
        published_at=now - timedelta(days=80),
        fetched_at=now - timedelta(days=80),
        tickers=["RELIANCE"],
        is_relevant=True,
    )
    # Scored record referencing this news item
    score = NewsScore(
        id="score_permanent",
        news_id="news_to_prune",
        ticker="RELIANCE",
        sentiment_score=0.75,
        sentiment_label="BULLISH",
        materiality="HIGH",
        event_type="EARNINGS",
        horizon="INTRADAY",
        confidence=0.9,
        rationale="Strong refinery margin beat.",
    )
    session.add_all([old_item, score])
    session.commit()

    # Prune news older than 60 days
    pruned = prune_old_news(session, retention_days=60)
    assert pruned == 1

    # Raw news item must be pruned
    assert session.scalar(select(NewsItem).where(NewsItem.id == "news_to_prune")) is None

    # Score must be preserved forever per Master Plan retention specs
    preserved_score = session.scalar(select(NewsScore).where(NewsScore.id == "score_permanent"))
    assert preserved_score is not None
    assert preserved_score.news_id == "news_to_prune"
    assert preserved_score.ticker == "RELIANCE"


def test_production_app_imports_without_pyarrow(monkeypatch):
    """Guarantees the production FastAPI container starts without dev dependency pyarrow."""
    import importlib
    import sys

    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    monkeypatch.delitem(sys.modules, "app.api", raising=False)
    monkeypatch.delitem(sys.modules, "app.main", raising=False)

    main_mod = importlib.import_module("app.main")
    assert main_mod.app is not None

