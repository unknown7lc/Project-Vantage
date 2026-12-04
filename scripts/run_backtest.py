"""Run offline WP-80 backtest simulations, walk-forward validation, and ML exports.

Usage:
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_backtest \\
      --from 2026-11-10 --to 2026-11-20 --source db --analyze --format both
  PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_backtest \\
      --name "2Y NIFTY50 Backtest" --strategy all --from 2024-01-01 --to 2025-12-31 \\
      --archive-dir data/archive --walk-forward-folds 3 --embargo-days 5 --analyze
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from decimal import Decimal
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

from app.backtest.analysis import (  # noqa: E402
    run_parameter_sensitivity,
    run_purged_walk_forward,
)
from app.backtest.dataset import export_backtest_bundle  # noqa: E402
from app.backtest.engine import BacktestEngine  # noqa: E402
from app.backtest.loader import (  # noqa: E402
    load_bars_from_db,
    load_bars_from_parquet,
    load_point_in_time_context_from_db,
)
from app.backtest.models import BacktestConfig, ParameterSensitivity  # noqa: E402
from app.backtest.store import save_backtest_run  # noqa: E402
from app.db import get_sessionmaker  # noqa: E402
from app.trade_dataset import format_summary_report  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("run_backtest")

DEFAULT_ARCHIVE_DIR = _REPO_ROOT / "data" / "archive"
DEFAULT_OUT_DIR = _REPO_ROOT / "data" / "backtest_exports" / "latest"


def _parse_scalar(raw: str) -> Any:
    lowered = raw.strip().lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        return raw


def _parse_overrides(items: list[str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not items:
        return out
    for item in items:
        if "=" not in item:
            raise ValueError(f"Invalid --config-override {item!r}; expected KEY=VALUE")
        k, v = item.split("=", 1)
        out[k.strip()] = _parse_scalar(v)
    return out


def _format_scorecard(result_summary: Any, wf_dict: dict[str, Any] | None = None) -> str:
    s = result_summary
    lines = [
        "PROJECT VANTAGE — WP-80 BACKTEST SCORECARD",
        "=" * 56,
        f"Run ID        : {s.id}",
        f"Name          : {s.name} ({s.strategy})",
        f"Window        : {s.date_from} -> {s.date_to}",
        (
            f"Capital       : INR {s.initial_capital_paise / 100:,.2f} -> "
            f"INR {s.final_equity_paise / 100:,.2f} "
            f"(Net: INR {s.total_pnl_paise / 100:+,.2f})"
        ),
        (
            f"Performance   : CAGR {s.cagr_pct:+.2f}% | Sharpe {s.sharpe_ratio:.2f} | "
            f"Sortino {s.sortino_ratio:.2f} | MaxDD {s.max_drawdown_pct:.2f}%"
        ),
        (
            f"Trades        : {s.total_trades} ({s.winning_trades}W / {s.losing_trades}L, "
            f"Win {s.win_rate_pct:.2f}%, PF {s.profit_factor:.2f}, Exp {s.expectancy_r:+.2f}R)"
        ),
        (
            f"Friction      : Slippage {s.slippage_bps} bps | "
            f"Charges INR {s.taxes_and_charges_paise / 100:,.2f} | Gates Passed: {s.gates_passed}"
        ),
    ]
    if wf_dict is not None:
        lines.extend(
            [
                "",
                "Purged Walk-Forward Validation:",
                (
                    f"  Folds={wf_dict['n_folds']} (embargo={wf_dict['embargo_days']}d), "
                    f"OOS Trades={wf_dict['oos_total_trades']}, "
                    f"OOS Avg Sharpe={wf_dict['oos_avg_sharpe']}, "
                    f"OOS Worst DD={wf_dict['oos_worst_drawdown_pct']}%, "
                    f"OOS Net=INR {wf_dict['oos_total_net_pnl_paise'] / 100:+,.2f}"
                ),
            ]
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Project Vantage: WP-80 Backtest Engine CLI")
    parser.add_argument("--name", type=str, default="Vantage Backtest Run")
    parser.add_argument(
        "--strategy",
        choices=("all", "trend_breakout", "mean_reversion", "earnings_drift"),
        default="all",
    )
    parser.add_argument("--from", dest="date_from", required=True, help="Start date YYYY-MM-DD")
    parser.add_argument("--to", dest="date_to", required=True, help="End date YYYY-MM-DD")
    parser.add_argument("--capital", type=int, default=100000, help="Initial capital in INR")
    parser.add_argument("--slippage-bps", type=float, default=5.0)
    parser.add_argument("--symbols", type=str, default=None, help="Comma-separated symbol list")
    parser.add_argument("--source", choices=("parquet", "db"), default="parquet")
    parser.add_argument("--archive-dir", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--database-url", type=str, default=None)
    parser.add_argument("--no-news-filter", action="store_true")
    parser.add_argument("--no-earnings-filter", action="store_true")
    parser.add_argument(
        "--adjust-corporate-actions",
        action="store_true",
        help="Apply WP-81 corporate-action price/volume adjustments (e.g. TMPV pre-2025-10-14)",
    )
    parser.add_argument(
        "--auto-infer-demerger",
        action="store_true",
        help="Infer demerger price multiplier from ex-date overnight gap when adjusting bars",
    )
    parser.add_argument(
        "--enforce-survivorship",
        action="store_true",
        help="Restrict new entries each day to point-in-time NIFTY 50 constituents",
    )
    parser.add_argument(
        "--load-db-context",
        action="store_true",
        help="Load zero-lookahead News & Earnings context from Postgres",
    )
    parser.add_argument("--config-override", action="append", default=[])
    parser.add_argument("--sensitivity-param", type=str, default=None)
    parser.add_argument("--sensitivity-values", type=str, default=None)
    parser.add_argument("--walk-forward-folds", type=int, default=0)
    parser.add_argument("--embargo-days", type=int, default=5)
    parser.add_argument("--format", choices=("csv", "parquet", "both"), default="both")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--save-db", action="store_true", help="Persist run summary to Postgres")
    parser.add_argument("--analyze", action="store_true", help="Print ML feature diagnostics")
    args = parser.parse_args()

    d_from = date.fromisoformat(args.date_from)
    d_to = date.fromisoformat(args.date_to)
    sym_tuple = (
        tuple(s.strip().upper() for s in args.symbols.split(",") if s.strip())
        if args.symbols
        else None
    )
    overrides = _parse_overrides(args.config_override)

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

    context = None
    if args.load_db_context:
        assert session_factory is not None
        with session_factory() as session:
            context = load_point_in_time_context_from_db(
                session, d_from, d_to, symbols=sym_tuple
            )

    if len(bar_source) == 0:
        log.error("No bars loaded for %s -> %s from source=%s", d_from, d_to, args.source)
        sys.exit(2)

    cfg = BacktestConfig(
        name=args.name,
        strategy=args.strategy,
        date_from=d_from,
        date_to=d_to,
        initial_capital_paise=args.capital * 100,
        slippage_bps=Decimal(str(args.slippage_bps)),
        use_news_filter=not args.no_news_filter,
        use_earnings_filter=not args.no_earnings_filter,
        symbols=sym_tuple,
        config_overrides=overrides,
    )

    sens_list: list[ParameterSensitivity] = []
    if args.sensitivity_param and args.sensitivity_values:
        vals = [_parse_scalar(x) for x in args.sensitivity_values.split(",") if x.strip()]
        num_vals = [float(v) for v in vals]
        sens_list.append(
            run_parameter_sensitivity(
                cfg,
                bar_source,
                args.sensitivity_param,
                num_vals,
                warmup_bars=warmup_bars,
                context=context,
                enforce_survivorship=args.enforce_survivorship,
            )
        )

    wf_dict: dict[str, Any] | None = None
    if args.walk_forward_folds > 0:
        wf_vals = (
            [float(x) for x in args.sensitivity_values.split(",") if x.strip()]
            if (args.sensitivity_param and args.sensitivity_values)
            else None
        )
        wf_report = run_purged_walk_forward(
            cfg,
            bar_source,
            n_folds=args.walk_forward_folds,
            embargo_days=args.embargo_days,
            param_name=args.sensitivity_param,
            param_values=wf_vals,
            warmup_bars=warmup_bars,
            context=context,
            enforce_survivorship=args.enforce_survivorship,
        )
        wf_dict = wf_report.to_dict()

    engine = BacktestEngine()
    result = engine.run(
        cfg,
        bar_source,
        warmup_bars=warmup_bars,
        context=context,
        sensitivity=sens_list,
        analyze_features=True,
        enforce_survivorship=args.enforce_survivorship,
    )
    bundle = export_backtest_bundle(result, args.out_dir, fmt=args.format)
    if wf_dict is not None:
        wf_path = Path(args.out_dir) / "walk_forward.json"
        wf_path.write_text(json.dumps(wf_dict, indent=2) + "\n", encoding="utf-8")
        bundle["files"].append(str(wf_path))

    if args.save_db:
        assert session_factory is not None
        with session_factory() as session:
            save_backtest_run(session, result)
            session.commit()
        log.info("Saved backtest run %s to database", result.summary.id)

    print(_format_scorecard(result.summary, wf_dict))
    print("")
    print(format_summary_report(result.dataset_summary))
    if args.analyze:
        print("")
        print("Feature Diagnostics & Meta-Model Summary:")
        print(json.dumps(result.feature_analysis, indent=2))
    print("")
    print(
        f"Exported backtest bundle ({bundle['counts']['trades']} trades, "
        f"{bundle['counts']['orders']} orders, {bundle['counts']['decisions']} decisions):"
    )
    for fpath in bundle["files"]:
        print(f"  -> {fpath}")


if __name__ == "__main__":
    main()
