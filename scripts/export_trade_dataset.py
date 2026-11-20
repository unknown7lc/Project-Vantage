"""Export structured paper trades, orders, decision journal, and analytics from Postgres.

Usage:
  cd bot && uv run python -m scripts.export_trade_dataset
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.export_trade_dataset --summary-only
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.export_trade_dataset \\
      --profile default --since 2026-11-18 --format both --out-dir data/trade_exports/latest
"""

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.db import get_sessionmaker  # noqa: E402
from app.trade_dataset import (  # noqa: E402
    build_decisions_dataset,
    build_orders_dataset,
    build_trades_dataset,
    export_trade_bundle,
    format_summary_report,
    summarize_trades,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("export_trade_dataset")

DEFAULT_OUT_DIR = _REPO_ROOT / "data" / "trade_exports" / "latest"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Vantage: Export point-in-time trade features, orders & decisions"
    )
    parser.add_argument(
        "--profile",
        type=str,
        default=None,
        help="Filter by profile_id (e.g. default, live_pilot). Omit for all profiles.",
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help="Inclusive IST start date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--until",
        type=str,
        default=None,
        help="Inclusive IST end date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--format",
        choices=("csv", "parquet", "both"),
        default="both",
        help="Export file format (default: both).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUT_DIR}).",
    )
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Print analytics report to stdout without writing files.",
    )
    parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="Optional SQLAlchemy database URL override (defaults to DATABASE_URL setting).",
    )
    args = parser.parse_args()

    since_date = date.fromisoformat(args.since) if args.since else None
    until_date = date.fromisoformat(args.until) if args.until else None

    if args.database_url:
        engine = create_engine(args.database_url, pool_pre_ping=True)
        SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    else:
        SessionLocal = get_sessionmaker()

    with SessionLocal() as session:
        if args.summary_only:
            trades = build_trades_dataset(
                session, profile_id=args.profile, since=since_date, until=until_date
            )
            orders = build_orders_dataset(
                session, profile_id=args.profile, since=since_date, until=until_date
            )
            decisions = build_decisions_dataset(
                session, profile_id=args.profile, since=since_date, until=until_date
            )
            summary = summarize_trades(trades, orders, decisions)
            print(format_summary_report(summary))
            return

        result = export_trade_bundle(
            session,
            args.out_dir,
            fmt=args.format,
            profile_id=args.profile,
            since=since_date,
            until=until_date,
        )
        print(format_summary_report(result["summary"]))
        print("")
        print(
            "Exported counts:",
            f"trades={result['counts']['trades']}",
            f"orders={result['counts']['orders']}",
            f"decisions={result['counts']['decisions']}",
        )
        for fpath in result["files"]:
            print(f"  -> {fpath}")


if __name__ == "__main__":
    main()
