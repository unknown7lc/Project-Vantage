"""WP-81: Tests for backtest data prep, holidays, corporate actions, survivorship & speedups."""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.archive.models import HistoricalBar
from app.archive.storage import save_bars_parquet
from app.backtest.analysis import run_parameter_sensitivity, run_purged_walk_forward
from app.backtest.data_prep import (
    HISTORICAL_NSE_HOLIDAYS,
    CorporateAction,
    adjust_bars_for_corporate_actions,
    audit_archive_readiness,
    expected_trading_days,
    historical_nifty50_union,
    infer_demerger_factor,
    is_historical_nse_holiday,
    is_historical_trading_day,
    nifty50_members_on,
)
from app.backtest.engine import BacktestAccountStore, BacktestEngine
from app.backtest.loader import (
    IndexedBarSource,
    PointInTimeContext,
    load_bars_from_parquet,
    load_point_in_time_context_from_db,
)
from app.backtest.models import BacktestConfig
from app.earnings.signal import EarningsSignalSnapshot
from app.market_clock import IST
from app.models import EarningsEvent, EarningsReport, NewsItem, NewsScore
from app.nse_holidays import HOLIDAYS as LIVE_HOLIDAYS
from app.paper.fills import Bar
from app.strategy.engine import MAX_BARS_5M_HISTORY, VantageStrategyV1

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "prep_backtest_data.py"
_SPEC = importlib.util.spec_from_file_location("prep_backtest_data", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
prep_backtest_data = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(prep_backtest_data)


def _bar(ts_ist: datetime, o: str, h: str, lo: str, c: str, vol: int = 1000) -> Bar:
    return Bar(
        ts=ts_ist,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(lo),
        close=Decimal(c),
        volume=vol,
    )


def test_historical_holidays_2022_to_2026_isolated_from_live_worker() -> None:
    # Live worker HOLIDAYS must remain untouched (test_worker_config.py parity).
    assert len(LIVE_HOLIDAYS) == 2
    assert is_historical_nse_holiday(date(2022, 10, 24))
    assert is_historical_nse_holiday(date(2023, 1, 26))
    assert is_historical_nse_holiday(date(2024, 5, 20))
    assert is_historical_nse_holiday(date(2025, 10, 21))
    assert is_historical_nse_holiday(date(2026, 12, 25))
    assert not is_historical_trading_day(date(2024, 1, 26))
    assert not is_historical_trading_day(date(2024, 1, 27))  # Saturday
    assert is_historical_trading_day(date(2024, 1, 29))  # Monday
    assert len(HISTORICAL_NSE_HOLIDAYS) >= 65

    days = expected_trading_days(date(2024, 1, 25), date(2024, 1, 29))
    assert days == [date(2024, 1, 25), date(2024, 1, 29)]


def test_tmpv_demerger_adjustment_and_auto_infer() -> None:
    pre_day = datetime(2025, 10, 13, 15, 25, tzinfo=IST)
    ex_day = datetime(2025, 10, 14, 9, 15, tzinfo=IST)
    bars = [
        _bar(pre_day, "1000.00", "1005.00", "995.00", "1000.00", vol=5000),
        _bar(ex_day, "600.00", "605.00", "598.00", "602.00", vol=4000),
    ]

    inferred = infer_demerger_factor(bars, date(2025, 10, 14))
    assert inferred == Decimal("0.6000")

    adjusted = adjust_bars_for_corporate_actions(
        "TMPV",
        bars,
        actions=[
            CorporateAction(
                symbol="TMPV",
                ex_date=date(2025, 10, 14),
                price_factor=Decimal("0.50"),
                kind="DEMERGER",
            )
        ],
        auto_infer_demerger=True,
    )
    assert adjusted[0].close == Decimal("600.00")
    assert adjusted[0].open % Decimal("0.05") == Decimal("0")
    assert adjusted[0].low <= adjusted[0].open <= adjusted[0].high
    assert adjusted[1].open == Decimal("600.00")


def test_nifty50_members_on_maintains_exact_50_constituents() -> None:
    for probe in (
        date(2024, 1, 15),
        date(2024, 6, 3),
        date(2024, 11, 1),
        date(2025, 6, 2),
        date(2025, 11, 3),
        date(2026, 11, 20),
    ):
        members = nifty50_members_on(probe)
        assert len(members) == 50

    early = nifty50_members_on(date(2024, 1, 15))
    assert "UPL" in early
    assert "SHRIRAMFIN" not in early
    assert "BSE" not in early

    mid = nifty50_members_on(date(2025, 4, 1))
    assert "ETERNAL" in mid
    assert "JIOFIN" in mid
    assert "BPCL" not in mid


def test_backtest_engine_survivorship_filters_excluded_symbol() -> None:
    # Build two consecutive trading days (warmup + breakout day) for RELIANCE and EXCLUDEDSYM
    d0 = date(2025, 1, 2)
    d1 = date(2025, 1, 3)
    warmup_bars: dict[str, list[Bar]] = {"RELIANCE": [], "BSE": []}
    start0 = datetime.combine(d0, time(9, 15), tzinfo=IST)
    for sym in ("RELIANCE", "BSE"):
        for i in range(60):
            px = Decimal("1000.00") + Decimal(i % 5) * Decimal("0.50")
            warmup_bars[sym].append(
                Bar(
                    ts=start0 + timedelta(minutes=5 * i),
                    open=px,
                    high=px + Decimal("1.00"),
                    low=px - Decimal("0.50"),
                    close=px + Decimal("0.50"),
                    volume=10000,
                )
            )

    sim_pairs: list[tuple[str, Bar]] = []
    start1 = datetime.combine(d1, time(9, 15), tzinfo=IST)
    for m in range(75):
        ts = start1 + timedelta(minutes=m)
        px = Decimal("1003.00") + Decimal(m) * Decimal("0.50")
        for sym in ("RELIANCE", "BSE"):
            sim_pairs.append(
                (
                    sym,
                    Bar(
                        ts=ts,
                        open=px,
                        high=px + Decimal("1.50"),
                        low=px - Decimal("0.20"),
                        close=px + Decimal("1.20"),
                        volume=50000,
                    ),
                )
            )

    cfg = BacktestConfig(
        name="Survivorship Test",
        strategy="trend_breakout",
        date_from=d1,
        date_to=d1,
        initial_capital_paise=10_000_000,
        use_news_filter=False,
        use_earnings_filter=False,
        symbols=("RELIANCE", "BSE"),
    )
    engine = BacktestEngine()
    # On d1 (2025-01-03), BSE is NOT yet a NIFTY 50 member
    result = engine.run(
        cfg,
        IndexedBarSource(sim_pairs),
        warmup_bars=warmup_bars,
        enforce_survivorship=True,
    )
    traded_symbols = {t.symbol for t in result.trade_log}
    assert "BSE" not in traded_symbols


def test_audit_archive_readiness_and_parquet_demerger_load(tmp_path: Path) -> None:
    d_pre = date(2025, 10, 13)
    d_ex = date(2025, 10, 14)

    rel_bars = [
        HistoricalBar(
            ts=datetime(2025, 10, 13, 9, 15, tzinfo=IST).astimezone(UTC),
            open=Decimal("1300.00"),
            high=Decimal("1305.00"),
            low=Decimal("1298.00"),
            close=Decimal("1302.00"),
            volume=1000,
        ),
        HistoricalBar(
            ts=datetime(2025, 10, 14, 9, 15, tzinfo=IST).astimezone(UTC),
            open=Decimal("1303.00"),
            high=Decimal("1308.00"),
            low=Decimal("1300.00"),
            close=Decimal("1305.00"),
            volume=1200,
        ),
    ]
    tmpv_bars = [
        *[
            HistoricalBar(
                ts=datetime(2025, 10, 13, 15, 25 + m, tzinfo=IST).astimezone(UTC),
                open=Decimal("1000.00"),
                high=Decimal("1005.00"),
                low=Decimal("995.00"),
                close=Decimal("1000.00"),
                volume=1000,
            )
            for m in range(5)
        ],
        HistoricalBar(
            ts=datetime(2025, 10, 14, 9, 15, tzinfo=IST).astimezone(UTC),
            open=Decimal("600.00"),
            high=Decimal("605.00"),
            low=Decimal("598.00"),
            close=Decimal("602.00"),
            volume=4000,
        ),
    ]
    save_bars_parquet("RELIANCE", "1m", rel_bars, tmp_path)
    save_bars_parquet("TMPV", "1m", tmpv_bars, tmp_path)

    report = audit_archive_readiness(
        tmp_path,
        d_pre,
        d_ex,
        symbols=("RELIANCE", "TMPV", "TCS"),
        interval="1m",
    )
    assert report.ready is False
    assert report.missing_symbols == ("TCS",)
    assert len(report.price_cliffs) == 1
    assert report.price_cliffs[0].symbol == "TMPV"
    assert report.fee_regimes_crossed == ("pre_2026_03_01_0.00297pct",)

    # Loading with adjust_corporate_actions=True & auto_infer_demerger=True fixes TMPV warmup
    bar_source, warmup = load_bars_from_parquet(
        tmp_path,
        d_ex,
        d_ex,
        symbols=("TMPV",),
        adjust_corporate_actions=True,
        auto_infer_demerger=True,
    )
    assert len(bar_source) == 1
    assert warmup["TMPV"][0].close == Decimal("600.00")


def test_point_in_time_context_earnings_signals_and_db_loader(session: Session) -> None:
    snap = EarningsSignalSnapshot(
        symbol="INFY",
        fiscal_quarter="Q2 FY26",
        report_date=date(2025, 10, 10),
        headline_surprise="POSITIVE",
        surprise_score=0.65,
        yoy_revenue_growth_pct=12.0,
        yoy_pat_growth_pct=18.0,
        ebitda_margin_pct=24.0,
        eps_surprise_pct=8.0,
        direction="BULLISH",
        drift_eligible=True,
        age_days=0,
        guidance_summary="Strong deal pipeline",
        one_offs=(),
        rationale="Beat estimates",
    )
    ctx_mem = PointInTimeContext(earnings_signals=[(date(2025, 10, 10), snap)])
    assert ctx_mem.earnings_signals_at(date(2025, 10, 9)) == {}
    active = ctx_mem.earnings_signals_at(date(2025, 10, 12), max_window_days=5)
    assert active["INFY"].age_days == 2
    assert active["INFY"].rationale == "Beat estimates"

    # Seed NewsItem/NewsScore + EarningsEvent + EarningsReport in SQLite DB
    pub_dt = datetime(2025, 10, 10, 10, 0, tzinfo=IST).astimezone(UTC)
    session.add(
        NewsItem(
            id="news_1",
            title="INFY wins major cloud deal",
            source="exchange",
            published_at=pub_dt,
            fetched_at=pub_dt,
            primary_ticker="INFY",
            tickers=["INFY"],
        )
    )
    session.add(
        NewsScore(
            id="ns_1",
            news_id="news_1",
            ticker="INFY",
            sentiment_score=Decimal("0.75"),
            sentiment_label="BULLISH",
            materiality="HIGH",
            event_type="EARNINGS",
            confidence=Decimal("0.90"),
            rationale="Positive cloud win",
        )
    )
    session.add(
        EarningsEvent(
            id="ee_1",
            symbol="INFY",
            company_name="Infosys Ltd",
            announcement_date=date(2025, 10, 10),
            fiscal_quarter="Q2 FY26",
            status="ANNOUNCED",
            surprise_pct=Decimal("8.50"),
        )
    )
    session.add(
        EarningsReport(
            id="er_1",
            event_id="ee_1",
            symbol="INFY",
            fiscal_quarter="Q2 FY26",
            report_date=date(2025, 10, 10),
            revenue_cr=Decimal("40000.00"),
            ebitda_cr=Decimal("9600.00"),
            pat_cr=Decimal("6800.00"),
            ebitda_margin_pct=Decimal("24.00"),
            yoy_revenue_growth_pct=Decimal("12.00"),
            yoy_pat_growth_pct=Decimal("18.00"),
            headline_surprise="POSITIVE",
        )
    )
    session.commit()

    ctx_db = load_point_in_time_context_from_db(
        session,
        date(2025, 10, 10),
        date(2025, 10, 15),
        symbols=("INFY",),
    )
    assert len(ctx_db.news_at(pub_dt - timedelta(minutes=1))) == 0
    assert len(ctx_db.news_at(pub_dt + timedelta(minutes=1))) == 1
    assert ctx_db.earnings_calendar_at(date(2025, 10, 10))["INFY"] == date(2025, 10, 10)
    assert ctx_db.earnings_signals_at(date(2025, 10, 12))["INFY"].direction == "BULLISH"


def test_strategy_bars_5m_capped_and_account_store_fast_load() -> None:
    strat = VantageStrategyV1()
    start = datetime(2025, 10, 10, 9, 15, tzinfo=IST)
    warmup = [
        Bar(
            ts=start + timedelta(minutes=5 * i),
            open=Decimal("100.00"),
            high=Decimal("101.00"),
            low=Decimal("99.50"),
            close=Decimal("100.50"),
            volume=1000,
        )
        for i in range(MAX_BARS_5M_HISTORY + 50)
    ]
    strat.seed_warmup({"INFY": warmup})
    assert len(strat._bars_5m["INFY"]) == MAX_BARS_5M_HISTORY
    assert "INFY" in strat._latest_indicators

    store = BacktestAccountStore("default")
    store.states["default"] = {"account": {"cash": 1000}}
    assert store.load("default") is store.states["default"]


def test_prep_backtest_data_cli(tmp_path: Path, capsys) -> None:
    out_json = tmp_path / "audit.json"
    code = prep_backtest_data.main(
        [
            "--archive-dir",
            str(tmp_path),
            "--from",
            "2026-02-25",
            "--to",
            "2026-03-04",
            "--symbols",
            "RELIANCE",
            "--show-members-on",
            "2024-06-03",
            "--out-json",
            str(out_json),
            "--no-fail",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "WP-81 ARCHIVE READINESS AUDIT" in out
    assert "NIFTY 50 members on 2024-06-03 (50):" in out
    parsed = json.loads(out_json.read_text(encoding="utf-8"))
    assert parsed["fee_regimes_crossed"] == [
        "pre_2026_03_01_0.00297pct",
        "post_2026_03_01_0.00307pct",
    ]


def test_auto_infer_demerger_skips_already_adjusted_bars() -> None:
    pre_day = datetime(2025, 10, 13, 15, 25, tzinfo=IST)
    ex_day = datetime(2025, 10, 14, 9, 15, tzinfo=IST)
    already_adjusted = [
        _bar(pre_day, "598.00", "602.00", "596.00", "600.00"),
        _bar(ex_day, "602.00", "606.00", "599.00", "604.00"),
    ]
    out = adjust_bars_for_corporate_actions(
        "TMPV",
        already_adjusted,
        auto_infer_demerger=True,
    )
    assert out[0].close == Decimal("600.00")
    assert out[1].open == Decimal("602.00")


def test_historical_union_empty_audit_and_engine_missing_bars_benchmark(tmp_path: Path) -> None:
    union = historical_nifty50_union(date(2024, 1, 1), date(2026, 11, 20))
    assert "BSE" in union and "ETERNAL" in union and "JIOFIN" in union
    assert "UPL" in union and "BPCL" in union and "BRITANNIA" in union and "WIPRO" in union

    empty_audit = audit_archive_readiness(tmp_path, date(2026, 1, 1), date(2026, 1, 5), symbols=())
    assert empty_audit.ready is False

    # Engine with a missing symbol on d1 + holiday bar on 2024-01-26:
    # 1) Holiday date 2024-01-26 is skipped
    # 2) Missing symbol BSE on d1 does NOT trigger settled_bars hold-backs
    # 3) Equal-weight benchmark excludes non-member BSE on 2025-01-03
    d_holiday = date(2024, 1, 26)
    d1 = date(2025, 1, 3)
    pairs: list[tuple[str, Bar]] = [
        (
            "RELIANCE",
            _bar(
                datetime(d_holiday.year, 1, 26, 9, 15, tzinfo=IST),
                "100.00",
                "101.00",
                "99.00",
                "100.00",
            ),
        ),
        (
            "RELIANCE",
            _bar(
                datetime(d1.year, 1, 3, 9, 15, tzinfo=IST),
                "100.00",
                "101.00",
                "99.00",
                "100.00",
            ),
        ),
        (
            "TCS",
            _bar(
                datetime(d1.year, 1, 3, 9, 15, tzinfo=IST),
                "200.00",
                "202.00",
                "199.00",
                "201.00",
            ),
        ),
        # BSE only has a 09:15 bar and no 09:16 bar, plus is NOT a NIFTY 50 member on 2025-01-03
        (
            "BSE",
            _bar(
                datetime(d1.year, 1, 3, 9, 15, tzinfo=IST),
                "500.00",
                "505.00",
                "495.00",
                "502.00",
            ),
        ),
        (
            "RELIANCE",
            _bar(
                datetime(d1.year, 1, 3, 9, 16, tzinfo=IST),
                "100.00",
                "102.00",
                "100.00",
                "101.00",
            ),
        ),
    ]
    cfg = BacktestConfig(
        name="Audit Edge Cases",
        strategy="trend_breakout",
        date_from=date(2024, 1, 25),
        date_to=d1,
        use_news_filter=False,
        use_earnings_filter=False,
    )
    engine = BacktestEngine()
    res = engine.run(
        cfg,
        IndexedBarSource(pairs),
        enforce_survivorship=True,
        analyze_features=False,
    )
    # Holiday 2024-01-26 skipped, only 2025-01-03 simulated, and all 4 bars processed
    assert res.sessions_simulated == 1
    assert res.bars_processed == 4

    # Sensitivity & walk-forward accept enforce_survivorship and context
    sens = run_parameter_sensitivity(
        cfg,
        IndexedBarSource(pairs),
        "strategy.trend_breakout.volume_multiplier",
        [1.5],
        enforce_survivorship=True,
    )
    assert len(sens.values) == 1

    # Multi-day source for walk-forward propagation
    wf_pairs: list[tuple[str, Bar]] = []
    for day_offset in range(6):
        d_cur = date(2025, 1, 6) + timedelta(days=day_offset)
        if not is_historical_trading_day(d_cur):
            continue
        wf_pairs.append(
            (
                "RELIANCE",
                _bar(
                    datetime(d_cur.year, d_cur.month, d_cur.day, 9, 15, tzinfo=IST),
                    "100.00",
                    "101.00",
                    "99.00",
                    "100.00",
                ),
            )
        )
    wf_cfg = BacktestConfig(
        name="WF Prop",
        date_from=date(2025, 1, 6),
        date_to=date(2025, 1, 11),
        use_news_filter=False,
        use_earnings_filter=False,
    )
    wf = run_purged_walk_forward(
        wf_cfg,
        IndexedBarSource(wf_pairs),
        n_folds=2,
        embargo_days=1,
        enforce_survivorship=True,
    )
    assert wf.n_folds >= 1
