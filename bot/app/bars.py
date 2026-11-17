"""WP-21 bars: 5-minute aggregation (item 1) and the bar-cursor completeness guard (item 2).

Pure functions, no database, network or clock. The output is the same Bar the paper broker
consumes (tz-aware open time, OHLC as Decimal, integer volume).

Rules:
- Buckets are aligned to the session open (09:15 IST): 09:15, 09:20, ... 15:25. The session
  holds 375 one-minute bars, so it splits into exactly 75 buckets.
- A bucket is emitted only when all five of its 1-minute bars are present. A bucket with a
  missing minute is dropped, never filled or guessed, so an indicator never sees a bar built
  from partial data.
- Bars outside 09:15 <= open time < 15:30 IST are ignored.
- The same bar twice is collapsed; two different bars for the same minute raise ValueError
  (Upstox bars do not change once published, so that means a bug upstream).
- A 5-minute bar carries the bucket start as its ts, in IST.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.market_clock import CLOSE, IST, OPEN
from app.paper.fills import Bar

ONE_MINUTE = timedelta(minutes=1)
BUCKET_MINUTES = 5
BUCKET = timedelta(minutes=BUCKET_MINUTES)
# Upstox publishes a bar 17-32 s after its minute closes (measured 16 Nov 2026), so a minute
# still incomplete this long after it closed is a real gap, not a late bar.
SETTLE_GRACE = timedelta(seconds=120)


@dataclass(frozen=True, slots=True)
class BarGap:
    """A minute that stayed incomplete past the grace period: these symbols never showed up."""

    ts: datetime
    missing: tuple[str, ...]


def settled_bars(
    bars: Sequence[tuple[str, Bar]],
    expected: Collection[str] | None,
    now: datetime,
    grace: timedelta = SETTLE_GRACE,
) -> tuple[list[tuple[str, Bar]], list[BarGap]]:
    """WP-21 item 2: the bars the engine may take now, so its cursor cannot skip a late bar.

    A minute is complete when every expected symbol has a bar for it (`expected` None means the
    symbols present in `bars`). Walking the minutes oldest first, the first incomplete minute
    that is still inside its grace period holds back itself and every later bar; the next tick
    fetches them again. An incomplete minute past its grace period is a gap: it is accepted
    without the missing symbols and reported, so a halted stock or an Upstox outage can delay
    the engine by about two minutes at most, never stall it. Minutes with no bar at all are not
    looked at, because nothing later can be waiting behind them.
    """
    present: dict[datetime, set[str]] = defaultdict(set)
    for symbol, bar in bars:
        present[bar.ts].add(symbol)
    wanted = frozenset(s for s, _ in bars) if expected is None else frozenset(expected)

    cutoff: datetime | None = None
    gaps: list[BarGap] = []
    for ts in sorted(present):
        missing = wanted - present[ts]
        if not missing:
            continue
        if now >= ts + ONE_MINUTE + grace:
            gaps.append(BarGap(ts, tuple(sorted(missing))))
            continue
        cutoff = ts  # still inside its grace period: hold this minute and everything after
        break
    usable = [(s, b) for s, b in bars if cutoff is None or b.ts < cutoff]
    return usable, gaps


def bucket_start(ts: datetime) -> datetime | None:
    """Start (IST) of the 5-minute bucket holding `ts`, or None outside the session."""
    local = ts.astimezone(IST)
    session_open = datetime.combine(local.date(), OPEN, tzinfo=IST)
    session_close = datetime.combine(local.date(), CLOSE, tzinfo=IST)
    if not session_open <= local < session_close:
        return None
    return session_open + (local - session_open) // BUCKET * BUCKET


def aggregate_5m(bars: Iterable[Bar]) -> list[Bar]:
    """Complete 5-minute bars from the 1-minute bars of ONE symbol, oldest first."""
    buckets: dict[datetime, dict[datetime, Bar]] = defaultdict(dict)
    for bar in bars:
        start = bucket_start(bar.ts)
        if start is None:
            continue
        minutes = buckets[start]
        known = minutes.get(bar.ts)
        if known is not None and known != bar:
            raise ValueError(f"conflicting 1-minute bars at {bar.ts.isoformat()}")
        minutes[bar.ts] = bar

    out: list[Bar] = []
    for start in sorted(buckets):
        minutes = buckets[start]
        if set(minutes) != {start + ONE_MINUTE * i for i in range(BUCKET_MINUTES)}:
            continue  # incomplete: a minute is missing
        ordered = [minutes[ts] for ts in sorted(minutes)]
        out.append(
            Bar(
                ts=start,
                open=ordered[0].open,
                high=max(b.high for b in ordered),
                low=min(b.low for b in ordered),
                close=ordered[-1].close,
                volume=sum(b.volume for b in ordered),
            )
        )
    return out


def aggregate_5m_by_symbol(pairs: Iterable[tuple[str, Bar]]) -> list[tuple[str, Bar]]:
    """Same as aggregate_5m for (symbol, bar) pairs, as a BarSource returns them.

    Each symbol is aggregated on its own, so one symbol's gap never hides another's bar.
    The result is sorted by (bar ts, symbol), like the engine's own ordering.
    """
    per_symbol: dict[str, list[Bar]] = defaultdict(list)
    for symbol, bar in pairs:
        per_symbol[symbol].append(bar)
    merged = [
        (symbol, bar)
        for symbol, minute_bars in per_symbol.items()
        for bar in aggregate_5m(minute_bars)
    ]
    return sorted(merged, key=lambda item: (item[1].ts, item[0]))
