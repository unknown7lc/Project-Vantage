"""WP-70: CLI for Project Vantage burn-in monitoring & weekly review reports.

Usage:
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.burnin_review --days 7
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.burnin_review \\
      --since 2026-11-24 --until 2026-11-30 \\
      --out-md docs/reports/burnin_week1.md \\
      --export-dataset-dir data/burnin_exports/week1
"""

from __future__ import annotations

import argparse
import json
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

from app.burnin_report import (  # noqa: E402
    build_burnin_report,
    format_burnin_markdown,
    format_burnin_telegram,
)
from app.db import get_sessionmaker  # noqa: E402
from app.telegram_client import send_telegram_message  # noqa: E402
from app.trade_dataset import export_trade_bundle  # noqa: E402


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Project Vantage: WP-70 Burn-In Weekly Review")
    parser.add_argument("--profile", type=str, default="default")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--since", type=str, default=None, help="Start IST date YYYY-MM-DD")
    parser.add_argument("--until", type=str, default=None, help="End IST date YYYY-MM-DD")
    parser.add_argument("--database-url", type=str, default=None)
    parser.add_argument("--out-md", type=Path, default=None, help="Write Markdown report to path")
    parser.add_argument("--out-json", type=Path, default=None, help="Write JSON report to path")
    parser.add_argument(
        "--export-dataset-dir",
        type=Path,
        default=None,
        help="Optional directory to export CSV/Parquet trade dataset bundle",
    )
    parser.add_argument(
        "--send-telegram",
        action="store_true",
        help="Send compact burn-in digest to Telegram",
    )
    args = parser.parse_args(argv)

    d_since = date.fromisoformat(args.since) if args.since else None
    d_until = date.fromisoformat(args.until) if args.until else None
    if d_since is not None and d_until is not None and d_since > d_until:
        parser.error(f"--since ({d_since}) cannot be after --until ({d_until})")

    if args.database_url:
        eng = create_engine(args.database_url, pool_pre_ping=True)
        session_factory = sessionmaker(bind=eng, expire_on_commit=False)
    else:
        session_factory = get_sessionmaker()

    with session_factory() as session:
        try:
            report = build_burnin_report(
                session,
                profile_id=args.profile,
                since=d_since,
                until=d_until,
                days=args.days,
            )
        except ValueError as exc:
            parser.error(str(exc))
        markdown = format_burnin_markdown(report)

        if args.out_md is not None:
            args.out_md.parent.mkdir(parents=True, exist_ok=True)
            args.out_md.write_text(markdown + "\n", encoding="utf-8")

        if args.out_json is not None:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        if args.export_dataset_dir is not None:
            export_trade_bundle(
                session,
                args.export_dataset_dir,
                fmt="both",
                profile_id=args.profile,
                since=date.fromisoformat(report["since"]),
                until=date.fromisoformat(report["until"]),
            )

    if args.send_telegram:
        send_telegram_message(format_burnin_telegram(report))

    print(markdown)


if __name__ == "__main__":
    main()
