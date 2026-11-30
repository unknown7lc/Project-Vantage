"""Comprehensive tests for WP-80 Backtest Engine, loaders, walk-forward, analysis & CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq

from app.archive.models import HistoricalBar
from app.archive.storage import save_bars_parquet
from app.backtest.analysis import (
    analyze_trade_features,
    compare_backtest_vs_paper,
    run_parameter_sensitivity,
    run_purged_walk_forward,
)
from app.backtest.dataset import export_backtest_bundle
from app.backtest.engine import BacktestEngine
from app.backtest.loader import (
    IndexedBarSource,
    PointInTimeContext,
    expand_5m_bar_to_1m,
    load_bars_from_parquet,
)
from app.backtest.metrics import (
    compute_cagr_pct,
    compute_max_drawdown_pct,
    compute_monte_carlo_bands,
    compute_monthly_returns,
    compute_profit_factor,
    compute_sharpe_ratio,
    compute_sortino_ratio,
)
from app.backtest.models import BacktestConfig, BacktestEquityPoint, dated_fee_schedule
from app.bars import aggregate_5m
from app.market_clock import IST, is_trading_day
from app.paper.fills import Bar
from app.risk.models import NewsScoreItem
from app.trade_dataset import DECISION_COLUMNS, ORDER_COLUMNS, TRADE_COLUMNS

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _build_warmup_and_breakout_bars(
    symbol: str,
    sim_date: date,
    *,
    num_days: int = 1,
) -> tuple[dict[str, list[Bar]], IndexedBarSource, list[date]]:
    """Create >= 115 warmup 5m bars + deterministic breakout 1m bars over `num_days` sessions."""
    # Two prior trading days of 5m bars (150 bars -> converged IndicatorCalculator)
    warmup_dates: list[date] = []
    probe = sim_date - timedelta(days=1)
    while len(warmup_dates) < 2:
        if is_trading_day(probe):
            warmup_dates.append(probe)
        probe -= timedelta(days=1)
    warmup_dates.sort()

    warmup_5m: list[Bar] = []
    base = Decimal("2000.00")
    step = 0
    for d in warmup_dates:
        start = datetime.combine(d, time(9, 15), tzinfo=IST)
        for i in range(75):
            # Gentle uptrend so EMA(9) > EMA(21) without breaking above 2018.00 resistance
            px = base + Decimal(step % 30) * Decimal("0.50")
            warmup_5m.append(
                Bar(
                    ts=start + timedelta(minutes=5 * i),
                    open=px,
                    high=px + Decimal("2.00"),
                    low=px - Decimal("1.50"),
                    close=px + Decimal("0.50"),
                    volume=10000,
                )
            )
            step += 1

    # Ensure last 20 warmup bars align EMA9 >= EMA21 cleanly and sit near ~2015
    warmup_5m = warmup_5m[:-20]
    last_d = warmup_dates[-1]
    last_start = datetime.combine(last_d, time(13, 50), tzinfo=IST)
    for idx in range(20):
        px = Decimal("2005.00") + Decimal(idx) * Decimal("0.50")
        warmup_5m.append(
            Bar(
                ts=last_start + timedelta(minutes=5 * idx),
                open=px,
                high=px + Decimal("1.50"),
                low=px - Decimal("1.00"),
                close=px + Decimal("0.50"),
                volume=10000,
            )
        )

    sim_dates: list[date] = []
    cur = sim_date
    while len(sim_dates) < num_days:
        if is_trading_day(cur):
            sim_dates.append(cur)
        cur += timedelta(days=1)

    sim_1m: list[tuple[str, Bar]] = []
    for sd in sim_dates:
        s_open = datetime.combine(sd, time(9, 15), tzinfo=IST)
        for slot in range(75):  # 75 5-minute slots in NSE session
            slot_ts = s_open + timedelta(minutes=5 * slot)
            if slot < 7:
                # Before 09:50 (opening filter window): quiet consolidation <= 2015
                b5 = Bar(
                    ts=slot_ts,
                    open=Decimal("2010.00"),
                    high=Decimal("2014.00"),
                    low=Decimal("2008.00"),
                    close=Decimal("2012.00"),
                    volume=10000,
                )
            elif slot == 7:
                # 09:50-09:55 IST: decisive breakout (> Donchian ~2016.00, top-25% close, 2.5x vol)
                b5 = Bar(
                    ts=slot_ts,
                    open=Decimal("2013.00"),
                    high=Decimal("2035.00"),
                    low=Decimal("2012.00"),
                    close=Decimal("2034.00"),
                    volume=30000,
                )
            elif slot < 12:
                # 09:55-10:20 IST: steady follow-through pulling limit fill then hitting +2R target
                b5 = Bar(
                    ts=slot_ts,
                    open=Decimal("2033.00"),
                    high=Decimal("2125.00") if slot >= 9 else Decimal("2042.00"),
                    low=Decimal("2030.00"),
                    close=Decimal("2040.00"),
                    volume=12000,
                )
            else:
                b5 = Bar(
                    ts=slot_ts,
                    open=Decimal("2040.00"),
                    high=Decimal("2042.00"),
                    low=Decimal("2038.00"),
                    close=Decimal("2040.00"),
                    volume=8000,
                )
            for m_bar in expand_5m_bar_to_1m(b5):
                sim_1m.append((symbol, m_bar))

    return {symbol: warmup_5m}, IndexedBarSource(sim_1m), sim_dates


def test_expand_5m_to_1m_reconstructs_exact_5m_ohlcv() -> None:
    ts = datetime(2026, 2, 20, 10, 0, tzinfo=IST)
    bullish = Bar(
        ts=ts,
        open=Decimal("100.00"),
        high=Decimal("105.00"),
        low=Decimal("98.00"),
        close=Decimal("104.00"),
        volume=10003,
    )
    bearish = Bar(
        ts=ts + timedelta(minutes=5),
        open=Decimal("104.00"),
        high=Decimal("106.50"),
        low=Decimal("97.25"),
        close=Decimal("99.00"),
        volume=5004,
    )
    bull_1m = expand_5m_bar_to_1m(bullish)
    bear_1m = expand_5m_bar_to_1m(bearish)
    assert len(bull_1m) == 5
    assert len(bear_1m) == 5
    assert aggregate_5m(bull_1m) == [bullish]
    assert aggregate_5m(bear_1m) == [bearish]


def test_backtest_same_code_path_entries_exits_and_dated_fees() -> None:
    pre_march = date(2026, 2, 20)
    post_march = date(2026, 3, 10)
    assert dated_fee_schedule(pre_march).exchange_txn_rate == Decimal("0.0000297")
    assert dated_fee_schedule(post_march).exchange_txn_rate == Decimal("0.0000307")

    warmup_pre, src_pre, _ = _build_warmup_and_breakout_bars("RELIANCE", pre_march)
    warmup_post, src_post, _ = _build_warmup_and_breakout_bars("RELIANCE", post_march)

    engine = BacktestEngine()
    res_pre = engine.run(
        BacktestConfig(
            name="Pre-Mar Fee Check",
            strategy="trend_breakout",
            date_from=pre_march,
            date_to=pre_march,
            config_overrides={"strategy.fusion.min_agreement_families": 2},
            monte_carlo_iterations=50,
            gate_min_trades=1,
        ),
        src_pre,
        warmup_bars=warmup_pre,
    )
    res_post = engine.run(
        BacktestConfig(
            name="Post-Mar Fee Check",
            strategy="trend_breakout",
            date_from=post_march,
            date_to=post_march,
            config_overrides={"strategy.fusion.min_agreement_families": 2},
            monte_carlo_iterations=50,
            gate_min_trades=1,
        ),
        src_post,
        warmup_bars=warmup_post,
    )

    assert res_pre.summary.total_trades >= 1
    assert res_post.summary.total_trades >= 1
    assert res_pre.summary.taxes_and_charges_paise < res_post.summary.taxes_and_charges_paise

    # Entry fills strictly on next minute (>= 09:55:00 IST), never during the 09:50-09:55 signal bar
    first_trade = res_pre.trade_log[0]
    assert first_trade.symbol == "RELIANCE"
    assert first_trade.side == "BUY"
    assert datetime.fromisoformat(first_trade.entry_date) >= datetime(
        2026, 2, 20, 9, 55, tzinfo=IST
    )
    assert first_trade.exit_reason in ("TARGET_HIT", "EOD_SQUAREOFF")
    assert res_pre.summary.total_pnl_paise == (
        res_pre.summary.final_equity_paise - res_pre.summary.initial_capital_paise
    )


def test_backtest_feature_schema_parity_and_bundle_export(tmp_path: Path) -> None:
    sim_date = date(2026, 2, 20)
    warmup, src, _ = _build_warmup_and_breakout_bars("RELIANCE", sim_date)
    engine = BacktestEngine()
    result = engine.run(
        BacktestConfig(
            name="Dataset Parity Test",
            strategy="trend_breakout",
            date_from=sim_date,
            date_to=sim_date,
            monte_carlo_iterations=100,
        ),
        src,
        warmup_bars=warmup,
    )

    assert len(result.trade_features) >= 1
    t_row = result.trade_features[0]
    assert tuple(t_row.keys()) == TRADE_COLUMNS
    assert t_row["mode"] == "BACKTEST"
    assert t_row["entry_indicators_warmed_up"] is True
    assert t_row["entry_rsi_14"] is not None
    assert t_row["entry_atr_14"] is not None
    assert t_row["mfe_paise"] >= 0
    assert t_row["mae_paise"] <= 0
    assert t_row["decision_risk_gate_result"] == "PASSED"

    assert len(result.order_rows) >= 2
    assert tuple(result.order_rows[0].keys()) == ORDER_COLUMNS
    assert len(result.decision_rows) >= 1
    assert tuple(result.decision_rows[0].keys()) == DECISION_COLUMNS

    bundle = export_backtest_bundle(result, tmp_path / "bt_export", fmt="both")
    assert bundle["counts"]["trades"] == len(result.trade_features)
    assert (tmp_path / "bt_export" / "trades_features.csv").exists()
    assert (tmp_path / "bt_export" / "trades_features.parquet").exists()
    assert (tmp_path / "bt_export" / "orders_ledger.parquet").exists()
    assert (tmp_path / "bt_export" / "decisions_journal.parquet").exists()
    assert (tmp_path / "bt_export" / "summary.json").exists()
    assert (tmp_path / "bt_export" / "backtest_detail.json").exists()
    assert (tmp_path / "bt_export" / "feature_analysis.json").exists()

    pq_trades = pq.read_table(tmp_path / "bt_export" / "trades_features.parquet")
    assert pq_trades.num_rows == len(result.trade_features)
    detail_json = json.loads((tmp_path / "bt_export" / "backtest_detail.json").read_text())
    assert detail_json["id"] == result.summary.id


def test_point_in_time_news_shock_blocks_without_lookahead() -> None:
    sim_date = date(2026, 2, 20)
    warmup, src, _ = _build_warmup_and_breakout_bars("RELIANCE", sim_date)
    engine = BacktestEngine()

    # Future negative news (11:00 IST) must NOT affect the 09:55 IST breakout decision
    future_news = PointInTimeContext(
        news_scores=[
            NewsScoreItem(
                ticker="RELIANCE",
                timestamp=datetime(2026, 2, 20, 11, 0, tzinfo=IST),
                sentiment_score=-0.90,
                sentiment_label="BEARISH",
                materiality="HIGH",
                materiality_score=0.95,
                headline="Adverse regulatory notice released later",
            )
        ]
    )
    res_future = engine.run(
        BacktestConfig(
            name="Future News No Lookahead",
            strategy="trend_breakout",
            date_from=sim_date,
            date_to=sim_date,
            monte_carlo_iterations=20,
        ),
        src,
        warmup_bars=warmup,
        context=future_news,
    )
    assert res_future.summary.total_trades >= 1

    # Past negative news (09:40 IST) MUST trigger Gate RC-10 / Fusion block at 09:55 IST
    past_news = PointInTimeContext(
        news_scores=[
            NewsScoreItem(
                ticker="RELIANCE",
                timestamp=datetime(2026, 2, 20, 9, 40, tzinfo=IST),
                sentiment_score=-0.90,
                sentiment_label="BEARISH",
                materiality="HIGH",
                materiality_score=0.95,
                headline="Adverse plant shutdown before breakout",
            )
        ]
    )
    res_past = engine.run(
        BacktestConfig(
            name="Past News Shock Block",
            strategy="trend_breakout",
            date_from=sim_date,
            date_to=sim_date,
            monte_carlo_iterations=20,
        ),
        src,
        warmup_bars=warmup,
        context=past_news,
    )
    assert res_past.summary.total_trades == 0
    assert any(d["risk_gate_result"] == "BLOCKED" for d in res_past.decision_rows)


def test_metrics_monte_carlo_sensitivity_walk_forward_and_feature_analysis() -> None:
    eq_pts = [
        BacktestEquityPoint("2024-01-02", 10_000_000, 10_000_000, 0.0),
        BacktestEquityPoint("2024-02-01", 10_500_000, 10_100_000, 0.0),
        BacktestEquityPoint("2024-03-01", 10_200_000, 10_200_000, -2.86),
        BacktestEquityPoint("2025-01-02", 12_000_000, 11_000_000, 0.0),
    ]
    cagr = compute_cagr_pct(10_000_000, 12_000_000, date(2024, 1, 2), date(2025, 1, 2))
    assert cagr == 19.96  # 2024 leap year (366 days)
    rets = [0.01, -0.005, 0.015, 0.008, -0.003]
    assert compute_sharpe_ratio(rets) > 0
    assert compute_sortino_ratio(rets) > 0
    assert compute_max_drawdown_pct(eq_pts) == -2.86
    assert compute_profit_factor([50000, -20000, 30000]) == 4.0
    assert len(compute_monthly_returns(eq_pts, 10_000_000)) == 4

    mc = compute_monte_carlo_bands([40000, -15000, 25000, 10000], 10_000_000, iterations=200)
    assert len(mc) >= 2
    for b in mc:
        assert b.p05_paise <= b.p25_paise <= b.p50_paise <= b.p75_paise <= b.p95_paise

    # Sensitivity & Purged Walk-Forward on a multi-day synthetic breakout stream
    start_d = date(2026, 2, 2)
    warmup, src, sim_dates = _build_warmup_and_breakout_bars("RELIANCE", start_d, num_days=12)
    base_cfg = BacktestConfig(
        name="WF Suite",
        strategy="trend_breakout",
        date_from=sim_dates[0],
        date_to=sim_dates[-1],
        monte_carlo_iterations=20,
    )
    sens = run_parameter_sensitivity(
        base_cfg,
        src,
        "strategy.trend_breakout.volume_multiplier",
        [1.5, 2.0],
        warmup_bars=warmup,
    )
    assert len(sens.values) == 2

    wf = run_purged_walk_forward(
        base_cfg,
        src,
        n_folds=2,
        embargo_days=2,
        param_name="strategy.trend_breakout.volume_multiplier",
        param_values=[1.5, 2.0],
        warmup_bars=warmup,
    )
    assert wf.n_folds >= 1
    for fold in wf.folds:
        assert date.fromisoformat(fold.test_from) > date.fromisoformat(fold.train_to)
        assert fold.embargo_days >= 2

    # Insufficient sample guard (< 40 trades)
    small_analysis = analyze_trade_features(
        [
            {
                "is_win": 1,
                "realized_pnl_paise": 10000,
                "r_multiple": 1.0,
                "exit_reason": "TARGET_HIT",
                "mfe_paise": 15000,
                "mae_paise": -2000,
                "entry_indicators_warmed_up": True,
                "entry_rsi_14": 60.0,
                "entry_volume_ratio": 2.1,
                "entry_dist_from_vwap_pct": 0.4,
                "entry_atr_pct": 0.6,
                "entry_ema_spread_pct": 0.3,
                "decision_confidence": 0.8,
            }
        ],
        [{"risk_gate_result": "BLOCKED", "strategy": "trend_breakout"}],
    )
    assert small_analysis["walk_forward_meta_model"]["status"] == "insufficient_samples"

    # Full >= 50 sample meta-model training + WP-84 parity check
    synthetic_rows = []
    for i in range(60):
        is_win = 1 if i % 3 != 0 else 0
        synthetic_rows.append(
            {
                "entry_date_ist": f"2026-02-{(i % 5) + 10:02d}",
                "is_win": is_win,
                "realized_pnl_paise": 50000 if is_win else -25000,
                "fees_paise": 5000,
                "r_multiple": 1.8 if is_win else -1.0,
                "exit_reason": "TARGET_HIT" if is_win else "STOP_LOSS",
                "entry_slippage_bps": 5.0,
                "mfe_paise": 70000 if is_win else 8000,
                "mae_paise": -5000 if is_win else -26000,
                "entry_indicators_warmed_up": True,
                "entry_rsi_14": 62.0 if is_win else 45.0,
                "entry_volume_ratio": 2.4 if is_win else 1.2,
                "entry_dist_from_vwap_pct": 0.5 if is_win else 1.6,
                "entry_atr_pct": 0.6,
                "entry_ema_spread_pct": 0.4 if is_win else -0.1,
                "decision_confidence": 0.85 if is_win else 0.70,
            }
        )
    full_analysis = analyze_trade_features(synthetic_rows, [])
    meta = full_analysis["walk_forward_meta_model"]
    assert meta["status"] == "ready"
    assert meta["purge_gap_trades"] >= 5
    assert meta["oos_roc_auc"] is not None

    parity = compare_backtest_vs_paper(synthetic_rows[:10], synthetic_rows[10:20])
    assert parity["status"] == "compared"
    assert parity["overlap_days"] == 5
    assert compare_backtest_vs_paper(
        [{"entry_date_ist": "2026-01-01"}], [{"entry_date_ist": "2026-01-02"}]
    )["status"] == "no_overlapping_dates"


def test_parquet_loader_and_cli_end_to_end(tmp_path: Path) -> None:
    sim_date = date(2026, 2, 20)
    warmup, src, _ = _build_warmup_and_breakout_bars("RELIANCE", sim_date)

    archive_dir = tmp_path / "archive"
    all_5m = list(warmup["RELIANCE"]) + src.build_5m_bars_by_symbol()["RELIANCE"]
    hist_5m = [
        HistoricalBar(
            ts=b.ts,
            open=b.open,
            high=b.high,
            low=b.low,
            close=b.close,
            volume=b.volume,
        )
        for b in all_5m
    ]
    save_bars_parquet("RELIANCE", "5m", hist_5m, archive_dir, merge=False)

    loaded_src, loaded_warmup = load_bars_from_parquet(
        archive_dir, sim_date, sim_date, symbols=["RELIANCE"]
    )
    assert len(loaded_warmup["RELIANCE"]) == len(warmup["RELIANCE"])
    assert len(loaded_src) == 75 * 5

    out_dir = tmp_path / "cli_out"
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{REPO_ROOT / 'bot'}:{REPO_ROOT}"
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "scripts.run_backtest",
            "--name",
            "CLI E2E Smoke",
            "--strategy",
            "trend_breakout",
            "--from",
            sim_date.isoformat(),
            "--to",
            sim_date.isoformat(),
            "--archive-dir",
            str(archive_dir),
            "--sensitivity-param",
            "strategy.trend_breakout.volume_multiplier",
            "--sensitivity-values",
            "1.5,1.8",
            "--format",
            "both",
            "--out-dir",
            str(out_dir),
            "--analyze",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert "PROJECT VANTAGE — WP-80 BACKTEST SCORECARD" in proc.stdout
    assert (out_dir / "trades_features.parquet").exists()
    assert (out_dir / "backtest_detail.json").exists()
    assert (out_dir / "feature_analysis.json").exists()
