"""WP-41: CLI tool for exporting news archive to Parquet and rolling DB retention pruning.

Usage:
  python -m scripts.archive_news --export
  python -m scripts.archive_news --export --prune-db --retention-days 60
  python -m scripts.archive_news --archive-dir data/news_archive
"""

import argparse
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Ensure bot/ and repo root are in sys.path
_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.db import get_sessionmaker  # noqa: E402
from app.news.archive import (  # noqa: E402
    DEFAULT_NEWS_ARCHIVE_DIR,
    export_news_to_parquet,
    prune_old_news,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("archive_news")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Vantage WP-41: News Parquet Archival & Retention"
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=DEFAULT_NEWS_ARCHIVE_DIR,
        help="Target directory for Parquet news archives.",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=60,
        help="Retention period in days for raw news in database (default 60).",
    )
    parser.add_argument(
        "--since-date",
        type=str,
        default=None,
        help="Optional ISO/YYYY-MM-DD start timestamp for selective export.",
    )
    parser.add_argument(
        "--before-date",
        type=str,
        default=None,
        help="Optional ISO/YYYY-MM-DD end timestamp for selective export.",
    )
    parser.add_argument(
        "--prune-db",
        action="store_true",
        help="Prune news older than retention period from database after export.",
    )
    parser.add_argument(
        "--export",
        action="store_true",
        default=True,
        help="Export news rows to Parquet archive.",
    )
    args = parser.parse_args()

    since_dt = (
        datetime.fromisoformat(args.since_date).replace(tzinfo=UTC)
        if args.since_date
        else None
    )
    before_dt = (
        datetime.fromisoformat(args.before_date).replace(tzinfo=UTC)
        if args.before_date
        else None
    )

    SessionLocal = get_sessionmaker()
    with SessionLocal() as session:
        cutoff = datetime.now(UTC) - timedelta(days=args.retention_days)
        target_before = before_dt or (cutoff if args.prune_db else None)
        log.info("Exporting news items to Parquet archive in %s...", args.archive_dir)
        exported_path = export_news_to_parquet(
            session=session,
            archive_dir=args.archive_dir,
            since_date=since_dt,
            before_date=target_before,
            remove_from_db=args.prune_db,
        )

        if exported_path:
            log.info("Archive file generated: %s", exported_path)
        else:
            log.info("No rows were exported.")

        if args.prune_db and not exported_path:
            pruned = prune_old_news(session, retention_days=args.retention_days)
            log.info("Pruned %d rows from DB.", pruned)


if __name__ == "__main__":
    main()
