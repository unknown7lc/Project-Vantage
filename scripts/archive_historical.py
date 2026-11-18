"""WP-24: CLI tool for historical market data backfill and backtest archive.

Usage:
  set "UPSTOX_ANALYTICS_TOKEN=..."
  python -m scripts.archive_historical --intervals 1d,5m --years 2
  python -m scripts.archive_historical --symbols RELIANCE,TCS --intervals 1m --dry-run
  python -m scripts.archive_historical --verify
  python -m scripts.archive_historical --manifest-only

Features:
- Enforces 30-day per-request cap for intraday minute data (Check 12).
- Automatic chunking across multi-year date ranges.
- Idempotent merge with existing Parquet files.
- Generates/updates manifest.json with sha256 checksums, date ranges, and bar counts.
- Stores prices as exact Decimal / int64 paise to eliminate float drift.
"""

import argparse
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path

# Ensure bot/ and repo root are in sys.path
_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.archive.client import UpstoxHistoricalClient  # noqa: E402
from app.archive.db_sync import import_archive_to_candles_5m  # noqa: E402
from app.archive.pipeline import DEFAULT_ARCHIVE_DIR, HistoricalArchivePipeline  # noqa: E402
from app.archive.storage import (  # noqa: E402
    build_archive_manifest,
    verify_archive_integrity,
)
from app.db import get_sessionmaker  # noqa: E402
from app.universe import NIFTY50  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("archive_historical")


def parse_date(date_str: str) -> date:
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError as exc:
        msg = f"Invalid date format '{date_str}', expected YYYY-MM-DD"
        raise argparse.ArgumentTypeError(msg) from exc


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Historical backfill & backtest data archive for NIFTY 50"
    )
    parser.add_argument(
        "--symbols",
        type=str,
        default=None,
        help="Comma-separated list of symbols (default: all 50 NIFTY 50 constituents)",
    )
    parser.add_argument(
        "--intervals",
        type=str,
        default="1d,5m",
        help="Comma-separated list of intervals: 1m, 5m, 15m, 30m, 1d, all (default: 1d,5m)",
    )
    parser.add_argument(
        "--years",
        type=float,
        default=2.0,
        help="Years of historical data to pull (default: 2.0)",
    )
    parser.add_argument(
        "--from-date",
        type=parse_date,
        default=None,
        help="Start date YYYY-MM-DD (overrides --years)",
    )
    parser.add_argument(
        "--to-date",
        type=parse_date,
        default=None,
        help="End date YYYY-MM-DD (default: yesterday)",
    )
    parser.add_argument(
        "--archive-dir",
        type=str,
        default=DEFAULT_ARCHIVE_DIR,
        help=f"Directory for Parquet archive (default: {DEFAULT_ARCHIVE_DIR})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute chunks and request plan without making network calls or writing files",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify archive integrity against manifest.json",
    )
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="Rebuild manifest.json from existing Parquet files on disk",
    )
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="Overwrite existing Parquet files instead of merging new bars",
    )
    parser.add_argument(
        "--pacing",
        type=float,
        default=0.15,
        help="Sleep seconds between API chunk calls (default: 0.15)",
    )
    parser.add_argument(
        "--sync-db-5m",
        action="store_true",
        help="Sync recent 5m bars from archive into database candles_5m table",
    )
    parser.add_argument(
        "--sync-db-only",
        action="store_true",
        help="Sync recent 5m bars from local Parquet archive to DB without hitting Upstox API",
    )
    parser.add_argument(
        "--sessions",
        type=int,
        default=5,
        help="Number of completed sessions to sync into candles_5m (default: 5)",
    )

    args = parser.parse_args()

    archive_path = Path(args.archive_dir)

    # 1. Verification mode
    if args.verify:
        log.info("Verifying archive integrity at %s...", archive_path)
        result = verify_archive_integrity(archive_path)
        if result["valid"]:
            log.info(
                "VERIFICATION PASSED: %d files verified, %d total bars in archive.",
                result.get("verified_files", 0),
                result.get("total_bars", 0),
            )
            sys.exit(0)
        else:
            log.error("VERIFICATION FAILED: %d errors found:", len(result.get("errors", [])))
            for err in result.get("errors", []):
                log.error(" - %s", err)
            sys.exit(1)

    # 2. Manifest rebuild mode
    if args.manifest_only:
        log.info("Rebuilding manifest.json at %s...", archive_path)
        manifest = build_archive_manifest(archive_path, universe=list(NIFTY50.keys()))
        log.info(
            "Manifest rebuilt: %d files, %d total bars across %d symbols.",
            len(manifest.files),
            manifest.total_bars,
            len(manifest.universe),
        )
        sys.exit(0)

    # 3. Parse symbols and intervals
    symbols = None
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        for s in symbols:
            if s not in NIFTY50:
                log.error("Symbol '%s' not in NIFTY 50 universe", s)
                sys.exit(1)

    if args.intervals.lower() == "all":
        intervals = ["1d", "1m", "5m", "15m"]
    else:
        intervals = [i.strip() for i in args.intervals.split(",") if i.strip()]

    # 3. Dedicated offline DB sync mode
    if args.sync_db_only:
        db_url = os.environ.get("DATABASE_URL")
        if not db_url:
            log.error("--sync-db-only requested but DATABASE_URL is not set.")
            sys.exit(1)
        sessionmaker = get_sessionmaker()
        with sessionmaker() as db_session:
            n_synced = import_archive_to_candles_5m(
                db_session,
                archive_path,
                symbols=symbols,
                n_sessions=args.sessions,
            )
            db_session.commit()
            log.info("Synced %d bars into candles_5m database table from archive.", n_synced)
        sys.exit(0)

    # 4. Dry-run mode
    if args.dry_run:
        pipeline = HistoricalArchivePipeline(client=None, archive_dir=archive_path)
        try:
            result = pipeline.run_backfill(
                symbols=symbols,
                intervals=intervals,
                from_date=args.from_date,
                to_date=args.to_date,
                years=args.years,
                dry_run=True,
            )
        except ValueError as exc:
            log.error("Invalid backfill parameters: %s", exc)
            sys.exit(1)

        plan = result["plan"]
        syms_sample = ", ".join(plan["symbols"][:10])
        if len(plan["symbols"]) > 10:
            syms_sample += "..."
        print("\n=== HISTORICAL BACKFILL DRY-RUN PLAN ===")
        print(f"Date window: {plan['from_date']} to {plan['to_date']}")
        print(f"Symbols ({plan['symbols_count']}): {syms_sample}")
        print(f"Intervals: {', '.join(plan['intervals'])}")
        print(f"Total estimated HTTP requests: {plan['total_estimated_requests']}")
        for intv, details in plan["requests_by_interval"].items():
            print(
                f"  - {intv:4s}: {details['chunks_per_symbol']:2d} chunks/symbol "
                f"({details['chunk_size_days']}d/chunk) -> {details['total_requests']:4d} requests"
            )
        if not plan.get("has_completed_days", True):
            print("Notice: Requested range has no completed trading days before today.")
        print("========================================\n")
        sys.exit(0)

    # 5. Active download requires token
    token = os.environ.get("UPSTOX_ANALYTICS_TOKEN")
    if not token:
        if args.sync_db_5m:
            log.info("UPSTOX_ANALYTICS_TOKEN not set; falling back to offline archive DB sync.")
            db_url = os.environ.get("DATABASE_URL")
            if not db_url:
                log.error("DATABASE_URL is not set.")
                sys.exit(1)
            sessionmaker = get_sessionmaker()
            with sessionmaker() as db_session:
                n_synced = import_archive_to_candles_5m(
                    db_session,
                    archive_path,
                    symbols=symbols,
                    n_sessions=args.sessions,
                )
                db_session.commit()
                log.info("Synced %d bars into candles_5m database table.", n_synced)
            sys.exit(0)

        log.error("UPSTOX_ANALYTICS_TOKEN is not set in environment.")
        sys.exit(1)

    client = UpstoxHistoricalClient(
        token=token,
        pacing_s=args.pacing,
    )
    pipeline = HistoricalArchivePipeline(client=client, archive_dir=archive_path)

    log.info(
        "Starting historical backfill for %s symbols, intervals=%s...",
        len(symbols) if symbols else len(NIFTY50),
        intervals,
    )

    try:
        result = pipeline.run_backfill(
            symbols=symbols,
            intervals=intervals,
            from_date=args.from_date,
            to_date=args.to_date,
            years=args.years,
            dry_run=False,
            merge=not args.no_merge,
        )
    except ValueError as exc:
        log.error("Backfill aborted due to invalid arguments: %s", exc)
        sys.exit(1)

    log.info(
        "Backfill complete: %d successes, %d failures, %d total bars written in %.1fs",
        result["success_count"],
        result["failure_count"],
        result["total_bars"],
        result["elapsed_s"],
    )

    # 6. Optional DB sync
    if args.sync_db_5m:
        db_url = os.environ.get("DATABASE_URL")
        if not db_url:
            log.error("--sync-db-5m requested but DATABASE_URL is not set.")
            sys.exit(1)
        sessionmaker = get_sessionmaker()
        with sessionmaker() as db_session:
            n_synced = import_archive_to_candles_5m(
                db_session,
                archive_path,
                symbols=symbols,
                n_sessions=args.sessions,
            )
            db_session.commit()
            log.info("Synced %d bars into candles_5m database table.", n_synced)

    if result["failure_count"] > 0:
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
