"""WP-41: CLI tool for ingesting news feeds, entity linking, and point-in-time archiving.

Usage:
  python -m scripts.ingest_news
  python -m scripts.ingest_news --dry-run
  python -m scripts.ingest_news --sources economic_times_markets,livemint_companies
  python -m scripts.ingest_news --show-headlines
"""

import argparse
import logging
import sys
from pathlib import Path

# Ensure bot/ and repo root are in sys.path
_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.db import get_sessionmaker  # noqa: E402
from app.news.models import NewsSource  # noqa: E402
from app.news.pipeline import NewsIngestionPipeline  # noqa: E402
from app.news.sources import DEFAULT_NEWS_SOURCES  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ingest_news")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Vantage WP-41: News Ingestion & Entity Linking"
    )
    parser.add_argument(
        "--sources",
        type=str,
        default=None,
        help="Comma-separated IDs of sources to run (defaults to all active).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch, normalize, link and dedupe without persisting to DB.",
    )
    parser.add_argument(
        "--show-headlines",
        action="store_true",
        help="Print processed headlines and matched NIFTY 50 tickers.",
    )
    args = parser.parse_args()

    # Select sources
    if args.sources:
        selected_ids = {s.strip().lower() for s in args.sources.split(",") if s.strip()}
        sources: list[NewsSource] = [
            s for s in DEFAULT_NEWS_SOURCES if s.id.lower() in selected_ids
        ]
        if not sources:
            log.error("No matching sources found for IDs: %s", args.sources)
            sys.exit(1)
    else:
        sources = [s for s in DEFAULT_NEWS_SOURCES if s.is_active]

    log.info("Starting ingestion across %d sources...", len(sources))
    pipeline = NewsIngestionPipeline()

    SessionLocal = get_sessionmaker()
    with SessionLocal() as session:
        if args.dry_run:
            raw_items, errors = pipeline.fetcher.fetch_all(sources=sources)
            processed, stats = pipeline.process_raw_items(session, raw_items)
            stats.errors.extend(errors)
            log.info("[DRY RUN] Finished processing %d items (0 written to DB).", len(processed))
            if args.show_headlines:
                for item in processed[:20]:
                    status = (
                        "DUP" if item.is_duplicate
                        else ("REL" if item.is_relevant else "NOISE")
                    )
                    tickers = ",".join(item.tickers) if item.tickers else "NONE"
                    print(f"[{status}] [{item.source}] ({tickers}) {item.title[:80]}")
        else:
            stats = pipeline.run(session=session, sources=sources)
            log.info("Ingestion completed successfully.")

    print("\n--- INGESTION SUMMARY ---")
    print(f"Total Fetched:    {stats.fetched_count}")
    print(f"Normalized:       {stats.normalized_count}")
    print(f"Linked Entities:  {stats.linked_count}")
    print(f"Market Relevant:  {stats.relevant_count}")
    print(f"Deduplicated:     {stats.duplicate_count}")
    print(f"Persisted to DB:  {stats.persisted_count}")
    if stats.errors:
        print(f"Errors ({len(stats.errors)}):")
        for err in stats.errors:
            print(f"  - {err}")


if __name__ == "__main__":
    main()
