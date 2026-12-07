"""WP-82: Tests for the multi-strategy backtest suite, ablations, carry comparison & CLI."""

from __future__ import annotations

import importlib.util
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.backtest.data_prep import is_historical_trading_day
from app.backtest.loader import IndexedBarSource
from app.backtest.models import BacktestConfig
from app.backtest.suite import WP82SuiteConfig, format_wp82_markdown, run_wp82_suite
from app.market_clock import IST
from app.models import Base, Candle5m
from app.paper.fills import Bar

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "run_wp82_suite.py"
_SPEC = importlib.util.spec_from_file_location("run_wp82_suite", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
run_wp82_suite_cli = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(run_wp82_suite_cli)


def _build_synthetic_history(
    start_date: date, n_days: int
) -> tuple[IndexedBarSource, dict[str, list[Bar]], list[date]]:
    trading_days: list[date] = []
    cur = start_date
    while len(trading_days) < n_days:
        if is_historical_trading_day(cur):
            trading_days.append(cur)
        cur += timedelta(days=1)

    warmup_day = trading_days[0] - timedelta(days=1)
    while not is_historical_trading_day(warmup_day):
        warmup_day -= timedelta(days=1)

    warmup_bars: dict[str, list[Bar]] = {"RELIANCE": []}
    w_start = datetime.combine(warmup_day, time(9, 15), tzinfo=IST)
    for i in range(60):
        px = Decimal("2000.00") + Decimal(i % 5) * Decimal("0.50")
        warmup_bars["RELIANCE"].append(
            Bar(
                ts=w_start + timedelta(minutes=5 * i),
                open=px,
                high=px + Decimal("1.00"),
                low=px - Decimal("0.50"),
                close=px + Decimal("0.50"),
                volume=10000,
            )
        )

    sim_pairs: list[tuple[str, Bar]] = []
    for d in trading_days:
        s_open = datetime.combine(d, time(9, 15), tzinfo=IST)
        for m in range(20):
            px = Decimal("2003.00") + Decimal(m) * Decimal("0.50")
            sim_pairs.append(
                (
                    "RELIANCE",
                    Bar(
                        ts=s_open + timedelta(minutes=m),
                        open=px,
                        high=px + Decimal("1.50"),
                        low=px - Decimal("0.50"),
                        close=px + Decimal("1.00"),
                        volume=25000,
                    ),
                )
            )
    return IndexedBarSource(sim_pairs), warmup_bars, trading_days


def test_wp82_suite_runs_matrix_carry_ablations_and_walk_forward() -> None:
    bar_source, warmup_bars, days = _build_synthetic_history(date(2025, 1, 6), 6)
    base_cfg = BacktestConfig(
        name="Test Suite",
        strategy="all",
        date_from=days[0],
        date_to=days[-1],
        symbols=("RELIANCE",),
        monte_carlo_iterations=20,
    )
    suite_cfg = WP82SuiteConfig(
        base_config=base_cfg,
        strategies=("all", "trend_breakout"),
        slippage_bps_values=(0.0, 5.0, 10.0),
        parameter_sweeps={"strategy.trend_breakout.volume_multiplier": (1.4, 1.8)},
        walk_forward_folds=2,
        embargo_days=1,
        enforce_survivorship=True,
    )
    report = run_wp82_suite(suite_cfg, bar_source, warmup_bars=warmup_bars)
    payload = report.to_dict()
    assert json.dumps(payload)  # JSON-serializable

    assert set(payload["strategy_runs"].keys()) == {"all", "trend_breakout"}
    assert set(payload["carry_comparison"].keys()) == {"intraday_squareoff", "carry_to_swing"}
    assert set(payload["ablations"].keys()) == {
        "no_news_filter",
        "no_earnings_filter",
        "no_survivorship",
    }
    assert len(payload["slippage_sensitivity"]["values"]) == 3
    assert len(payload["parameter_sensitivities"]) == 1
    assert payload["walk_forward"] is not None
    assert payload["walk_forward"]["n_folds"] >= 1

    md = format_wp82_markdown(report)
    assert "WP-82 Backtest Suite" in md
    assert "Strategy Matrix" in md
    assert "Intraday Square-Off vs Carry-to-Swing (D-020)" in md
    assert "Friction Sensitivity" in md


def test_wp82_suite_skips_walk_forward_gracefully_on_short_window() -> None:
    bar_source, warmup_bars, days = _build_synthetic_history(date(2025, 1, 6), 2)
    base_cfg = BacktestConfig(
        name="Short Suite",
        strategy="all",
        date_from=days[0],
        date_to=days[-1],
        symbols=("RELIANCE",),
        monte_carlo_iterations=0,
    )
    suite_cfg = WP82SuiteConfig(
        base_config=base_cfg,
        strategies=("all",),
        include_carry_comparison=False,
        include_ablations=False,
        slippage_bps_values=(5.0,),
        parameter_sweeps={},
        walk_forward_folds=4,
    )
    report = run_wp82_suite(suite_cfg, bar_source, warmup_bars=warmup_bars)
    assert report.walk_forward is not None
    assert report.walk_forward["status"] == "skipped"


def test_wp82_suite_cli_db_source_writes_outputs(tmp_path: Path) -> None:
    db_path = tmp_path / "wp82.db"
    db_url = f"sqlite:///{db_path}"
    eng = create_engine(db_url)
    Base.metadata.create_all(bind=eng)
    sf = sessionmaker(bind=eng, expire_on_commit=False)

    d_warm = date(2025, 1, 6)
    d_sim = date(2025, 1, 7)
    with sf() as s:
        for d in (d_warm, d_sim):
            start = datetime.combine(d, time(9, 15), tzinfo=IST)
            for i in range(6):
                px = Decimal("2000.00") + Decimal(i) * Decimal("1.00")
                s.add(
                    Candle5m(
                        symbol="RELIANCE",
                        ts=start + timedelta(minutes=5 * i),
                        open=px,
                        high=px + Decimal("1.00"),
                        low=px - Decimal("0.50"),
                        close=px + Decimal("0.50"),
                        volume=10000,
                    )
                )
        s.commit()

    out_dir = tmp_path / "wp82_out"
    code = run_wp82_suite_cli.main(
        [
            "--from",
            d_sim.isoformat(),
            "--to",
            d_sim.isoformat(),
            "--source",
            "db",
            "--database-url",
            db_url,
            "--strategies",
            "all",
            "--slippage-sweep",
            "5,10",
            "--walk-forward-folds",
            "0",
            "--no-carry-comparison",
            "--no-ablations",
            "--format",
            "csv",
            "--out-dir",
            str(out_dir),
        ]
    )
    assert code == 0
    assert (out_dir / "wp82_suite.json").exists()
    assert (out_dir / "wp82_backtest_report.md").exists()
    assert (out_dir / "summary.json").exists()


def test_wp82_suite_parallel_workers_matches_serial() -> None:
    bar_source, warmup_bars, days = _build_synthetic_history(date(2025, 1, 6), 4)
    base_cfg = BacktestConfig(
        name="Parallel Parity",
        strategy="all",
        date_from=days[0],
        date_to=days[-1],
        symbols=("RELIANCE",),
        use_news_filter=False,
        use_earnings_filter=False,
        monte_carlo_iterations=10,
    )
    serial = run_wp82_suite(
        WP82SuiteConfig(
            base_config=base_cfg,
            strategies=("all", "trend_breakout"),
            slippage_bps_values=(0.0, 5.0),
            parameter_sweeps={"strategy.trend_breakout.volume_multiplier": (1.4, 1.8)},
            walk_forward_folds=0,
            max_workers=1,
        ),
        bar_source,
        warmup_bars=warmup_bars,
    ).to_dict()
    parallel = run_wp82_suite(
        WP82SuiteConfig(
            base_config=base_cfg,
            strategies=("all", "trend_breakout"),
            slippage_bps_values=(0.0, 5.0),
            parameter_sweeps={"strategy.trend_breakout.volume_multiplier": (1.4, 1.8)},
            walk_forward_folds=0,
            max_workers=2,
        ),
        bar_source,
        warmup_bars=warmup_bars,
    ).to_dict()
    def _strip_ids(obj: object) -> object:
        if isinstance(obj, dict):
            return {k: _strip_ids(v) for k, v in obj.items() if k != "id"}
        if isinstance(obj, list):
            return [_strip_ids(v) for v in obj]
        return obj

    for key in (
        "headline_summary",
        "strategy_runs",
        "carry_comparison",
        "ablations",
        "slippage_sensitivity",
        "parameter_sensitivities",
    ):
        assert _strip_ids(parallel[key]) == _strip_ids(serial[key])
