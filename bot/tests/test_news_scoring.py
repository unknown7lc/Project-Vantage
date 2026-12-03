"""Comprehensive unit and integration test suite for WP-42 News Scoring & Event Classification."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from app.llm.gateway import LLMGateway
from app.llm.prompts.news_sentiment import (
    format_batch_news_prompt,
)
from app.llm.providers.mock import MockLLMProvider
from app.llm.types import QuotaExceededError
from app.models import NewsItem, NewsScore
from app.news.eval_dataset import EVAL_NEWS_100
from app.news.models import RawNewsItem
from app.news.pipeline import NewsIngestionPipeline
from app.news.scorer import (
    NewsScorer,
    derive_sentiment_label,
    normalize_event_type,
    normalize_horizon,
    normalize_materiality,
    to_decimal_2,
)
from app.settings import Settings


@pytest.fixture
def mock_gateway() -> LLMGateway:
    """Configures an LLMGateway backed by the deterministic MockLLMProvider."""
    settings = Settings(
        llm_calls_limit=60,
        llm_cache_enabled=False,
    )
    gw = LLMGateway(settings=settings)
    mock_provider = MockLLMProvider()
    gw.register_provider(mock_provider)
    return gw


# ---------------------------------------------------------------------------
# 1. Pure Helper & Formatting Tests
# ---------------------------------------------------------------------------
def test_derive_sentiment_label():
    assert derive_sentiment_label(0.75) == "BULLISH"
    assert derive_sentiment_label(0.16) == "BULLISH"
    assert derive_sentiment_label(0.15) == "NEUTRAL"
    assert derive_sentiment_label(0.0) == "NEUTRAL"
    assert derive_sentiment_label(-0.15) == "NEUTRAL"
    assert derive_sentiment_label(-0.16) == "BEARISH"
    assert derive_sentiment_label(-0.85) == "BEARISH"
    assert derive_sentiment_label(Decimal("0.50")) == "BULLISH"
    assert derive_sentiment_label(Decimal("-0.50")) == "BEARISH"


def test_normalize_materiality():
    assert normalize_materiality("high") == "HIGH"
    assert normalize_materiality("HIGH") == "HIGH"
    assert normalize_materiality("H") == "HIGH"
    assert normalize_materiality("medium") == "MEDIUM"
    assert normalize_materiality("MED") == "MEDIUM"
    assert normalize_materiality("M") == "MEDIUM"
    assert normalize_materiality("low") == "LOW"
    assert normalize_materiality("UNKNOWN") == "LOW"


def test_normalize_horizon():
    assert normalize_horizon("swing") == "SWING"
    assert normalize_horizon("SWING") == "SWING"
    assert normalize_horizon("intraday") == "INTRADAY"
    assert normalize_horizon("INTRADAY") == "INTRADAY"
    assert normalize_horizon("daily") == "INTRADAY"


def test_normalize_event_type():
    assert normalize_event_type("earnings_upgrade") == "EARNINGS"
    assert normalize_event_type("Q2 Financial Results") == "EARNINGS"
    assert normalize_event_type("contract_win") == "CONTRACT_WIN"
    assert normalize_event_type("order mandate") == "CONTRACT_WIN"
    assert normalize_event_type("regulatory penalty") == "REGULATORY"
    assert normalize_event_type("SEBI notice") == "REGULATORY"
    assert normalize_event_type("crude oil macro") == "MACRO"
    assert normalize_event_type("analyst rating upgrade") == "ANALYST_RATING"
    assert normalize_event_type("routine_agm_voting") == "ROUTINE_AGM_VOTING"
    # Long event type should truncate to 32 chars
    long_event = "A" * 50
    assert len(normalize_event_type(long_event)) == 32


def test_to_decimal_2():
    assert to_decimal_2(0.6543) == Decimal("0.65")
    assert to_decimal_2(0.655) == Decimal("0.66")
    assert to_decimal_2(-0.728) == Decimal("-0.73")
    assert to_decimal_2(None, default="0.00") == Decimal("0.00")
    assert to_decimal_2("invalid", default="0.50") == Decimal("0.50")


def test_format_batch_news_prompt():
    items = [
        {
            "id": "news_01",
            "title": "Reliance Q2 profit surges",
            "summary": "Operating profit expands 14% on strong O2C.",
            "source": "Reuters",
            "published_at": "2026-11-20T10:00:00Z",
            "tickers": ["RELIANCE"],
        },
        {
            "id": "news_02",
            "title": "TCS bags $450M cloud deal",
            "summary": "Large deal TCV expansion in UK banking.",
            "source": "NSE",
            "tickers": ["TCS"],
        },
    ]
    prompt = format_batch_news_prompt(items)
    assert "[BATCH_NEWS_ITEMS]" in prompt
    assert "[END_BATCH_NEWS_ITEMS]" in prompt
    assert "Item 1 [ID: news_01]" in prompt
    assert "Candidate Tickers: RELIANCE" in prompt
    assert "Item 2 [ID: news_02]" in prompt
    assert "Candidate Tickers: TCS" in prompt


# ---------------------------------------------------------------------------
# 2. NewsScorer Service Tests
# ---------------------------------------------------------------------------
def test_score_batch_creates_valid_news_scores(session, mock_gateway):
    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)

    raw_items = [
        {
            "id": "item_101",
            "title": "Tata Steel secures green steel supply contract",
            "summary": "Agreement with European auto group at premium pricing.",
            "source": "Reuters",
            "tickers": ["TATASTEEL"],
        },
        {
            "id": "item_102",
            "title": "Infosys Q2 net profit misses estimates; margins fall 40 bps",
            "summary": "Higher subcontractor expenses squeeze margins.",
            "source": "Economic Times",
            "tickers": ["INFY"],
        },
    ]

    scores, stats = scorer.score_batch(
        items=raw_items,
        session=session,
        force_provider="mock",
    )

    assert len(scores) == 2
    assert stats.items_scored == 2
    assert stats.scores_created == 2
    assert stats.batches_executed == 1
    assert stats.llm_calls == 1

    # Verify database persistence
    db_scores = list(session.scalars(select(NewsScore)).all())
    assert len(db_scores) == 2

    score_101 = next(s for s in db_scores if s.news_id == "item_101")
    assert score_101.ticker == "TATASTEEL"
    assert score_101.sentiment_label == "BULLISH"
    assert score_101.sentiment_score > Decimal("0.00")
    assert score_101.materiality in ("LOW", "MEDIUM", "HIGH")
    valid_events = (
        "CONTRACT_WIN", "EARNINGS", "REGULATORY", "MACRO", "ANALYST_RATING", "OTHER"
    )
    assert score_101.event_type in valid_events
    assert score_101.horizon in ("INTRADAY", "SWING")
    assert len(score_101.id) <= 40

    score_102 = next(s for s in db_scores if s.news_id == "item_102")
    assert score_102.ticker == "INFY"
    assert score_102.sentiment_label == "BEARISH"
    assert score_102.sentiment_score < Decimal("0.00")


def test_score_batch_multi_ticker_fanout(session, mock_gateway):
    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)

    item = {
        "id": "item_multi_01",
        "title": "EU anti-dumping tariffs hit Indian steel makers Tata Steel and JSW Steel",
        "summary": "Provisional import tariffs imposed across cold-rolled coil products.",
        "source": "Bloomberg",
        "tickers": ["TATASTEEL", "JSWSTEEL"],
    }

    scores, stats = scorer.score_batch(
        items=[item],
        session=session,
        force_provider="mock",
    )

    # Should create 2 scores: one for TATASTEEL and one for JSWSTEEL
    assert len(scores) == 2
    tickers = {s.ticker for s in scores}
    assert tickers == {"TATASTEEL", "JSWSTEEL"}
    assert all(s.news_id == "item_multi_01" for s in scores)
    assert all(s.sentiment_label == "BEARISH" for s in scores)


def test_score_batch_idempotent(session, mock_gateway):
    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)

    item = {
        "id": "item_idem_01",
        "title": "HDFC Bank deposit growth exceeds credit expansion",
        "summary": "Core balance sheet strength improves.",
        "source": "Livemint",
        "tickers": ["HDFCBANK"],
    }

    # First run
    scores1, stats1 = scorer.score_batch([item], session, force_provider="mock")
    assert len(scores1) == 1
    assert stats1.scores_created == 1

    # Second run with same item should not create duplicates
    scores2, stats2 = scorer.score_batch([item], session, force_provider="mock")
    assert len(scores2) == 0
    assert stats2.scores_created == 0

    all_scores = list(session.scalars(select(NewsScore)).all())
    assert len(all_scores) == 1


def test_score_batch_quota_exhausted(session):
    mock_gw = MagicMock()
    mock_gw.complete.side_effect = QuotaExceededError("Daily cap of 60 calls reached")

    scorer = NewsScorer(gateway=mock_gw, default_batch_size=15)
    items = [{"id": "item_quota", "title": "Headline", "tickers": ["SBIN"]}]

    scores, stats = scorer.score_batch(items, session)
    assert len(scores) == 0
    assert stats.quota_exceeded is True
    assert any("Quota exceeded" in err for err in stats.errors)


def test_score_unscored_items(session, mock_gateway):
    now = datetime.now(UTC)

    # Insert items: 1 relevant unscored, 1 relevant already scored, 1 irrelevant, 1 duplicate
    item1 = NewsItem(
        id="item_unscored_01",
        title="Maruti Suzuki records 19% domestic sales volume growth",
        source="NSE",
        published_at=now,
        fetched_at=now,
        primary_ticker="MARUTI",
        tickers=["MARUTI"],
        is_relevant=True,
        is_duplicate=False,
    )
    item2 = NewsItem(
        id="item_scored_02",
        title="Larsen & Toubro bags mega hydrocarbon onshore order",
        source="NSE",
        published_at=now,
        fetched_at=now,
        primary_ticker="LT",
        tickers=["LT"],
        is_relevant=True,
        is_duplicate=False,
    )
    existing_score = NewsScore(
        id="ns_existing_02",
        news_id="item_scored_02",
        ticker="LT",
        sentiment_score=Decimal("0.85"),
        sentiment_label="BULLISH",
        materiality="HIGH",
        event_type="CONTRACT_WIN",
        horizon="SWING",
        confidence=Decimal("0.90"),
        rationale="Pre-existing score",
        source_reliability=Decimal("0.80"),
    )
    item3 = NewsItem(
        id="item_irrelevant_03",
        title="Unrelated regional real estate update",
        source="Local",
        published_at=now,
        fetched_at=now,
        primary_ticker=None,
        tickers=[],
        is_relevant=False,
        is_duplicate=False,
    )
    item4 = NewsItem(
        id="item_duplicate_04",
        title="Duplicate of item 1",
        source="NSE",
        published_at=now,
        fetched_at=now,
        primary_ticker="MARUTI",
        tickers=["MARUTI"],
        is_relevant=True,
        is_duplicate=True,
        duplicate_of_id="item_unscored_01",
    )

    session.add_all([item1, item2, existing_score, item3, item4])
    session.commit()

    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)
    scores, stats = scorer.score_unscored_items(
        session=session,
        limit=10,
        force_provider="mock",
    )

    # Only item1 should be evaluated and scored
    assert len(scores) == 1
    assert scores[0].news_id == "item_unscored_01"
    assert scores[0].ticker == "MARUTI"


# ---------------------------------------------------------------------------
# 3. Pipeline Ingestion + Scoring Integration
# ---------------------------------------------------------------------------
def test_pipeline_with_auto_scoring(session, mock_gateway):
    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)
    pipeline = NewsIngestionPipeline(scorer=scorer)

    raw_items = [
        RawNewsItem(
            source="Reuters",
            title="Tata Consultancy Services reports 8.2% CC revenue growth",
            summary="Operating margins expand 80 bps to 26.2%.",
            category="BUSINESS_NEWS",
        ),
        RawNewsItem(
            source="Reuters",
            title="Adani Enterprises receives SEBI show cause notice",
            summary="Enquiry into related party transactions.",
            category="REGULATOR",
        ),
    ]

    stats = pipeline.run(
        session=session,
        pre_fetched_items=raw_items,
        auto_score=True,
    )

    assert stats.fetched_count == 2
    assert stats.persisted_count == 2
    assert stats.scored_count >= 2

    db_scores = list(session.scalars(select(NewsScore)).all())
    assert len(db_scores) >= 2


# ---------------------------------------------------------------------------
# 4. API Endpoints Integration Test
# ---------------------------------------------------------------------------
def test_api_news_score_and_get_news(client, session, admin):
    now = datetime.now(UTC)
    news_item = NewsItem(
        id="news_api_test_01",
        title="Bharti Airtel ARPU rises to ₹224 on premium 5G upgrades",
        source="Reuters",
        published_at=now,
        fetched_at=now,
        primary_ticker="BHARTIARTL",
        tickers=["BHARTIARTL"],
        is_relevant=True,
        is_duplicate=False,
    )
    session.add(news_item)
    session.commit()

    # 1. Trigger POST /api/v1/news/score
    score_resp = client.post("/api/v1/news/score?limit=10&batch_size=15", headers=admin)
    assert score_resp.status_code == 200
    data = score_resp.json()
    assert data["items_scored"] == 1
    assert data["scores_created"] == 1

    # 2. Verify GET /api/v1/news returns the newly scored item
    get_resp = client.get("/api/v1/news?ticker=BHARTIARTL")
    assert get_resp.status_code == 200
    news_list = get_resp.json()
    assert len(news_list) == 1
    scored_news = news_list[0]
    assert scored_news["id"] == "news_api_test_01"
    assert scored_news["ticker"] == "BHARTIARTL"
    assert scored_news["sentiment_label"] in ("BULLISH", "BEARISH", "NEUTRAL")
    assert scored_news["materiality"] in ("LOW", "MEDIUM", "HIGH")
    assert isinstance(scored_news["sentiment_score"], float)


# ---------------------------------------------------------------------------
# 5. 100-Item Evaluation Benchmark Test
# ---------------------------------------------------------------------------
def test_100_item_evaluation_benchmark(session, mock_gateway, tmp_path):
    import sys
    repo_root = Path(__file__).resolve().parent.parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from scripts.evaluate_news_scoring import evaluate_items, generate_markdown_report

    assert len(EVAL_NEWS_100) == 100

    metrics = evaluate_items(
        items=EVAL_NEWS_100,
        gateway=mock_gateway,
        batch_size=15,
        force_provider="mock",
        session=session,
    )

    assert metrics["total_items"] == 100
    assert metrics["batches_count"] == 7  # 100 / 15 = 7 batches
    assert metrics["llm_calls"] == 7
    assert metrics["quota_reduction_pct"] >= 90.0
    assert metrics["polarity_accuracy_pct"] >= 80.0
    assert metrics["label_accuracy_pct"] >= 80.0
    assert metrics["ticker_accuracy_pct"] >= 90.0
    assert metrics["sentiment_mae"] <= 0.25

    # Verify markdown report output using tmp_path so repo working tree remains clean
    test_report_path = tmp_path / "news_scoring_evaluation_report.md"
    generate_markdown_report(metrics, test_report_path)
    assert test_report_path.exists()
    content = test_report_path.read_text(encoding="utf-8")
    assert "WP-42 News Scoring & Event Classification Evaluation Report" in content
    assert "93.0%" in content


# ---------------------------------------------------------------------------
# 6. Edge Cases & Resilience Tests
# ---------------------------------------------------------------------------
def test_repair_json_content_with_conversational_brackets():
    from app.llm.gateway import repair_json_content

    # Conversational text containing brackets before JSON object
    raw = 'Note [Batch News 1]: {"items": [{"id": "item_1", "sentiment": 0.5}]}'
    repaired = repair_json_content(raw)
    import json
    data = json.loads(repaired)
    assert "items" in data
    assert data["items"][0]["id"] == "item_1"


def test_score_batch_dry_run_leaves_db_clean(session, mock_gateway):
    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)
    item = {
        "id": "item_dry_01",
        "title": "TCS reports record deal signings",
        "summary": "Record deal wins in North America.",
        "tickers": ["TCS"],
    }

    scores, stats = scorer.score_batch(
        items=[item],
        session=session,
        force_provider="mock",
        dry_run=True,
    )

    # In dry_run mode, score objects and stats are generated
    assert len(scores) == 1
    assert stats.scores_created == 1
    assert stats.items_scored == 1

    # But zero records must be committed to the database
    stmt = select(NewsScore).where(NewsScore.news_id == "item_dry_01")
    db_scores = list(session.scalars(stmt).all())
    assert len(db_scores) == 0


def test_pipeline_auto_scoring_does_not_rescore_existing_items(session, mock_gateway):
    scorer = NewsScorer(gateway=mock_gateway, default_batch_size=15)
    pipeline = NewsIngestionPipeline(scorer=scorer)

    item1 = RawNewsItem(
        source="Reuters",
        title="Tata Motors global wholesales rise 12%",
        summary="Commercial vehicles drive volume gains.",
        url="https://reuters.com/tatamotors-wholesales-12",
        category="BUSINESS_NEWS",
    )
    item2 = RawNewsItem(
        source="NSE",
        title="Sun Pharma receives US FDA inspection report with zero observations",
        summary="Halol facility passes US FDA cGMP inspection.",
        url="https://nse.com/sunpharma-fda-0-obs",
        category="EXCHANGE",
    )

    # Ingestion 1: item1
    stats1 = pipeline.run(
        session=session,
        pre_fetched_items=[item1],
        auto_score=True,
    )
    assert stats1.persisted_count == 1
    assert stats1.scored_count == 1

    # Ingestion 2: item1 (existing) + item2 (new)
    stats2 = pipeline.run(
        session=session,
        pre_fetched_items=[item1, item2],
        auto_score=True,
    )
    # Only item2 should be persisted and scored
    assert stats2.persisted_count == 1
    assert stats2.scored_count == 1

    all_scores = list(session.scalars(select(NewsScore)).all())
    assert len(all_scores) == 2


def test_score_batch_unparseable_llm_response_leaves_items_unscored(session):
    mock_gw = MagicMock()
    # Provider returns LLMResponse where parsed is None (unparseable)
    from app.llm.types import LLMResponse
    mock_gw.complete.return_value = LLMResponse(
        content="I am unable to analyze this news batch.",
        parsed=None,
        provider="mock",
        model="mock",
        latency_ms=10,
        input_tokens=100,
        output_tokens=20,
    )

    scorer = NewsScorer(gateway=mock_gw, default_batch_size=15)
    item = {"id": "item_fail_01", "title": "Headline", "tickers": ["SBIN"]}

    scores, stats = scorer.score_batch([item], session)
    # No scores should be created or committed as dummy rows
    assert len(scores) == 0
    assert stats.scores_created == 0
    assert stats.items_scored == 0
    assert len(stats.errors) == 1
    assert "could not be parsed" in stats.errors[0]

    db_scores = list(session.scalars(select(NewsScore)).all())
    assert len(db_scores) == 0


def test_batched_news_sentiment_item_resilience():
    from app.llm.prompts.news_sentiment import BatchedNewsSentimentItem

    # Float drift out of [-1.0, 1.0] should be clamped, int ID converted, string tickers split
    item = BatchedNewsSentimentItem.model_validate({
        "id": 42,
        "tickers": "TATASTEEL, JSWSTEEL",
        "event_type": "contract_win",
        "sentiment": 1.25,
        "materiality": "VERY_HIGH",
        "horizon": "positional",
        "confidence": 1.5,
        "rationale": "High-margin deal win.",
        "source_reliability": 1.2,
    })
    assert item.id == "42"
    assert item.tickers == ["TATASTEEL", "JSWSTEEL"]
    assert item.sentiment == 1.0
    assert item.confidence == 1.0
    assert item.source_reliability == 1.0

