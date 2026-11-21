"""Data models and type definitions for WP-41 News Ingestion Pipeline.

Pure Python dataclasses with zero external dependencies.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class RawNewsItem:
    """Raw, un-normalized item freshly extracted from feed or source adapter."""

    source: str
    title: str
    url: str | None = None
    published_at: datetime | str | None = None
    summary: str | None = None
    content: str | None = None
    category: str = "BUSINESS_NEWS"
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class NormalizedNewsItem:
    """Cleaned, canonicalized news item with point-in-time timestamps."""

    id: str
    source: str
    title: str
    cleaned_title: str
    summary: str | None
    content: str | None
    url: str | None
    canonical_url: str | None
    url_hash: str | None
    title_hash: str
    published_at: datetime
    fetched_at: datetime
    category: str = "BUSINESS_NEWS"


@dataclass(frozen=True, slots=True)
class EntityLinkResult:
    """Result of linking news text to NIFTY 50 universe tickers."""

    primary_ticker: str | None
    tickers: list[str]
    matched_aliases: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProcessedNewsItem:
    """Fully processed news item ready for DB persistence and downstream scoring."""

    id: str
    title: str
    summary: str | None
    content: str | None
    url: str | None
    url_hash: str | None
    source: str
    published_at: datetime
    fetched_at: datetime
    primary_ticker: str | None
    tickers: list[str]
    is_relevant: bool
    is_duplicate: bool
    duplicate_of_id: str | None
    category: str = "BUSINESS_NEWS"


@dataclass(frozen=True, slots=True)
class NewsSource:
    """Configuration for a news, exchange, or regulator feed source."""

    id: str
    name: str
    url: str
    source_type: str = "RSS"  # RSS | ATOM | EXCHANGE | REGULATOR
    category: str = "BUSINESS_NEWS"  # BUSINESS_NEWS | EXCHANGE | REGULATOR | MACRO
    is_active: bool = True
    timeout_sec: float = 10.0


@dataclass(slots=True)
class NewsPipelineStats:
    """Observability metrics for a news ingestion pipeline execution."""

    fetched_count: int = 0
    normalized_count: int = 0
    linked_count: int = 0
    relevant_count: int = 0
    duplicate_count: int = 0
    persisted_count: int = 0
    scored_count: int = 0
    errors: list[str] = field(default_factory=list)
