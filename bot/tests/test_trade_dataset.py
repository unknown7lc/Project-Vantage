"""Tests for bot/app/trade_dataset.py and scripts/export_trade_dataset.py."""

import csv
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.market_clock import IST
from app.models import Base, Candle5m, DecisionJournal, Order, Trade
from app.seed import seed
from app.trade_dataset import (
    DECISION_COLUMNS,
    ORDER_COLUMNS,
    TRADE_COLUMNS,
    build_decisions_dataset,
    build_orders_dataset,
    build_trades_dataset,
    export_trade_bundle,
    summarize_trades,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _seed_candle_history(
    session: Session,
    symbol: str,
    day0: date,
    day1: date,
    day2: date,
) -> list[Candle5m]:
    """Seed >= 150 completed 5m bars strictly before day2 10:00 IST."""
    bars: list[Candle5m] = []
    for day_offset, day in enumerate((day0, day1)):
        start_d = datetime.combine(day, time(9, 15), tzinfo=IST)
        for i in range(75):
            ts = start_d + timedelta(minutes=5 * i)
            px = Decimal("2865.00") + Decimal(day_offset * 15 + i * Decimal("0.20"))
            bars.append(
                Candle5m(
                    symbol=symbol,
                    ts=ts,
                    open=px,
                    high=px + Decimal("2.00"),
                    low=px - Decimal("1.50"),
                    close=px + Decimal("0.50"),
                    volume=10000 + i * 100,
                )
            )

    # First 13 bars on day2: 09:15 .. 10:15 -> bars 09:15..09:55 close <= 10:00 IST
    start_d2 = datetime.combine(day2, time(9, 15), tzinfo=IST)
    for i in range(13):
        ts = start_d2 + timedelta(minutes=5 * i)
        px = Decimal("2900.00") + Decimal(i) * Decimal("0.50")
        bars.append(
            Candle5m(
                symbol=symbol,
                ts=ts,
                open=px,
                high=px + Decimal("2.50"),
                low=px - Decimal("1.00"),
                close=px + Decimal("1.00"),
                volume=12000 + i * 150,
            )
        )
    session.add_all(bars)
    return bars


def _seed_sample_ledger(session: Session) -> tuple[date, date]:
    day0 = date(2026, 11, 17)
    day1 = date(2026, 11, 18)
    day2 = date(2026, 11, 19)
    _seed_candle_history(session, "RELIANCE", day0, day1, day2)

    # Convert to UTC before inserting so SQLite DateTime(timezone=True) matches Postgres TIMESTAMPTZ
    opened_buy = datetime(2026, 11, 19, 10, 0, tzinfo=IST).astimezone(UTC)
    closed_buy = datetime(2026, 11, 19, 10, 20, tzinfo=IST).astimezone(UTC)

    # RELIANCE day2 bars 9..12 (10:00..10:15 IST) have px = 2904.50..2906.00 ->
    # high up to 2908.50, low down to 2903.50. Let's buy @ 2905.00, exit @ 2915.00.
    session.add(
        DecisionJournal(
            id="dec_rel_valid",
            ts=opened_buy - timedelta(minutes=1),
            symbol="RELIANCE",
            strategy="trend_breakout",
            action="ENTER_LONG",
            risk_gate_result="PASSED",
            confidence_score=Decimal("0.84"),
            llm_reasoning="Donchian 20 breakout with 2.1x volume surge",
            profile_id="default",
        )
    )
    # Future decision must NEVER be matched as entry decision
    session.add(
        DecisionJournal(
            id="dec_rel_future",
            ts=opened_buy + timedelta(minutes=5),
            symbol="RELIANCE",
            strategy="trend_breakout",
            action="ENTER_LONG",
            risk_gate_result="PASSED",
            confidence_score=Decimal("0.99"),
            llm_reasoning="Future decision should never leak",
            profile_id="default",
        )
    )
    # Blocked counterfactual decision
    session.add(
        DecisionJournal(
            id="dec_infy_skip",
            ts=datetime(2026, 11, 19, 11, 0, tzinfo=IST).astimezone(UTC),
            symbol="INFY",
            strategy="mean_reversion",
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal("0.42"),
            llm_reasoning="Blocked by RC-03 max open positions",
            profile_id="default",
        )
    )

    # Detached FK orders (mirrors PostgresAccountStore full close)
    session.add_all(
        [
            Order(
                id="default:1",
                profile_id="default",
                position_id=None,
                symbol="RELIANCE",
                side="BUY",
                order_type="MARKET",
                quantity=10,
                price=Decimal("2905.00"),
                status="FILLED",
                strategy="trend_breakout",
                horizon="INTRADAY",
                mode="PAPER",
                placed_at=opened_buy,
                filled_at=opened_buy,
                filled_price=Decimal("2905.00"),
                slippage_bps=Decimal("5.00"),
                fees_paise=400,
            ),
            Order(
                id="default:2",
                profile_id="default",
                position_id=None,
                symbol="RELIANCE",
                side="SELL",
                order_type="LIMIT",
                quantity=10,
                price=Decimal("2915.00"),
                status="FILLED",
                strategy="trend_breakout",
                horizon="INTRADAY",
                mode="PAPER",
                placed_at=closed_buy - timedelta(minutes=2),
                filled_at=closed_buy,
                filled_price=Decimal("2915.00"),
                slippage_bps=Decimal("0.00"),
                fees_paise=420,
            ),
            Order(
                id="default:3",
                profile_id="default",
                position_id=None,
                symbol="INFY",
                side="BUY",
                order_type="MARKET",
                quantity=5,
                price=Decimal("1850.00"),
                status="REJECTED",
                strategy="mean_reversion",
                horizon="INTRADAY",
                mode="PAPER",
                placed_at=datetime(2026, 11, 19, 11, 5, tzinfo=IST).astimezone(UTC),
                reject_reason="INSUFFICIENT_CASH",
            ),
        ]
    )

    # Trade 1: Winning BUY on RELIANCE (gross +10000 paise, fees 820, net 9180)
    session.add(
        Trade(
            id="default:2",
            profile_id="default",
            position_id="default:1",
            symbol="RELIANCE",
            side="BUY",
            quantity=10,
            entry_price=Decimal("2905.00"),
            exit_price=Decimal("2915.00"),
            realized_pnl_paise=9180,
            fees_paise=820,
            r_multiple=Decimal("1.45"),
            strategy="trend_breakout",
            horizon="INTRADAY",
            mode="PAPER",
            exit_reason="TARGET_HIT",
            opened_at=opened_buy,
            closed_at=closed_buy,
        )
    )

    # Trade 2: Losing SELL on TCS with explicit in-trade & post-close excursion bars
    tcs_open = datetime(2026, 11, 19, 13, 45, tzinfo=IST).astimezone(UTC)
    tcs_close = datetime(2026, 11, 19, 14, 0, tzinfo=IST).astimezone(UTC)
    session.add_all(
        [
            Candle5m(
                symbol="TCS",
                ts=datetime(2026, 11, 19, 13, 45, tzinfo=IST),
                open=Decimal("4100.00"),
                high=Decimal("4125.00"),
                low=Decimal("4080.00"),
                close=Decimal("4110.00"),
                volume=5000,
            ),
            Candle5m(
                symbol="TCS",
                ts=datetime(2026, 11, 19, 13, 55, tzinfo=IST),
                open=Decimal("4110.00"),
                high=Decimal("4130.00"),
                low=Decimal("4095.00"),
                close=Decimal("4120.00"),
                volume=6000,
            ),
        ]
    )
    session.add(
        Trade(
            id="default:4",
            profile_id="default",
            position_id="default:2",
            symbol="TCS",
            side="SELL",
            quantity=5,
            entry_price=Decimal("4100.00"),
            exit_price=Decimal("4120.00"),
            realized_pnl_paise=-10500,
            fees_paise=500,
            r_multiple=Decimal("-1.05"),
            strategy="mean_reversion",
            horizon="INTRADAY",
            mode="PAPER",
            exit_reason="STOP_LOSS",
            opened_at=tcs_open,
            closed_at=tcs_close,
        )
    )
    session.commit()
    return day1, day2


def test_build_trades_dataset_point_in_time_no_lookahead_and_mae_mfe(session: Session):
    _seed_sample_ledger(session)
    rows_before = build_trades_dataset(session, profile_id="default")
    assert len(rows_before) == 2

    rel = next(r for r in rows_before if r["symbol"] == "RELIANCE")
    assert rel["gross_pnl_paise"] == 9180 + 820
    assert rel["realized_pnl_paise"] == 9180
    assert rel["fees_paise"] == 820
    assert rel["is_win"] == 1
    assert rel["sector"] == "Energy / Oil & Gas"
    assert rel["entry_hour_bucket"] == "10:00-11:30"
    assert rel["holding_minutes"] == 20.0
    assert rel["entry_order_type"] == "MARKET"
    assert rel["entry_slippage_bps"] == 5.0
    assert rel["exit_order_type"] == "LIMIT"
    assert rel["decision_id"] == "dec_rel_valid"
    assert rel["decision_confidence"] == 0.84
    assert rel["entry_indicators_warmed_up"] is True
    assert rel["entry_ema_fast"] is not None
    assert rel["entry_rsi_14"] is not None
    assert rel["entry_vwap"] is not None

    # SELL trade on TCS: entry 4100, min_low 4080 -> MFE = +20 * 5 * 100 = +10000;
    # max_high 4130 -> MAE = -30 * 5 * 100 = -15000.
    tcs = next(r for r in rows_before if r["symbol"] == "TCS")
    assert tcs["mfe_paise"] == 10000
    assert tcs["mae_paise"] == -15000
    assert tcs["excursion_bars_count"] == 2
    assert tcs["entry_indicators_warmed_up"] is False

    # Inject a massive post-exit spike on RELIANCE -> entry indicators MUST stay identical!
    session.add(
        Candle5m(
            symbol="RELIANCE",
            ts=datetime(2026, 11, 19, 10, 25, tzinfo=IST),
            open=Decimal("3500.00"),
            high=Decimal("3900.00"),
            low=Decimal("3400.00"),
            close=Decimal("3850.00"),
            volume=999999,
        )
    )
    session.commit()

    rows_after = build_trades_dataset(session, profile_id="default")
    rel_after = next(r for r in rows_after if r["symbol"] == "RELIANCE")
    for field in (
        "entry_ema_fast",
        "entry_ema_slow",
        "entry_rsi_14",
        "entry_atr_14",
        "entry_vwap",
        "entry_volume_ratio",
        "mfe_paise",
        "mae_paise",
    ):
        assert rel_after[field] == rel[field]


def test_summarize_trades_and_breakdowns(session: Session):
    _seed_sample_ledger(session)
    trades = build_trades_dataset(session)
    orders = build_orders_dataset(session)
    decisions = build_decisions_dataset(session)
    summary = summarize_trades(trades, orders, decisions)

    assert summary["total_trades"] == 2
    assert summary["wins"] == 1
    assert summary["losses"] == 1
    assert summary["win_rate_pct"] == 50.0
    assert summary["total_net_pnl_paise"] == 9180 - 10500
    assert summary["total_fees_paise"] == 820 + 500
    assert summary["profit_factor"] == round(9180 / 10500, 3)
    assert summary["orders_by_status"] == {"FILLED": 2, "REJECTED": 1}
    assert summary["decisions_by_action"]["SKIP_ENTRY"] == 1
    assert summary["decisions_by_gate"] == {"BLOCKED": 1, "PASSED": 2}
    assert "trend_breakout" in summary["by_strategy"]
    assert "TARGET_HIT" in summary["by_exit_reason"]
    assert "10:00-11:30" in summary["by_hour_bucket"]
    assert "IT & Technology" in summary["by_sector"]


def test_export_trade_bundle_writes_csv_parquet_and_summary_json(
    session: Session, tmp_path: Path
):
    # Empty DB still writes valid header-only CSVs + typed Parquet + summary JSON
    empty_dir = tmp_path / "empty"
    empty_res = export_trade_bundle(session, empty_dir, fmt="both")
    assert empty_res["counts"] == {"trades": 0, "orders": 0, "decisions": 0}
    with (empty_dir / "trades_features.csv").open(encoding="utf-8") as fh:
        reader = csv.reader(fh)
        assert tuple(next(reader)) == TRADE_COLUMNS
        assert list(reader) == []
    assert pq.read_table(empty_dir / "trades_features.parquet").num_rows == 0

    # Populated export
    _seed_sample_ledger(session)
    full_dir = tmp_path / "full"
    res = export_trade_bundle(session, full_dir, fmt="both", profile_id="default")
    assert res["counts"] == {"trades": 2, "orders": 3, "decisions": 3}

    t_tbl = pq.read_table(full_dir / "trades_features.parquet")
    o_tbl = pq.read_table(full_dir / "orders_ledger.parquet")
    d_tbl = pq.read_table(full_dir / "decisions_journal.parquet")
    assert t_tbl.num_rows == 2
    assert o_tbl.num_rows == 3
    assert d_tbl.num_rows == 3
    assert tuple(t_tbl.schema.names) == TRADE_COLUMNS
    assert tuple(o_tbl.schema.names) == ORDER_COLUMNS
    assert tuple(d_tbl.schema.names) == DECISION_COLUMNS

    summary_json = json.loads((full_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary_json["total_trades"] == 2
    assert summary_json["orders_by_status"]["REJECTED"] == 1


def test_cli_export_and_summary_only_against_sqlite(tmp_path: Path):
    db_path = tmp_path / "vantage_export_test.db"
    db_url = f"sqlite:///{db_path}"
    engine = create_engine(db_url)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as s:
        seed(s)
        _seed_sample_ledger(s)

    out_dir = tmp_path / "cli_out"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "bot") + os.pathsep + str(REPO_ROOT)

    res_summary = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "scripts.export_trade_dataset",
            "--database-url",
            db_url,
            "--summary-only",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
    )
    assert res_summary.returncode == 0, res_summary.stderr
    assert "PAPER TRADE ANALYTICS SUMMARY" in res_summary.stdout
    assert "trend_breakout" in res_summary.stdout
    assert not out_dir.exists()

    res_export = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "scripts.export_trade_dataset",
            "--database-url",
            db_url,
            "--profile",
            "default",
            "--format",
            "both",
            "--out-dir",
            str(out_dir),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
    )
    assert res_export.returncode == 0, res_export.stderr
    assert (out_dir / "trades_features.csv").exists()
    assert (out_dir / "trades_features.parquet").exists()
    assert (out_dir / "summary.json").exists()
