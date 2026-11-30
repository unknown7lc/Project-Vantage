"""WP-80: High-speed indexed bar sources and zero-lookahead historical data loaders.

Supports:
1. WP-24 Parquet archive (`data/archive/1m/*.parquet` & `5m/*.parquet`)
2. Postgres `candles_5m` table (expanded deterministically into 1m bars whose 5m aggregate
   reconstructs the exact 5m OHLCV bar)
3. Direct in-memory bar lists (for fast deterministic tests and walk-forward slices)
4. Point-in-time historical News & Earnings context slicing (strictly <= simulation clock `now`).
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.bars import aggregate_5m
from app.earnings.signal import EarningsSignalSnapshot
from app.market_clock import CLOSE, IST, OPEN
from app.models import Candle5m
from app.paper.fills import Bar
from app.risk.models import NewsScoreItem

ONE_MINUTE = timedelta(minutes=1)
FIVE_MINUTES = timedelta(minutes=5)


def _to_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=IST).astimezone(UTC)
    return ts.astimezone(UTC)


def expand_5m_bar_to_1m(bar: Bar) -> list[Bar]:
    """Deterministically expand a completed 5m Bar into five 1m Bars.

    Guarantees that `aggregate_5m(expand_5m_bar_to_1m(bar))` reconstructs the exact
    identical 5m Bar (open, high, low, close, volume, ts).
    """
    start_ist = bar.ts.astimezone(IST)
    o, h, lo, c = bar.open, bar.high, bar.low, bar.close
    base_vol, rem = divmod(bar.volume, 5)
    vols = [base_vol + (1 if i < rem else 0) for i in range(5)]

    # Bullish bar visits low first then high; bearish bar visits high first then low.
    if c >= o:
        legs = [
            (o, max(o, lo), lo, lo),
            (lo, max(lo, c), lo, c),
            (c, h, min(c, h), h),
            (h, h, min(h, c), c),
            (c, c, c, c),
        ]
    else:
        legs = [
            (o, h, min(o, h), h),
            (h, h, min(h, c), c),
            (c, max(c, lo), lo, lo),
            (lo, max(lo, c), lo, c),
            (c, c, c, c),
        ]

    out: list[Bar] = []
    for i, (bo, bh, blo, bc) in enumerate(legs):
        out.append(
            Bar(
                ts=start_ist + ONE_MINUTE * i,
                open=bo,
                high=max(bh, bo, bc),
                low=min(blo, bo, bc),
                close=bc,
                volume=vols[i],
            )
        )
    return out


class IndexedBarSource:
    """O(log N + k) implementation of `app.engine.ports.BarSource` for multi-year backtests."""

    def __init__(self, bars: Iterable[tuple[str, Bar]] = ()) -> None:
        items: list[tuple[datetime, str, Bar]] = []
        symbols: set[str] = set()
        dates_map: dict[date, set[datetime]] = defaultdict(set)

        for symbol, bar in bars:
            ts_utc = _to_utc(bar.ts)
            ts_ist = ts_utc.astimezone(IST)
            t = ts_ist.time()
            if not (OPEN <= t < CLOSE):
                continue
            norm_bar = Bar(
                ts=ts_ist,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            )
            items.append((ts_utc, symbol, norm_bar))
            symbols.add(symbol)
            dates_map[ts_ist.date()].add(ts_ist)

        items.sort(key=lambda x: (x[0], x[1]))
        self._timestamps: list[datetime] = [x[0] for x in items]
        self._pairs: list[tuple[str, Bar]] = [(x[1], x[2]) for x in items]
        self._symbols: tuple[str, ...] = tuple(sorted(symbols))
        self._session_minutes: dict[date, list[datetime]] = {
            d: sorted(ts_set) for d, ts_set in dates_map.items()
        }
        self._trading_dates: list[date] = sorted(dates_map.keys())

    @property
    def symbols(self) -> tuple[str, ...]:
        return self._symbols

    @property
    def trading_dates(self) -> list[date]:
        return list(self._trading_dates)

    def session_minutes(self, trading_date: date) -> list[datetime]:
        return list(self._session_minutes.get(trading_date, ()))

    def bars_between(self, after: datetime, upto: datetime) -> list[tuple[str, Bar]]:
        """Return completed 1-minute bars with `after < bar.ts` and `bar.ts + 1m <= upto`."""
        after_utc = _to_utc(after)
        max_bar_open_utc = _to_utc(upto) - ONE_MINUTE
        if max_bar_open_utc <= after_utc:
            return []
        lo = bisect_right(self._timestamps, after_utc)
        hi = bisect_right(self._timestamps, max_bar_open_utc)
        return self._pairs[lo:hi]

    def bars_for_range(self, date_from: date, date_to: date) -> IndexedBarSource:
        """Return a sliced IndexedBarSource restricted to IST dates [date_from, date_to]."""
        start_utc = datetime.combine(date_from, time(0, 0), tzinfo=IST).astimezone(UTC)
        end_utc = datetime.combine(date_to + timedelta(days=1), time(0, 0), tzinfo=IST).astimezone(
            UTC
        )
        lo = bisect_left(self._timestamps, start_utc)
        hi = bisect_left(self._timestamps, end_utc)
        return IndexedBarSource(self._pairs[lo:hi])

    def build_5m_bars_by_symbol(
        self,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, list[Bar]]:
        """Aggregate contained 1m bars into completed 5m bars per symbol."""
        per_sym: dict[str, list[Bar]] = defaultdict(list)
        for sym, bar in self._pairs:
            d = bar.ts.astimezone(IST).date()
            if date_from is not None and d < date_from:
                continue
            if date_to is not None and d > date_to:
                continue
            per_sym[sym].append(bar)
        return {sym: aggregate_5m(bars) for sym, bars in per_sym.items()}

    def daily_close_map(
        self,
        date_from: date,
        date_to: date,
    ) -> dict[date, dict[str, Decimal]]:
        """Last observed close price per symbol for each trading date in [date_from, date_to]."""
        closes: dict[date, dict[str, Decimal]] = defaultdict(dict)
        for sym, bar in self._pairs:
            d = bar.ts.astimezone(IST).date()
            if date_from <= d <= date_to:
                closes[d][sym] = bar.close
        return closes

    def __len__(self) -> int:
        return len(self._pairs)


@dataclass(slots=True)
class PointInTimeContext:
    """Zero-lookahead historical news & earnings feed for backtest replay.

    At simulation timestamp `now`:
    - Only news items with `published_at <= now` and within `news_lookback` are visible.
    - Earnings calendar maps each symbol to its next upcoming announcement date on or after
      `now_ist.date()`.
    - Earnings drift signals are visible only when `report_date <= now_ist.date()` and age is
      computed dynamically as `(now_ist.date() - report_date).days`.
    """

    news_scores: list[NewsScoreItem] = field(default_factory=list)
    earnings_announcements: dict[str, list[date]] = field(default_factory=dict)
    earnings_signals: list[tuple[date, EarningsSignalSnapshot]] = field(default_factory=list)
    _sorted_news: list[tuple[datetime, NewsScoreItem]] = field(init=False, default_factory=list)
    _news_ts: list[datetime] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        pairs = [(_to_utc(item.timestamp), item) for item in self.news_scores]
        pairs.sort(key=lambda x: x[0])
        self._sorted_news = pairs
        self._news_ts = [p[0] for p in pairs]
        self.earnings_announcements = {
            k.upper(): sorted(set(v)) for k, v in self.earnings_announcements.items()
        }

    def news_at(self, now: datetime, lookback_hours: int = 24) -> list[NewsScoreItem]:
        """Return news scores published strictly <= `now` within `lookback_hours`."""
        if not self._sorted_news:
            return []
        now_utc = _to_utc(now)
        since_utc = now_utc - timedelta(hours=max(1, lookback_hours))
        lo = bisect_left(self._news_ts, since_utc)
        hi = bisect_right(self._news_ts, now_utc)
        return [item for _, item in self._sorted_news[lo:hi]]

    def earnings_calendar_at(self, as_of: date) -> dict[str, date]:
        """Return nearest upcoming (or current-day) announcement date per symbol."""
        out: dict[str, date] = {}
        for sym, dates in self.earnings_announcements.items():
            idx = bisect_left(dates, as_of)
            if idx < len(dates):
                out[sym] = dates[idx]
        return out

    def earnings_signals_at(
        self,
        as_of: date,
        max_window_days: int = 10,
    ) -> dict[str, EarningsSignalSnapshot]:
        """Return post-earnings drift signals published strictly on or before `as_of`."""
        out: dict[str, EarningsSignalSnapshot] = {}
        for report_date, snap in self.earnings_signals:
            age = (as_of - report_date).days
            if 0 <= age <= max_window_days:
                sym = snap.symbol.upper()
                updated = EarningsSignalSnapshot(
                    symbol=snap.symbol,
                    fiscal_quarter=snap.fiscal_quarter,
                    report_date=report_date,
                    headline_surprise=snap.headline_surprise,
                    yoy_pat_growth_pct=snap.yoy_pat_growth_pct,
                    yoy_revenue_growth_pct=snap.yoy_revenue_growth_pct,
                    eps_surprise_pct=snap.eps_surprise_pct,
                    surprise_score=snap.surprise_score,
                    direction=snap.direction,
                    drift_eligible=snap.drift_eligible,
                    age_days=age,
                    reasons=snap.reasons,
                )
                prev = out.get(sym)
                if prev is None or updated.report_date >= prev.report_date:
                    out[sym] = updated
        return out


def load_bars_from_parquet(
    archive_dir: Path | str,
    date_from: date,
    date_to: date,
    *,
    symbols: Sequence[str] | None = None,
    warmup_calendar_days: int = 10,
) -> tuple[IndexedBarSource, dict[str, list[Bar]]]:
    """Load 1m simulation bars + 5m warm-up bars strictly before `date_from` from WP-24 archive.

    If `1m/{SYMBOL}.parquet` is absent for a symbol but `5m/{SYMBOL}.parquet` exists, expands
    the 5m bars deterministically into 1m bars so `run_tick` executes identically.
    """
    from app.archive.storage import load_bars_parquet

    root = Path(archive_dir)
    if symbols is not None:
        target_symbols = sorted({s.upper() for s in symbols})
    else:
        found: set[str] = set()
        for sub in ("1m", "5m"):
            sub_dir = root / sub
            if sub_dir.exists():
                for p in sub_dir.glob("*.parquet"):
                    found.add(p.stem.upper())
        target_symbols = sorted(found)

    warmup_from_dt = datetime.combine(
        date_from - timedelta(days=max(1, warmup_calendar_days)),
        time(0, 0),
        tzinfo=IST,
    )
    sim_from_dt = datetime.combine(date_from, time(0, 0), tzinfo=IST)
    sim_to_dt = datetime.combine(date_to, time(23, 59, 59), tzinfo=IST)

    sim_pairs: list[tuple[str, Bar]] = []
    warmup_5m: dict[str, list[Bar]] = {}

    for sym in target_symbols:
        raw_1m = load_bars_parquet(sym, "1m", root, from_ts=warmup_from_dt, to_ts=sim_to_dt)
        if raw_1m:
            pre_1m: list[Bar] = []
            for hb in raw_1m:
                b = hb.to_bar()
                if b.ts < sim_from_dt:
                    pre_1m.append(b)
                else:
                    sim_pairs.append((sym, b))
            if pre_1m:
                warmup_5m[sym] = aggregate_5m(pre_1m)
            continue

        # Fallback: load 5m archive if 1m not present
        raw_5m = load_bars_parquet(sym, "5m", root, from_ts=warmup_from_dt, to_ts=sim_to_dt)
        if raw_5m:
            pre_5m: list[Bar] = []
            for hb in raw_5m:
                b = hb.to_bar()
                if b.ts < sim_from_dt:
                    pre_5m.append(b)
                else:
                    for m_bar in expand_5m_bar_to_1m(b):
                        sim_pairs.append((sym, m_bar))
            if pre_5m:
                warmup_5m[sym] = pre_5m

    return IndexedBarSource(sim_pairs), warmup_5m


def load_bars_from_db(
    session: Session,
    date_from: date,
    date_to: date,
    *,
    symbols: Sequence[str] | None = None,
    warmup_calendar_days: int = 10,
) -> tuple[IndexedBarSource, dict[str, list[Bar]]]:
    """Load `candles_5m` from Postgres and prepare 1m simulation bars + 5m warm-up bars."""
    warmup_from_dt = datetime.combine(
        date_from - timedelta(days=max(1, warmup_calendar_days)),
        time(0, 0),
        tzinfo=IST,
    )
    sim_from_dt = datetime.combine(date_from, time(0, 0), tzinfo=IST)
    sim_to_dt = datetime.combine(date_to, time(23, 59, 59), tzinfo=IST)

    q = select(Candle5m).order_by(Candle5m.ts.asc())
    if symbols is not None:
        sym_list = sorted({s.upper() for s in symbols})
        q = q.where(Candle5m.symbol.in_(sym_list))

    sim_pairs: list[tuple[str, Bar]] = []
    warmup_5m: dict[str, list[Bar]] = defaultdict(list)

    for row in session.scalars(q):
        ts_ist = row.ts.replace(tzinfo=IST) if row.ts.tzinfo is None else row.ts.astimezone(IST)
        if ts_ist < warmup_from_dt or ts_ist > sim_to_dt:
            continue
        bar_5m = Bar(
            ts=ts_ist,
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume,
        )
        if ts_ist < sim_from_dt:
            warmup_5m[row.symbol].append(bar_5m)
        else:
            for m_bar in expand_5m_bar_to_1m(bar_5m):
                sim_pairs.append((row.symbol, m_bar))

    return IndexedBarSource(sim_pairs), dict(warmup_5m)


def build_equal_weight_benchmark(
    daily_closes: Mapping[date, Mapping[str, Decimal]],
    initial_capital_paise: int,
) -> dict[date, int]:
    """Build equal-weighted buy-and-hold benchmark equity series (paise) from daily closes."""
    dates = sorted(daily_closes.keys())
    if not dates:
        return {}

    prev_closes: dict[str, Decimal] = {}
    bench_equity = float(initial_capital_paise)
    out: dict[date, int] = {}

    for idx, d in enumerate(dates):
        day_map = daily_closes[d]
        if idx == 0:
            out[d] = initial_capital_paise
        else:
            returns: list[float] = []
            for sym, close_px in day_map.items():
                prev_px = prev_closes.get(sym)
                if prev_px is not None and prev_px > Decimal("0"):
                    returns.append(float((close_px - prev_px) / prev_px))
            if returns:
                avg_ret = sum(returns) / len(returns)
                bench_equity *= 1.0 + avg_ret
            out[d] = max(0, round(bench_equity))
        for sym, close_px in day_map.items():
            prev_closes[sym] = close_px

    return out
