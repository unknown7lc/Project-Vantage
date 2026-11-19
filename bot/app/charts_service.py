"""OHLCV chart data aggregation, 60s Upstox intraday caching, and indicator snapshots."""

import logging
import time as pytime
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import date, datetime, time
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.bars import aggregate_5m, bucket_start
from app.indicators import latest_indicators
from app.market_clock import CLOSE, IST, OPEN, is_trading_day, ist_midnight
from app.models import Candle5m
from app.paper.fills import Bar
from app.schemas import ChartCandleItem, ChartCandlesResponse, ChartIndicatorsResponse
from app.universe import NIFTY50
from app.upstox_bars import BarSourceError, UpstoxBarSource

log = logging.getLogger(__name__)

ChartTimeframe = Literal["1m", "5m", "15m", "1D"]
CACHE_TTL_SECONDS = 60.0

_INTRADAY_CACHE: dict[tuple[str, date], tuple[float, list[Bar]]] = {}


def clear_intraday_cache() -> None:
    """Clear the per-symbol intraday bar cache (intended for unit tests)."""
    _INTRADAY_CACHE.clear()


def _normalize_ts(ts: datetime) -> datetime:
    aware = ts if ts.tzinfo is not None else ts.replace(tzinfo=IST)
    return aware.astimezone(IST)


def _aggregate_5m_chart(bars_1m: Sequence[Bar]) -> list[Bar]:
    """Aggregate 1-minute bars into 5m buckets, keeping any trailing partial bucket for display."""
    buckets: dict[datetime, list[Bar]] = defaultdict(list)
    for bar in sorted(bars_1m, key=lambda b: b.ts):
        norm_ts = _normalize_ts(bar.ts)
        start = bucket_start(norm_ts)
        if start is None:
            continue
        buckets[start].append(
            Bar(
                ts=norm_ts,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            )
        )

    out: list[Bar] = []
    for start in sorted(buckets):
        group = sorted(buckets[start], key=lambda b: b.ts)
        out.append(
            Bar(
                ts=start,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )
    return out


def resample_5m_to_15m(bars_5m: Sequence[Bar]) -> list[Bar]:
    """Group 5-minute session bars into IST-aligned 15-minute buckets without crossing days."""
    buckets: dict[datetime, list[Bar]] = defaultdict(list)
    for bar in sorted(bars_5m, key=lambda b: b.ts):
        local = _normalize_ts(bar.ts)
        session_open = datetime.combine(local.date(), OPEN, tzinfo=IST)
        if local < session_open or local.time() >= CLOSE:
            continue
        bucket_idx = int((local - session_open).total_seconds() // 900)
        b_start = datetime.fromtimestamp(session_open.timestamp() + bucket_idx * 900, tz=IST)
        buckets[b_start].append(bar)

    out: list[Bar] = []
    for b_start in sorted(buckets):
        group = sorted(buckets[b_start], key=lambda b: b.ts)
        out.append(
            Bar(
                ts=b_start,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )
    return out


def resample_5m_to_1d(bars_5m: Sequence[Bar]) -> list[Bar]:
    """Roll up 5-minute session bars into one daily candle per IST trading session."""
    by_day: dict[date, list[Bar]] = defaultdict(list)
    for bar in sorted(bars_5m, key=lambda b: b.ts):
        local = _normalize_ts(bar.ts)
        by_day[local.date()].append(bar)

    out: list[Bar] = []
    for day in sorted(by_day):
        group = sorted(by_day[day], key=lambda b: b.ts)
        out.append(
            Bar(
                ts=datetime.combine(day, OPEN, tzinfo=IST),
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )
    return out


def load_db_candles_5m(session: Session, symbol: str, max_rows: int) -> list[Bar]:
    """Load the most recent `max_rows` completed 5m bars for `symbol`, sorted oldest first."""
    rows = list(
        session.scalars(
            select(Candle5m)
            .where(Candle5m.symbol == symbol)
            .order_by(Candle5m.ts.desc())
            .limit(max_rows)
        )
    )
    rows.reverse()
    return [
        Bar(
            ts=_normalize_ts(r.ts),
            open=r.open,
            high=r.high,
            low=r.low,
            close=r.close,
            volume=r.volume,
        )
        for r in rows
    ]


def fetch_live_intraday_1m(
    symbol: str,
    token: str,
    now_ist_dt: datetime,
    *,
    ttl_seconds: float = CACHE_TTL_SECONDS,
    monotonic_fn: Callable[[], float] = pytime.monotonic,
    bar_fetcher: Callable[[str, str, datetime], list[Bar]] | None = None,
) -> list[Bar]:
    """Fetch today's 1m bars for a single symbol with a 60s in-memory TTL cache."""
    session_date = now_ist_dt.date()
    cache_key = (symbol, session_date)
    now_mono = monotonic_fn()

    cached = _INTRADAY_CACHE.get(cache_key)
    if cached is not None:
        cached_at, cached_bars = cached
        if (now_mono - cached_at) < ttl_seconds:
            return cached_bars

    if bar_fetcher is not None:
        bars = bar_fetcher(symbol, token, now_ist_dt)
    else:
        source = UpstoxBarSource(token, {symbol: NIFTY50[symbol]}, workers=1, retries=1)
        pairs = source.bars_between(ist_midnight(now_ist_dt), now_ist_dt)
        bars = [bar for _, bar in pairs]

    ordered = sorted(
        (
            Bar(
                ts=_normalize_ts(b.ts),
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
            for b in bars
        ),
        key=lambda b: b.ts,
    )

    expired_keys = [
        k for k, (ts, _) in _INTRADAY_CACHE.items() if (now_mono - ts) >= ttl_seconds
    ]
    for k in expired_keys:
        _INTRADAY_CACHE.pop(k, None)

    _INTRADAY_CACHE[cache_key] = (now_mono, ordered)
    return ordered


def _merge_bars(base: Sequence[Bar], overlay: Sequence[Bar]) -> list[Bar]:
    merged: dict[datetime, Bar] = {_normalize_ts(b.ts): b for b in base}
    for b in overlay:
        merged[_normalize_ts(b.ts)] = b
    return [merged[ts] for ts in sorted(merged)]


def get_chart_candles_data(
    session: Session,
    symbol: str,
    timeframe: ChartTimeframe = "5m",
    limit: int = 200,
    *,
    upstox_token: str | None = None,
    now: datetime | None = None,
    intraday_fetcher: Callable[[str, str, datetime], list[Bar]] | None = None,
    monotonic_fn: Callable[[], float] = pytime.monotonic,
) -> ChartCandlesResponse:
    """Build OHLCV candles, session stats, and technical indicators for a NIFTY 50 ticker."""
    sym = symbol.strip().upper()
    if sym not in NIFTY50:
        raise KeyError(sym)

    now_ist_dt = (now if now is not None else datetime.now(IST)).astimezone(IST)
    if timeframe == "1D":
        db_limit = 1500
    elif timeframe == "15m":
        db_limit = max(limit * 3, 250)
    else:
        db_limit = max(limit, 200)
    db_bars_5m = load_db_candles_5m(session, sym, db_limit)

    should_fetch_intraday = (
        bool(upstox_token)
        and is_trading_day(now_ist_dt.date())
        and now_ist_dt.time() >= OPEN
        and (
            timeframe == "1m"
            or now_ist_dt.time() < time(15, 45)
            or not db_bars_5m
            or db_bars_5m[-1].ts.astimezone(IST).date() < now_ist_dt.date()
        )
    )

    intraday_1m: list[Bar] = []
    if should_fetch_intraday and upstox_token:
        try:
            intraday_1m = fetch_live_intraday_1m(
                sym,
                upstox_token,
                now_ist_dt,
                monotonic_fn=monotonic_fn,
                bar_fetcher=intraday_fetcher,
            )
        except BarSourceError as exc:
            log.warning("Live intraday fetch skipped for chart %s: %s", sym, exc)
            intraday_1m = []

    used_live = len(intraday_1m) > 0
    if used_live:
        completed_5m_merged = _merge_bars(db_bars_5m, aggregate_5m(intraday_1m))
        chart_5m_merged = _merge_bars(db_bars_5m, _aggregate_5m_chart(intraday_1m))
    else:
        completed_5m_merged = list(db_bars_5m)
        chart_5m_merged = list(db_bars_5m)

    if timeframe == "1m":
        output_bars = [
            b for b in intraday_1m if OPEN <= _normalize_ts(b.ts).time() < CLOSE
        ]
    elif timeframe == "5m":
        output_bars = chart_5m_merged
    elif timeframe == "15m":
        output_bars = resample_5m_to_15m(chart_5m_merged)
    else:
        output_bars = resample_5m_to_1d(chart_5m_merged)

    output_bars = output_bars[-limit:]

    if used_live and db_bars_5m:
        source_label = "live_intraday+db"
    elif used_live:
        source_label = "live_intraday"
    else:
        source_label = "db_candles_5m"

    stats_bars: list[Bar] = []
    if used_live:
        session_bars = [b for b in intraday_1m if OPEN <= _normalize_ts(b.ts).time() < CLOSE]
        stats_bars = session_bars if session_bars else intraday_1m
    elif chart_5m_merged:
        latest_date = _normalize_ts(chart_5m_merged[-1].ts).date()
        stats_bars = [b for b in chart_5m_merged if _normalize_ts(b.ts).date() == latest_date]

    ltp = f"{stats_bars[-1].close:.2f}" if stats_bars else None
    day_high = f"{max(b.high for b in stats_bars):.2f}" if stats_bars else None
    day_low = f"{min(b.low for b in stats_bars):.2f}" if stats_bars else None
    day_volume = sum(b.volume for b in stats_bars) if stats_bars else 0

    ind = latest_indicators(completed_5m_merged)
    if ind is not None:
        if ind.ema_fast > ind.ema_slow:
            trend = "BULLISH"
        elif ind.ema_fast < ind.ema_slow:
            trend = "BEARISH"
        else:
            trend = "NEUTRAL"
        indicators = ChartIndicatorsResponse(
            ema_fast=f"{ind.ema_fast:.2f}",
            ema_slow=f"{ind.ema_slow:.2f}",
            rsi_14=round(float(ind.rsi), 2),
            atr_14=f"{ind.atr:.2f}",
            vwap=f"{ind.vwap:.2f}" if ind.vwap is not None else None,
            volume_avg=f"{ind.volume_avg:.0f}",
            trend=trend,
            warmed_up=True,
        )
    else:
        indicators = ChartIndicatorsResponse(warmed_up=False)

    candles = [
        ChartCandleItem(
            time=int(b.ts.timestamp()),
            open=f"{b.open:.2f}",
            high=f"{b.high:.2f}",
            low=f"{b.low:.2f}",
            close=f"{b.close:.2f}",
            volume=b.volume,
        )
        for b in output_bars
    ]

    return ChartCandlesResponse(
        symbol=sym,
        timeframe=timeframe,
        source=source_label,
        candles=candles,
        ltp=ltp,
        day_high=day_high,
        day_low=day_low,
        day_volume=day_volume,
        indicators=indicators,
    )
