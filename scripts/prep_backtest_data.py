"""WP-81: CLI for auditing Parquet archive readiness, holidays, and NIFTY 50 survivorship.

Usage:
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.prep_backtest_data \\
      --from 2024-01-01 --to 2025-12-31 --archive-dir data/archive
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.prep_backtest_data \\
      --from 2024-01-01 --to 2025-12-31 --show-members-on 2024-06-03 --no-fail
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.backtest.data_prep import (  # noqa: E402
    audit_archive_readiness,
    format_archive_audit_report,
    nifty50_members_on,
)

DEFAULT_ARCHIVE_DIR = _REPO_ROOT / "data" / "archive"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Project Vantage: WP-81 Backtest Archive & Survivorship Prep"
    )
    parser.add_argument("--from", dest="date_from", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--to", dest="date_to", required=True, help="End date YYYY-MM-DD")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--interval", choices=("1m", "5m"), default="1m")
    parser.add_argument("--symbols", type=str, default=None, help="Comma-separated symbol list")
    parser.add_argument("--cliff-threshold-pct", type=float, default=25.0)
    parser.add_argument(
        "--include-historical-members",
        action="store_true",
        help="Include removed NIFTY 50 symbols active in [from, to] when --symbols omitted",
    )
    parser.add_argument(
        "--show-members-on",
        type=str,
        default=None,
        help="Optional YYYY-MM-DD date to print point-in-time NIFTY 50 members",
    )
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON report output")
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Always exit 0 even when archive gaps or cliffs are found",
    )
    args = parser.parse_args(argv)

    d_from = date.fromisoformat(args.date_from)
    d_to = date.fromisoformat(args.date_to)
    sym_tuple = (
        tuple(s.strip().upper() for s in args.symbols.split(",") if s.strip())
        if args.symbols
        else None
    )

    report = audit_archive_readiness(
        args.archive_dir,
        d_from,
        d_to,
        symbols=sym_tuple,
        interval=args.interval,
        cliff_threshold_pct=args.cliff_threshold_pct,
        include_historical_members=args.include_historical_members,
    )
    print(format_archive_audit_report(report))

    if args.show_members_on:
        as_of = date.fromisoformat(args.show_members_on)
        members = sorted(nifty50_members_on(as_of))
        print("")
        print(f"NIFTY 50 members on {as_of.isoformat()} ({len(members)}):")
        print(", ".join(members))

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")

    if not report.ready and not args.no_fail:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
