"""WP-42: Batched LLM News Scoring & Event Classification Engine.

Implements batched sentiment scoring, materiality classification, and entity-specific
impact scoring adhering to Section 6 M5 and free-tier LLM call quota guardrails.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm.gateway import LLMGateway
from app.llm.prompts.news_sentiment import (
    BATCH_NEWS_SENTIMENT_SYSTEM_PROMPT_V1,
    NEWS_SENTIMENT_PROMPT_VERSION,
    BatchedNewsSentimentItem,
    BatchNewsSentimentResult,
    format_batch_news_prompt,
)
from app.llm.types import QuotaExceededError
from app.models import NewsItem, NewsScore
from app.settings import get_settings

logger = logging.getLogger(__name__)


def derive_sentiment_label(score: float | Decimal) -> str:
    """Derives canonical uppercase sentiment label conforming to ck_news_scores_sentiment_label.

    Rules:
    - score > 0.15: BULLISH
    - score < -0.15: BEARISH
    - otherwise: NEUTRAL
    """
    val = float(score)
    if val > 0.15:
        return "BULLISH"
    if val < -0.15:
        return "BEARISH"
    return "NEUTRAL"


def normalize_materiality(val: Any) -> str:
    """Normalizes materiality string to uppercase LOW | MEDIUM | HIGH."""
    raw = str(val).strip().upper()
    if raw in ("HIGH", "H"):
        return "HIGH"
    if raw in ("MEDIUM", "MED", "M"):
        return "MEDIUM"
    return "LOW"


def normalize_horizon(val: Any) -> str:
    """Normalizes trading horizon to INTRADAY | SWING."""
    raw = str(val).strip().upper()
    if "SWING" in raw:
        return "SWING"
    return "INTRADAY"


def normalize_event_type(raw_type: str) -> str:
    """Maps event type strings into canonical standard categories (max 32 chars)."""
    et = str(raw_type).strip().upper().replace(" ", "_")
    if any(k in et for k in ("EARNING", "RESULT", "PROFIT", "REVENUE", "MARGIN", "EBITDA")):
        return "EARNINGS"
    if any(k in et for k in ("CONTRACT", "ORDER", "DEAL", "MANDATE", "ACQUISITION", "WIN")):
        return "CONTRACT_WIN"
    if any(k in et for k in (
        "REGULAT", "PENALTY", "SEBI", "RBI", "FDA", "TAX", "LEGAL", "BAN", "NOTICE"
    )):
        return "REGULATORY"
    if any(k in et for k in (
        "MACRO", "INFLATION", "RATE", "CRUDE", "CURRENCY", "POLICY", "TARIFF", "MONSOON"
    )):
        return "MACRO"
    if any(k in et for k in ("ANALYST", "RATING", "TARGET", "UPGRADE", "DOWNGRADE")):
        return "ANALYST_RATING"
    return et[:32] if et else "OTHER"


def to_decimal_2(val: float | int | Decimal | None, default: str = "0.00") -> Decimal:
    """Quantizes a numeric value to exact 2-decimal Decimal."""
    if val is None:
        return Decimal(default)
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal(default)


@dataclass(slots=True)
class ScoringStats:
    """Observability metrics for a news scoring execution."""

    items_evaluated: int = 0
    items_scored: int = 0
    scores_created: int = 0
    batches_executed: int = 0
    llm_calls: int = 0
    quota_exceeded: bool = False
    errors: list[str] = field(default_factory=list)


class NewsScorer:
    """Production service for batched LLM news sentiment scoring and event classification."""

    def __init__(
        self,
        gateway: LLMGateway | None = None,
        default_batch_size: int = 15,
    ) -> None:
        self.gateway = gateway or LLMGateway(settings=get_settings())
        self.default_batch_size = default_batch_size

    def score_batch(
        self,
        items: Sequence[Any],
        session: Session,
        batch_size: int | None = None,
        force_provider: str | None = None,
        bypass_cache: bool = False,
        dry_run: bool = False,
    ) -> tuple[list[NewsScore], ScoringStats]:
        """Scores a collection of news items in batches via LLMGateway.

        Batches items up to batch_size (default 15) to minimize LLM call quota consumption.
        Enforces database check constraints and commits created NewsScore rows in an ACID
        transaction unless dry_run is True.
        """
        bsize = batch_size or self.default_batch_size
        stats = ScoringStats(items_evaluated=len(items))
        if not items:
            return [], stats

        created_scores: list[NewsScore] = []
        item_list = list(items)

        # Iterate in chunks of batch_size
        for i in range(0, len(item_list), bsize):
            chunk = item_list[i : i + bsize]
            prompt = format_batch_news_prompt(chunk)

            try:
                resp = self.gateway.complete(
                    prompt=prompt,
                    session=session,
                    system_prompt=BATCH_NEWS_SENTIMENT_SYSTEM_PROMPT_V1,
                    prompt_name="news_sentiment_batch",
                    prompt_version=NEWS_SENTIMENT_PROMPT_VERSION,
                    response_schema=BatchNewsSentimentResult,
                    temperature=0.1,
                    force_provider=force_provider,
                    bypass_cache=bypass_cache,
                )
                stats.llm_calls += 1
                stats.batches_executed += 1

                parsed_result: BatchNewsSentimentResult | None = resp.parsed
                if parsed_result is None or not parsed_result.items:
                    batch_num = i // bsize + 1
                    logger.warning(
                        "Batch %d: LLM response could not be parsed into structured items",
                        batch_num,
                    )
                    stats.errors.append(
                        f"Batch {batch_num}: LLM response could not be parsed into items"
                    )
                    continue

                scored_map: dict[str, BatchedNewsSentimentItem] = {}
                for p_idx, it in enumerate(parsed_result.items):
                    key = str(it.id).strip()
                    scored_map[key] = it
                    scored_map[f"__pos_{p_idx}"] = it

                # Query existing score keys for this chunk to prevent duplicate rows
                chunk_ids = [
                    getattr(item, "id", None)
                    or (item.get("id") if isinstance(item, dict) else str(idx))
                    for idx, item in enumerate(chunk)
                ]
                existing_keys = set()
                if chunk_ids:
                    stmt = select(NewsScore.news_id, NewsScore.ticker).where(
                        NewsScore.news_id.in_(chunk_ids)
                    )
                    existing_keys = {(r[0], r[1]) for r in session.execute(stmt).all()}

                # Construct NewsScore records for each item in the chunk
                for idx, item in enumerate(chunk):
                    item_id = getattr(item, "id", None) or (
                        item.get("id") if isinstance(item, dict) else str(idx)
                    )
                    cand_tickers = getattr(item, "candidate_tickers", None) or getattr(
                        item, "tickers", None
                    ) or (item.get("candidate_tickers") if isinstance(item, dict) else None) or (
                        item.get("tickers") if isinstance(item, dict) else []
                    )
                    prim_ticker = getattr(item, "primary_ticker", None) or (
                        item.get("primary_ticker") if isinstance(item, dict) else None
                    )

                    item_id_str = str(item_id).strip()
                    scored = (
                        scored_map.get(item_id_str)
                        or scored_map.get(str(idx + 1))
                        or scored_map.get(str(idx))
                        or scored_map.get(f"item_{idx + 1}")
                        or scored_map.get(f"Item {idx + 1}")
                        or scored_map.get(f"item_{idx}")
                        or scored_map.get(f"__pos_{idx}")
                    )

                    if not scored:
                        logger.warning(
                            "Item %s (index %d) omitted from LLM batch output; leaving unscored",
                            item_id,
                            idx,
                        )
                        stats.errors.append(f"Item {item_id}: omitted from LLM response")
                        continue

                    tickers = [t.strip().upper() for t in scored.tickers if t.strip()]
                    if not tickers:
                        tickers = (
                            [prim_ticker]
                            if prim_ticker
                            else (list(cand_tickers) if cand_tickers else ["NIFTY50"])
                        )
                    sentiment_val = to_decimal_2(scored.sentiment, default="0.00")
                    # Clamp to -1.00 and 1.00
                    sentiment_val = max(Decimal("-1.00"), min(Decimal("1.00"), sentiment_val))
                    sentiment_lbl = derive_sentiment_label(sentiment_val)
                    materiality_str = normalize_materiality(scored.materiality)
                    horizon_str = normalize_horizon(scored.horizon)
                    event_type_str = normalize_event_type(scored.event_type)
                    raw_conf = to_decimal_2(scored.confidence, default="0.70")
                    confidence_val = max(Decimal("0.00"), min(Decimal("1.00"), raw_conf))
                    raw_rel = to_decimal_2(scored.source_reliability, default="0.80")
                    source_rel_val = max(Decimal("0.00"), min(Decimal("1.00"), raw_rel))
                    default_rat = f"Automated LLM sentiment score for {tickers[0]}."
                    rationale_text = scored.rationale.strip() or default_rat

                    # Create a score record per affected ticker
                    item_had_score = False
                    for sym in tickers:
                        clean_sym = sym.upper().strip()
                        if not clean_sym:
                            continue
                        if (item_id, clean_sym) in existing_keys:
                            continue

                        score_id = f"ns_{uuid.uuid4().hex[:16]}"
                        db_score = NewsScore(
                            id=score_id,
                            news_id=item_id,
                            ticker=clean_sym,
                            sentiment_score=sentiment_val,
                            sentiment_label=sentiment_lbl,
                            materiality=materiality_str,
                            event_type=event_type_str,
                            horizon=horizon_str,
                            confidence=confidence_val,
                            rationale=rationale_text,
                            source_reliability=source_rel_val,
                        )
                        session.add(db_score)
                        created_scores.append(db_score)
                        existing_keys.add((item_id, clean_sym))
                        stats.scores_created += 1
                        item_had_score = True

                    if item_had_score:
                        stats.items_scored += 1

                if not dry_run:
                    session.commit()
                else:
                    session.flush()

            except QuotaExceededError as q_err:
                logger.warning("News scoring paused: LLM daily call quota exhausted (%s)", q_err)
                stats.quota_exceeded = True
                stats.errors.append(f"Quota exceeded: {q_err}")
                break
            except Exception as exc:
                logger.error("Failed to score news batch (items %d-%d): %s", i, i + len(chunk), exc)
                stats.errors.append(f"Batch scoring error: {exc}")
                session.rollback()

        if dry_run:
            session.rollback()

        return created_scores, stats

    def score_unscored_items(
        self,
        session: Session,
        limit: int = 45,
        batch_size: int | None = None,
        force_provider: str | None = None,
        dry_run: bool = False,
    ) -> tuple[list[NewsScore], ScoringStats]:
        """Finds unscored relevant items in news_items and scores them in batches."""
        subquery = (
            select(NewsScore.news_id)
            .where(NewsScore.news_id.isnot(None))
            .distinct()
        )
        stmt = (
            select(NewsItem)
            .where(
                NewsItem.is_relevant.is_(True),
                NewsItem.is_duplicate.is_(False),
                ~NewsItem.id.in_(subquery),
            )
            .order_by(NewsItem.published_at.desc())
            .limit(limit)
        )
        unscored = list(session.scalars(stmt).all())
        return self.score_batch(
            items=unscored,
            session=session,
            batch_size=batch_size,
            force_provider=force_provider,
            dry_run=dry_run,
        )

    def score_single(
        self,
        item: Any,
        session: Session,
        force_provider: str | None = None,
        dry_run: bool = False,
    ) -> tuple[list[NewsScore], ScoringStats]:
        """Convenience method to score a single news item."""
        return self.score_batch(
            items=[item],
            session=session,
            batch_size=1,
            force_provider=force_provider,
            dry_run=dry_run,
        )
