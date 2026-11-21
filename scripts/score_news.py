"""WP-42: CLI tool for batched LLM news sentiment scoring and event classification.

Usage:
  python -m scripts.score_news
  python -m scripts.score_news --limit 45 --batch-size 15
  python -m scripts.score_news --dry-run
  python -m scripts.score_news --show-scores
  python -m scripts.score_news --provider mock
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
from app.llm.gateway import LLMGateway  # noqa: E402
from app.news.scorer import NewsScorer  # noqa: E402
from app.settings import get_settings  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("score_news")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Vantage WP-42: Batched LLM News Scoring & Event Classification"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=45,
        help="Maximum number of unscored items to process (default 45 = 3 batches of 15).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=15,
        help="Number of news items per LLM completion prompt (default 15).",
    )
    parser.add_argument(
        "--provider",
        type=str,
        default=None,
        help="Force specific LLM provider (e.g. gemini, groq, openrouter, mock).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Execute scoring without committing rows to database.",
    )
    parser.add_argument(
        "--show-scores",
        action="store_true",
        help="Print scored items with sentiment polarity, materiality, and rationale.",
    )
    args = parser.parse_args()

    settings = get_settings()
    gateway = LLMGateway(settings=settings)
    scorer = NewsScorer(gateway=gateway, default_batch_size=args.batch_size)

    log.info(
        "Starting news scoring (limit=%d, batch_size=%d, provider=%s)...",
        args.limit,
        args.batch_size,
        args.provider or "chain",
    )

    SessionLocal = get_sessionmaker()
    with SessionLocal() as session:
        scores, stats = scorer.score_unscored_items(
            session=session,
            limit=args.limit,
            batch_size=args.batch_size,
            force_provider=args.provider,
            dry_run=args.dry_run,
        )

        if args.dry_run:
            log.info("[DRY RUN] Generated %d score records without committing to database.", len(scores))

        if args.show_scores and scores:
            print("\n--- SCORED NEWS ITEMS ---")
            for sc in scores[:25]:
                print(
                    f"[{sc.ticker:10}] [{sc.sentiment_label:7}] "
                    f"Score: {sc.sentiment_score:+0.2f} | "
                    f"Mat: {sc.materiality:6} | Event: {sc.event_type:15} | "
                    f"Rationale: {sc.rationale[:60]}"
                )

    print("\n--- SCORING SUMMARY ---")
    print(f"Items Evaluated:   {stats.items_evaluated}")
    print(f"Items Scored:      {stats.items_scored}")
    print(f"Scores Created:    {stats.scores_created}")
    print(f"Batches Executed:  {stats.batches_executed}")
    print(f"LLM Calls Made:    {stats.llm_calls}")
    print(f"Quota Exceeded:    {stats.quota_exceeded}")
    if stats.errors:
        print(f"Errors ({len(stats.errors)}):")
        for err in stats.errors:
            print(f"  - {err}")


if __name__ == "__main__":
    main()
