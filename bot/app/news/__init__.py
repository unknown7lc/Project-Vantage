"""WP-41: News ingestion, deduplication, entity linking, and point-in-time archiving."""

from app.news.archive import (
    DEFAULT_NEWS_ARCHIVE_DIR,
    NEWS_ARCHIVE_SCHEMA,
    export_news_to_parquet,
    load_news_parquet,
    prune_old_news,
)
from app.news.dedupe import (
    NewsDeduplicator,
    compute_title_similarity,
    tokenize_title,
)
from app.news.entity_linker import (
    NIFTY50_ALIASES,
    NewsEntityLinker,
    verify_all_nifty50_covered,
)
from app.news.filter import (
    NewsRelevanceFilter,
)
from app.news.models import (
    EntityLinkResult,
    NewsPipelineStats,
    NewsSource,
    NormalizedNewsItem,
    ProcessedNewsItem,
    RawNewsItem,
)
from app.news.normalizer import (
    canonicalize_url,
    clean_html,
    normalize_news_item,
    parse_datetime,
)
from app.news.pipeline import (
    NewsIngestionPipeline,
)
from app.news.sources import (
    DEFAULT_NEWS_SOURCES,
    NewsFetcher,
    parse_feed_xml,
)

__all__ = [
    "DEFAULT_NEWS_ARCHIVE_DIR",
    "DEFAULT_NEWS_SOURCES",
    "NEWS_ARCHIVE_SCHEMA",
    "EntityLinkResult",
    "NIFTY50_ALIASES",
    "NewsDeduplicator",
    "NewsEntityLinker",
    "NewsFetcher",
    "NewsIngestionPipeline",
    "NewsPipelineStats",
    "NewsRelevanceFilter",
    "NewsSource",
    "NormalizedNewsItem",
    "ProcessedNewsItem",
    "RawNewsItem",
    "canonicalize_url",
    "clean_html",
    "compute_title_similarity",
    "export_news_to_parquet",
    "load_news_parquet",
    "normalize_news_item",
    "parse_datetime",
    "parse_feed_xml",
    "prune_old_news",
    "tokenize_title",
    "verify_all_nifty50_covered",
]
