"""WP-82: CLI runner for the full multi-strategy backtest, ablation & walk-forward suite.

Usage:
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_wp82_suite \\
      --from 2024-11-01 --to 2026-11-01 --archive-dir data/archive \\
      --adjust-corporate-actions --auto-infer-demerger --save-db
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_wp82_suite \\
      --from 2026-11-10 --to 2026-11-20 --source db --walk-forward-folds 2
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.backtest.dataset import export_backtest_bundle  # noqa: E402
from app.backtest.loader import (  # noqa: E402
    load_bars_from_db,
    load_bars_from_parquet,
    load_point_in_time_context_from_db,
)
from app.backtest.models import BacktestConfig  # noqa: E402
from app.backtest.store import save_backtest_run  # noqa: E402
from app.backtest.suite import (  # noqa: E402
    DEFAULT_SLIPPAGE_SWEEP,
    DEFAULT_STRATEGIES,
    WP82SuiteConfig,
    format_wp82_markdown,
    run_wp82_suite,
)
from app.db import get_sessionmaker  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("run_wp82_suite")

DEFAULT_ARCHIVE_DIR = _REPO_ROOT / "data" / "archive"
DEFAULT_OUT_DIR = _REPO_ROOT / "data" / "backtest_exports" / "wp82_suite"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Project Vantage: WP-82 Backtest Suite CLI")
    parser.add_argument("--name", type=str, default="WP-82 NIFTY50 Suite")
    parser.add_argument("--from", dest="date_from", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--to", dest="date_to", required=True, help="End date YYYY-MM-DD")
    parser.add_argument("--capital", type=int, default=100000, help="Initial capital in INR")
    parser.add_argument("--slippage-bps", type=float, default=5.0)
    parser.add_argument("--symbols", type=str, default=None, help="Comma-separated symbol list")
    parser.add_argument("--source", choices=("parquet", "db"), default="parquet")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--database-url", type=str, default=None)
    parser.add_argument(
        "--strategies",
        type=str,
        default=",".join(DEFAULT_STRATEGIES),
        help="Comma-separated strategies to run",
    )
    parser.add_argument(
        "--slippage-sweep",
        type=str,
        default=",".join(str(x) for x in DEFAULT_SLIPPAGE_SWEEP),
        help="Comma-separated slippage bps values",
    )
    parser.add_argument("--walk-forward-folds", type=int, default=4)
    parser.add_argument("--embargo-days", type=int, default=5)
    parser.add_argument("--no-carry-comparison", action="store_true")
    parser.add_argument("--no-ablations", action="store_true")
    parser.add_argument("--adjust-corporate-actions", action="store_true")
    parser.add_argument("--auto-infer-demerger", action="store_true")
    parser.add_argument(
        "--no-survivorship",
        action="store_true",
        help="Disable point-in-time NIFTY 50 survivorship filtering",
    )
    parser.add_argument("--no-news-filter", action="store_true")
    parser.add_argument("--no-earnings-filter", action="store_true")
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of parallel worker processes for independent suite runs (default: 1)",
    )
    parser.add_argument("--load-db-context", action="store_true")
    parser.add_argument("--format", choices=("csv", "parquet", "both"), default="both")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--save-db", action="store_true")
    args = parser.parse_args(argv)

    d_from = date.fromisoformat(args.date_from)
    d_to = date.fromisoformat(args.date_to)
    sym_tuple = (
        tuple(s.strip().upper() for s in args.symbols.split(",") if s.strip())
        if args.symbols
        else None
    )
    strategies = tuple(s.strip() for s in args.strategies.split(",") if s.strip())
    slippage_vals = tuple(float(x.strip()) for x in args.slippage_sweep.split(",") if x.strip())

    session_factory = None
    if args.source == "db" or args.save_db or args.load_db_context:
        if args.database_url:
            eng = create_engine(args.database_url, pool_pre_ping=True)
            session_factory = sessionmaker(bind=eng, expire_on_commit=False)
        else:
            session_factory = get_sessionmaker()

    if args.source == "db":
        assert session_factory is not None
        with session_factory() as session:
            bar_source, warmup_bars = load_bars_from_db(
                session, d_from, d_to, symbols=sym_tuple
            )
    else:
        bar_source, warmup_bars = load_bars_from_parquet(
            args.archive_dir,
            d_from,
            d_to,
            symbols=sym_tuple,
            adjust_corporate_actions=args.adjust_corporate_actions,
            auto_infer_demerger=args.auto_infer_demerger,
        )

    if len(bar_source) == 0:
        log.error("No bars loaded for %s -> %s from source=%s", d_from, d_to, args.source)
        return 2

    context = None
    if args.load_db_context:
        assert session_factory is not None
        with session_factory() as session:
            context = load_point_in_time_context_from_db(
                session, d_from, d_to, symbols=sym_tuple
            )

    base_cfg = BacktestConfig(
        name=args.name,
        strategy="all",
        date_from=d_from,
        date_to=d_to,
        initial_capital_paise=args.capital * 100,
        slippage_bps=Decimal(str(args.slippage_bps)),
        use_news_filter=not args.no_news_filter,
        use_earnings_filter=not args.no_earnings_filter,
        symbols=sym_tuple,
    )
    suite_cfg = WP82SuiteConfig(
        base_config=base_cfg,
        strategies=strategies,
        include_carry_comparison=not args.no_carry_comparison,
        include_ablations=not args.no_ablations,
        slippage_bps_values=slippage_vals,
        walk_forward_folds=args.walk_forward_folds,
        embargo_days=args.embargo_days,
        enforce_survivorship=not args.no_survivorship,
        max_workers=max(1, args.workers),
    )

    report = run_wp82_suite(
        suite_cfg,
        bar_source,
        warmup_bars=warmup_bars,
        context=context,
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    if report.primary_result is not None:
        export_backtest_bundle(report.primary_result, args.out_dir, fmt=args.format)
        if args.save_db and session_factory is not None:
            with session_factory() as session:
                save_backtest_run(session, report.primary_result)
                session.commit()

    suite_json_path = args.out_dir / "wp82_suite.json"
    suite_json_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")

    md = format_wp82_markdown(report)
    md_path = args.out_dir / "wp82_backtest_report.md"
    md_path.write_text(md + "\n", encoding="utf-8")

    print(md)
    print("")
    print(f"Saved WP-82 artifacts to {args.out_dir}:")
    print(f"  -> {suite_json_path}")
    print(f"  -> {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
