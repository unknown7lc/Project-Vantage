"""WP-84: CLI for generating the formal Go/No-Go review from WP-82 & WP-70 artifacts.

Usage:
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.gonogo_review \\
      --suite-json data/backtest_exports/wp82_suite/wp82_suite.json \\
      --out-md docs/reports/wp84_gonogo_latest.md --no-fail
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.backtest.gonogo import (  # noqa: E402
    GoNoGoThresholds,
    evaluate_gonogo,
    format_gonogo_markdown,
)
from app.burnin_report import build_burnin_report  # noqa: E402
from app.trade_dataset import build_trades_dataset  # noqa: E402


def _read_trades_csv(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return [
            {k: (v if v != "" else None) for k, v in row.items()}
            for row in csv.DictReader(fh)
        ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Project Vantage: WP-84 Go/No-Go Review CLI")
    parser.add_argument("--suite-json", type=Path, default=None, help="Path to wp82_suite.json")
    parser.add_argument(
        "--backtest-dir",
        type=Path,
        default=None,
        help="Path to WP-80/WP-82 export dir (alternative to --suite-json)",
    )
    parser.add_argument("--backtest-trades-csv", type=Path, default=None)
    parser.add_argument("--paper-trades-csv", type=Path, default=None)
    parser.add_argument("--burnin-json", type=Path, default=None)
    parser.add_argument("--database-url", type=str, default=None)
    parser.add_argument("--profile", type=str, default="default")
    parser.add_argument("--burnin-days", type=int, default=14)
    parser.add_argument("--min-trades", type=int, default=100)
    parser.add_argument("--min-overlap-days", type=int, default=5)
    parser.add_argument("--out-md", type=Path, default=None)
    parser.add_argument("--out-json", type=Path, default=None)
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Always exit 0 even when verdict is NO_GO or CONDITIONAL_NO_GO",
    )
    args = parser.parse_args(argv)

    if args.suite_json is None and args.backtest_dir is None:
        parser.error("Provide either --suite-json or --backtest-dir")

    walk_forward: dict[str, Any] | None = None
    slippage_sensitivity: dict[str, Any] | None = None
    feature_analysis: dict[str, Any] | None = None
    backtest_trades: list[dict[str, Any]] | None = None

    if args.suite_json is not None:
        suite_data = json.loads(args.suite_json.read_text(encoding="utf-8"))
        backtest_summary = suite_data["headline_summary"]
        walk_forward = suite_data.get("walk_forward")
        slippage_sensitivity = suite_data.get("slippage_sensitivity")
        feature_analysis = suite_data.get("feature_analysis")
        sibling_csv = args.suite_json.parent / "trades_features.csv"
        bt_csv = args.backtest_trades_csv or (sibling_csv if sibling_csv.exists() else None)
    else:
        assert args.backtest_dir is not None
        detail_path = args.backtest_dir / "backtest_detail.json"
        backtest_summary = json.loads(detail_path.read_text(encoding="utf-8"))
        wf_path = args.backtest_dir / "walk_forward.json"
        if wf_path.exists():
            walk_forward = json.loads(wf_path.read_text(encoding="utf-8"))
        fa_path = args.backtest_dir / "feature_analysis.json"
        if fa_path.exists():
            feature_analysis = json.loads(fa_path.read_text(encoding="utf-8"))
        sens_list = backtest_summary.get("sensitivity", [])
        for sens in sens_list:
            if sens.get("parameter") == "execution.slippage_model_bps":
                slippage_sensitivity = sens
                break
        default_csv = args.backtest_dir / "trades_features.csv"
        bt_csv = args.backtest_trades_csv or (default_csv if default_csv.exists() else None)

    if bt_csv is not None and bt_csv.exists():
        backtest_trades = _read_trades_csv(bt_csv)

    paper_trades: list[dict[str, Any]] | None = None
    if args.paper_trades_csv is not None:
        paper_trades = _read_trades_csv(args.paper_trades_csv)

    burnin_report: dict[str, Any] | None = None
    if args.burnin_json is not None:
        burnin_report = json.loads(args.burnin_json.read_text(encoding="utf-8"))

    if args.database_url and (paper_trades is None or burnin_report is None):
        eng = create_engine(args.database_url, pool_pre_ping=True)
        sf = sessionmaker(bind=eng, expire_on_commit=False)
        with sf() as session:
            if paper_trades is None:
                paper_trades = build_trades_dataset(session, profile_id=args.profile)
            if burnin_report is None:
                burnin_report = build_burnin_report(
                    session, profile_id=args.profile, days=args.burnin_days
                )

    thresholds = GoNoGoThresholds(
        min_total_trades=args.min_trades,
        min_parity_overlap_days=args.min_overlap_days,
    )
    evaluation = evaluate_gonogo(
        backtest_summary=backtest_summary,
        walk_forward=walk_forward,
        slippage_sensitivity=slippage_sensitivity,
        backtest_trades=backtest_trades,
        paper_trades=paper_trades,
        burnin_report=burnin_report,
        feature_analysis=feature_analysis,
        thresholds=thresholds,
    )

    md = format_gonogo_markdown(evaluation)
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md + "\n", encoding="utf-8")

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(
            json.dumps(evaluation.to_dict(), indent=2) + "\n", encoding="utf-8"
        )

    print(md)
    if args.no_fail:
        return 0
    if evaluation.verdict == "GO":
        return 0
    if evaluation.verdict == "CONDITIONAL_NO_GO":
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
