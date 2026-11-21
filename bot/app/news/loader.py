"""Database query adapter for recent scored news items (WP-43).

Bridges Postgres persistence boundary (news_scores + news_items) to the pure Python
domain models (NewsScoreItem / ScoredNewsItem) consumed by RiskEngine and Signal Fusion v2.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import NewsItem, NewsScore
from app.news.scorer import normalize_materiality
from app.risk.models import NewsScoreItem, ScoredNewsItem

__all__ = ["load_recent_news_scores"]


def load_recent_news_scores(
    session: Session,
    symbols: Collection[str] | None = None,
    lookback_hours: int = 48,
    now: datetime | None = None,
) -> list[ScoredNewsItem]:
    """Query recent scored news items from Postgres for Gate RC-10 and Signal Fusion v2.

    Joins NewsScore with NewsItem to retrieve point-in-time published_at and headline.
    Converts rows into pure Python NewsScoreItem instances with zero ORM/FastAPI dependencies.
    """
    ref_time = now or datetime.now(UTC)
    if ref_time.tzinfo is None:
        ref_time = ref_time.replace(tzinfo=UTC)
    cutoff = ref_time - timedelta(hours=lookback_hours)

    stmt = (
        select(
            NewsScore.ticker,
            NewsItem.published_at,
            NewsScore.sentiment_score,
            NewsScore.sentiment_label,
            NewsScore.materiality,
            NewsScore.event_type,
            NewsScore.confidence,
            NewsScore.rationale,
            NewsScore.source_reliability,
            NewsScore.news_id,
            NewsItem.title,
        )
        .join(NewsItem, NewsScore.news_id == NewsItem.id)
        .where(NewsItem.published_at >= cutoff)
    )

    if symbols:
        sym_set = {s.upper() for s in symbols}
        stmt = stmt.where(NewsScore.ticker.in_(sym_set))

    stmt = stmt.order_by(NewsItem.published_at.desc())
    rows = session.execute(stmt).all()

    items: list[ScoredNewsItem] = []
    for r in rows:
        mat_str = normalize_materiality(r.materiality)
        mat_score = 0.90 if mat_str == "HIGH" else (0.60 if mat_str == "MEDIUM" else 0.30)
        ts = r.published_at
        if ts is not None and ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        items.append(
            NewsScoreItem(
                ticker=str(r.ticker).upper(),
                timestamp=ts,
                sentiment_score=float(r.sentiment_score),
                sentiment_label=str(r.sentiment_label).upper(),
                materiality=mat_str,
                materiality_score=mat_score,
                event_type=str(r.event_type),
                headline=str(r.title or ""),
                rationale=str(r.rationale or ""),
                source_reliability=float(r.source_reliability or 0.80),
                news_id=str(r.news_id),
            )
        )
    return items
