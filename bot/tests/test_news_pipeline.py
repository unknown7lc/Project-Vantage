"""Tests for NewsIngestionPipeline end-to-end execution, idempotency, and cross-run dedupe."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, NewsItem
from app.news.models import RawNewsItem
from app.news.pipeline import NewsIngestionPipeline


def make_test_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_pipeline_end_to_end_ingestion():
    session = make_test_db()
    pipeline = NewsIngestionPipeline()
    fetched_at = datetime(2026, 11, 18, 14, 0, 0, tzinfo=UTC)

    raw_items = [
        RawNewsItem(
            source="Economic Times",
            title="Reliance Industries reports record revenue from retail and digital services",
            url="https://economictimes.com/reliance-q2-record",
            published_at=datetime(2026, 11, 18, 12, 0, 0, tzinfo=UTC),
            summary="RIL revenue expanded across all operational divisions.",
            category="BUSINESS_NEWS",
        ),
        RawNewsItem(
            source="NSE",
            title="TCS signs $450M multi-year digital transformation mandate",
            url="https://nseindia.com/corporate/tcs-contract",
            published_at=datetime(2026, 11, 18, 12, 15, 0, tzinfo=UTC),
            summary="Tata Consultancy Services bags global banking contract.",
            category="EXCHANGE",
        ),
        RawNewsItem(
            source="LiveMint",
            title="Weekend leisure and dining: five best pasta restaurants in Mumbai",
            url="https://livemint.com/lifestyle/pasta-mumbai",
            published_at=datetime(2026, 11, 18, 12, 30, 0, tzinfo=UTC),
            summary="City dining guide",
            category="BUSINESS_NEWS",
        ),
    ]

    stats = pipeline.run(session, pre_fetched_items=raw_items, fetched_at=fetched_at)
    assert stats.fetched_count == 3
    assert stats.normalized_count == 3
    assert stats.linked_count == 2
    assert stats.relevant_count == 2
    assert stats.duplicate_count == 0
    assert stats.persisted_count == 3

    # Check database persistence
    rows = session.scalars(select(NewsItem).order_by(NewsItem.published_at.asc())).all()
    assert len(rows) == 3

    r1 = rows[0]
    assert r1.primary_ticker == "RELIANCE"
    assert "RELIANCE" in r1.tickers
    assert r1.is_relevant is True
    assert r1.is_duplicate is False
    assert r1.fetched_at.replace(tzinfo=UTC) == fetched_at

    r2 = rows[1]
    assert r2.primary_ticker == "TCS"
    assert "TCS" in r2.tickers
    assert r2.is_relevant is True

    r3 = rows[2]
    assert r3.primary_ticker is None
    assert r3.is_relevant is False


def test_pipeline_idempotency_on_repeated_runs():
    session = make_test_db()
    pipeline = NewsIngestionPipeline()

    raw_items = [
        RawNewsItem(
            source="Moneycontrol",
            title="Infosys announces strategic cloud AI alliance",
            url="https://moneycontrol.com/infy-cloud-ai",
            published_at=datetime(2026, 11, 18, 13, 0, 0, tzinfo=UTC),
            summary="Strategic alliance details",
        ),
    ]

    # Run 1
    stats1 = pipeline.run(session, pre_fetched_items=raw_items)
    assert stats1.persisted_count == 1

    # Run 2 with identical item
    stats2 = pipeline.run(session, pre_fetched_items=raw_items)
    # The duplicate url_hash prevents re-insertion in persist_processed_items
    assert stats2.persisted_count == 0

    all_rows = session.scalars(select(NewsItem)).all()
    assert len(all_rows) == 1


def test_pipeline_cross_run_deduplication():
    session = make_test_db()
    pipeline = NewsIngestionPipeline()

    now = datetime(2026, 11, 18, 13, 0, 0, tzinfo=UTC)

    # First outlet publishes
    item1 = [
        RawNewsItem(
            source="Reuters",
            title="Reliance Industries Q2 net profit jumps 15% to Rs 19,000 crore",
            url="https://reuters.com/reliance-q2-net-profit-15",
            published_at=now,
            summary="Reliance reported 15% net profit jump.",
        )
    ]
    stats1 = pipeline.run(session, pre_fetched_items=item1)
    assert stats1.persisted_count == 1

    # Second outlet syndicates similar headline 30 minutes later with different URL
    item2 = [
        RawNewsItem(
            source="LiveMint",
            title="Reliance Q2 profit surges 15% to Rs 19,000 cr on retail growth",
            url="https://livemint.com/reliance-q2-profit-19000-cr",
            published_at=now + timedelta(minutes=30),
            summary="Reliance retail performance drives 15% profit surge.",
        )
    ]
    stats2 = pipeline.run(session, pre_fetched_items=item2)
    assert stats2.duplicate_count == 1
    assert stats2.persisted_count == 1

    rows = session.scalars(select(NewsItem).order_by(NewsItem.published_at.asc())).all()
    assert len(rows) == 2
    assert rows[0].is_duplicate is False
    assert rows[1].is_duplicate is True
    assert rows[1].duplicate_of_id == rows[0].id


def test_pipeline_exact_title_hash_cross_run_dedupe():
    session = make_test_db()
    pipeline = NewsIngestionPipeline()
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=UTC)

    # Item in DB with no URL (or distinct URL)
    item1 = [
        RawNewsItem(
            source="FeedA",
            title="RBI keeps repo rate unchanged at 6.5%",
            url="https://feeda.test/article1",
            published_at=now,
        )
    ]
    pipeline.run(session, pre_fetched_items=item1)

    # Subsequent run with identical title from different source
    item2 = [
        RawNewsItem(
            source="FeedB",
            title="RBI keeps repo rate unchanged at 6.5%",
            url="https://feedb.test/article2",
            published_at=now + timedelta(hours=1),
        )
    ]
    stats2 = pipeline.run(session, pre_fetched_items=item2)
    assert stats2.duplicate_count == 1
    assert stats2.persisted_count == 1

    rows = session.scalars(select(NewsItem).order_by(NewsItem.published_at.asc())).all()
    assert len(rows) == 2
    assert rows[1].is_duplicate is True
    assert rows[1].duplicate_of_id == rows[0].id


def test_pipeline_in_batch_duplicate_url_handling():
    session = make_test_db()
    pipeline = NewsIngestionPipeline()
    now = datetime(2026, 11, 18, 12, 0, 0, tzinfo=UTC)

    # Two items in the same batch with the exact same URL
    items = [
        RawNewsItem(
            source="FeedA",
            title="TCS announces large banking deal",
            url="https://deal.test/contract1",
            published_at=now,
        ),
        RawNewsItem(
            source="FeedA_Mirror",
            title="TCS announces large banking deal mirror",
            url="https://deal.test/contract1",
            published_at=now + timedelta(minutes=5),
        ),
    ]
    stats = pipeline.run(session, pre_fetched_items=items)
    # The duplicate url_hash in batch must be prevented from duplicate insertion
    assert stats.persisted_count == 1
    db_items = session.scalars(select(NewsItem)).all()
    assert len(db_items) == 1
