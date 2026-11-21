"""WP-41 & WP-42: News ingestion, entity linking, archiving, and batched LLM scoring."""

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
from app.news.eval_dataset import (
    EVAL_NEWS_100,
    EvalNewsItem,
)
from app.news.filter import (
    NewsRelevanceFilter,
)
from app.news.loader import (
    load_recent_news_scores,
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
from app.news.scorer import (
    NewsScorer,
    ScoringStats,
    derive_sentiment_label,
    normalize_event_type,
    normalize_horizon,
    normalize_materiality,
)
from app.news.sources import (
    DEFAULT_NEWS_SOURCES,
    NewsFetcher,
    parse_feed_xml,
)

__all__ = [
    "DEFAULT_NEWS_ARCHIVE_DIR",
    "DEFAULT_NEWS_SOURCES",
    "EVAL_NEWS_100",
    "EvalNewsItem",
    "NEWS_ARCHIVE_SCHEMA",
    "EntityLinkResult",
    "NIFTY50_ALIASES",
    "NewsDeduplicator",
    "NewsEntityLinker",
    "NewsFetcher",
    "NewsIngestionPipeline",
    "NewsPipelineStats",
    "NewsRelevanceFilter",
    "NewsScorer",
    "NewsSource",
    "NormalizedNewsItem",
    "ProcessedNewsItem",
    "RawNewsItem",
    "ScoringStats",
    "canonicalize_url",
    "clean_html",
    "compute_title_similarity",
    "derive_sentiment_label",
    "export_news_to_parquet",
    "load_news_parquet",
    "load_recent_news_scores",
    "normalize_event_type",
    "normalize_horizon",
    "normalize_materiality",
    "normalize_news_item",
    "parse_datetime",
    "parse_feed_xml",
    "prune_old_news",
    "tokenize_title",
    "verify_all_nifty50_covered",
]

