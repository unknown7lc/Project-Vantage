"""News Ingestion Pipeline: orchestrates fetch, normalise, dedupe, entity-link, and persist."""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import NewsItem
from app.news.dedupe import NewsDeduplicator, clean_title_for_similarity
from app.news.entity_linker import NewsEntityLinker
from app.news.filter import NewsRelevanceFilter
from app.news.models import (
    NewsPipelineStats,
    NewsSource,
    NormalizedNewsItem,
    ProcessedNewsItem,
    RawNewsItem,
)
from app.news.normalizer import compute_sha256, normalize_news_item
from app.news.sources import NewsFetcher

logger = logging.getLogger(__name__)


class NewsIngestionPipeline:
    """Production pipeline executing end-to-end news ingestion with point-in-time archiving."""

    def __init__(
        self,
        fetcher: NewsFetcher | None = None,
        deduplicator: NewsDeduplicator | None = None,
        entity_linker: NewsEntityLinker | None = None,
        relevance_filter: NewsRelevanceFilter | None = None,
        scorer: Any | None = None,
    ) -> None:
        self.fetcher = fetcher or NewsFetcher()
        self.deduplicator = deduplicator or NewsDeduplicator()
        self.entity_linker = entity_linker or NewsEntityLinker()
        self.relevance_filter = relevance_filter or NewsRelevanceFilter()
        self.scorer = scorer

    def load_recent_normalized_items(
        self,
        session: Session,
        window_hours: int = 48,
    ) -> list[NormalizedNewsItem]:
        """Loads recent items from the database to enable deduplication against past runs."""
        cutoff = datetime.now(UTC) - timedelta(hours=window_hours)
        stmt = (
            select(NewsItem)
            .where(NewsItem.published_at >= cutoff)
            .order_by(NewsItem.published_at.desc())
        )
        db_items = session.scalars(stmt).all()

        recent: list[NormalizedNewsItem] = []
        for row in db_items:
            pub = (
                row.published_at
                if row.published_at.tzinfo
                else row.published_at.replace(tzinfo=UTC)
            )
            fetched = (
                row.fetched_at
                if row.fetched_at.tzinfo
                else row.fetched_at.replace(tzinfo=UTC)
            )
            title_hash = compute_sha256(clean_title_for_similarity(row.title))
            recent.append(
                NormalizedNewsItem(
                    id=row.id,
                    source=row.source,
                    title=row.title,
                    cleaned_title=row.title,
                    summary=row.summary,
                    content=row.content,
                    url=row.url,
                    canonical_url=row.url,
                    url_hash=row.url_hash,
                    title_hash=title_hash,
                    published_at=pub,
                    fetched_at=fetched,
                    category=row.category,
                )
            )
        return recent

    def process_raw_items(
        self,
        session: Session,
        raw_items: Sequence[RawNewsItem],
        fetched_at: datetime | None = None,
    ) -> tuple[list[ProcessedNewsItem], NewsPipelineStats]:
        """Normalizes, links entities, filters relevance, and deduplicates raw items."""
        stats = NewsPipelineStats(fetched_count=len(raw_items))
        if fetched_at is None:
            fetched_at = datetime.now(UTC)

        # 1. Normalize
        normalized_items: list[NormalizedNewsItem] = []
        for raw in raw_items:
            try:
                norm = normalize_news_item(raw, fetched_at=fetched_at)
                normalized_items.append(norm)
            except Exception as exc:
                stats.errors.append(f"Normalization error for '{raw.title[:40]}': {exc}")
                logger.error("Failed to normalize news item: %s", exc)

        stats.normalized_count = len(normalized_items)

        # 2. Load recent items from DB for cross-run deduplication
        existing_items = self.load_recent_normalized_items(
            session, window_hours=self.deduplicator.window_hours
        )
        seen_items: list[NormalizedNewsItem] = list(existing_items)

        # 3. Process each item (Entity link, filter, dedupe)
        processed: list[ProcessedNewsItem] = []

        for norm in normalized_items:
            # Entity linking
            text_for_linking = norm.summary or norm.content
            entity_res = self.entity_linker.link(norm.title, text_for_linking)
            if entity_res.tickers:
                stats.linked_count += 1

            # Relevance filtering
            is_relevant, _ = self.relevance_filter.is_relevant(
                norm.title, text_for_linking, entity_res, category=norm.category
            )
            if is_relevant:
                stats.relevant_count += 1

            # Deduplication
            is_dup, dup_id, _ = self.deduplicator.check_duplicate(norm, seen_items)
            if is_dup:
                stats.duplicate_count += 1
            else:
                # Add unique items to seen list for subsequent batch comparisons
                seen_items.append(norm)

            item = ProcessedNewsItem(
                id=norm.id,
                title=norm.title,
                summary=norm.summary,
                content=norm.content,
                url=norm.canonical_url or norm.url,
                url_hash=norm.url_hash,
                source=norm.source,
                published_at=norm.published_at,
                fetched_at=norm.fetched_at,
                primary_ticker=entity_res.primary_ticker,
                tickers=entity_res.tickers,
                is_relevant=is_relevant,
                is_duplicate=is_dup,
                duplicate_of_id=dup_id,
                category=norm.category,
            )
            processed.append(item)

        return processed, stats

    def persist_processed_items(
        self,
        session: Session,
        processed_items: Sequence[ProcessedNewsItem],
    ) -> int:
        """Persists processed news items to the database in a single transaction."""
        if not processed_items:
            return 0

        # Query existing hashes and IDs in one round trip instead of N individual queries
        url_hashes = {item.url_hash for item in processed_items if item.url_hash}
        item_ids = {item.id for item in processed_items}

        existing_hashes: set[str] = set()
        if url_hashes:
            stmt = select(NewsItem.url_hash).where(NewsItem.url_hash.in_(url_hashes))
            existing_hashes = set(session.scalars(stmt).all())

        existing_ids: set[str] = set()
        if item_ids:
            stmt = select(NewsItem.id).where(NewsItem.id.in_(item_ids))
            existing_ids = set(session.scalars(stmt).all())

        seen_hashes = set(existing_hashes)
        persisted = 0
        newly_persisted_ids: set[str] = set()

        for item in processed_items:
            if item.id in existing_ids:
                continue
            if item.url_hash and item.url_hash in seen_hashes:
                continue

            if item.url_hash:
                seen_hashes.add(item.url_hash)

            db_item = NewsItem(
                id=item.id,
                title=item.title,
                summary=item.summary,
                content=item.content,
                url=item.url,
                url_hash=item.url_hash,
                source=item.source,
                published_at=item.published_at,
                fetched_at=item.fetched_at,
                primary_ticker=item.primary_ticker,
                tickers=item.tickers,
                is_relevant=item.is_relevant,
                is_duplicate=item.is_duplicate,
                duplicate_of_id=item.duplicate_of_id,
                category=item.category,
            )
            session.add(db_item)
            persisted += 1
            newly_persisted_ids.add(item.id)

        session.commit()
        self._last_persisted_ids = newly_persisted_ids
        return persisted

    def run(
        self,
        session: Session,
        sources: Sequence[NewsSource] | None = None,
        pre_fetched_items: Sequence[RawNewsItem] | None = None,
        fetched_at: datetime | None = None,
        auto_score: bool = False,
        score_batch_size: int = 15,
    ) -> NewsPipelineStats:
        """Runs the full ingestion pipeline: fetch, process, and persist."""
        if pre_fetched_items is not None:
            raw_items = list(pre_fetched_items)
            fetch_errors: list[str] = []
        else:
            raw_items, fetch_errors = self.fetcher.fetch_all(sources=sources)

        processed, stats = self.process_raw_items(
            session=session,
            raw_items=raw_items,
            fetched_at=fetched_at,
        )
        stats.errors.extend(fetch_errors)

        persisted = self.persist_processed_items(session, processed)
        stats.persisted_count = persisted

        # Optional automated LLM scoring of newly persisted relevant items
        if auto_score and self.scorer is not None and persisted > 0:
            new_ids = getattr(self, "_last_persisted_ids", set())
            relevant_to_score = [
                p
                for p in processed
                if p.id in new_ids and p.is_relevant and not p.is_duplicate
            ]
            if relevant_to_score:
                try:
                    _, score_stats = self.scorer.score_batch(
                        items=relevant_to_score,
                        session=session,
                        batch_size=score_batch_size,
                    )
                    stats.scored_count = score_stats.scores_created
                    stats.errors.extend(score_stats.errors)
                except Exception as sc_err:
                    logger.error("Auto-scoring failed during pipeline run: %s", sc_err)
                    stats.errors.append(f"Auto-scoring error: {sc_err}")

        logger.info(
            "News pipeline completed: fetched=%d, normalized=%d, linked=%d, "
            "relevant=%d, duplicates=%d, persisted=%d, scored=%d",
            stats.fetched_count,
            stats.normalized_count,
            stats.linked_count,
            stats.relevant_count,
            stats.duplicate_count,
            stats.persisted_count,
            stats.scored_count,
        )
        return stats
