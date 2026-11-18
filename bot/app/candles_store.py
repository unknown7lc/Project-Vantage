"""WP-21 D-035: persistence layer for 5-minute bars in the candles_5m table.

Three public functions:
- upsert_candles_5m  : idempotent bulk write of 5-minute bars (after-close and backfill).
- load_warmup_bars   : read the last N sessions of bars for indicator warm-up.
- persist_session_bars: aggregate today's 1-minute bars into 5-minute and upsert them.

Pure database helpers—no network calls, no clock reads. The caller decides *when* to call
them and supplies the session and the data.
"""

import logging
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.bars import aggregate_5m_by_symbol
from app.market_clock import CLOSE, IST, OPEN, is_trading_day
from app.models import Candle5m
from app.paper.fills import Bar

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# write
# ---------------------------------------------------------------------------

def upsert_candles_5m(
    session: Session,
    bars: Sequence[tuple[str, Bar]],
) -> int:
    """Idempotent bulk upsert of (symbol, Bar) pairs into candles_5m.

    Returns the number of rows upserted. Uses merge() so it works on both
    Postgres and SQLite (tests).
    """
    count = 0
    for symbol, bar in bars:
        existing = session.get(Candle5m, (symbol, bar.ts))
        if existing is not None:
            existing.open = bar.open
            existing.high = bar.high
            existing.low = bar.low
            existing.close = bar.close
            existing.volume = bar.volume
        else:
            session.add(Candle5m(
                symbol=symbol,
                ts=bar.ts,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            ))
        count += 1
    if count:
        session.flush()
    return count


# ---------------------------------------------------------------------------
# read (warm-up)
# ---------------------------------------------------------------------------

def _recent_trading_days(before: date, n: int) -> list[date]:
    """The last `n` completed trading days strictly before `before`."""
    days: list[date] = []
    d = before - timedelta(days=1)
    while len(days) < n:
        if d.weekday() < 5 and is_trading_day(d):
            days.append(d)
        d -= timedelta(days=1)
        if before - d > timedelta(days=30):
            break  # safety: do not scan forever
    return days


def load_warmup_bars(
    session: Session,
    symbols: Sequence[str],
    today: date,
    n_sessions: int = 3,
) -> dict[str, list[Bar]]:
    """Read the last `n_sessions` completed sessions of 5-minute bars from candles_5m.

    Returns {symbol: [Bar, ...]} sorted oldest first per symbol, ready to be fed
    into IndicatorCalculator.update() in order.
    """
    days = _recent_trading_days(today, n_sessions)
    if not days:
        return {}

    # Build the timestamp range: earliest session open to latest session close.
    earliest = datetime.combine(min(days), OPEN, tzinfo=IST)
    latest = datetime.combine(max(days), CLOSE, tzinfo=IST)

    rows = session.scalars(
        select(Candle5m)
        .where(
            Candle5m.symbol.in_(list(symbols)),
            Candle5m.ts >= earliest,
            Candle5m.ts < latest,
        )
        .order_by(Candle5m.ts)
    ).all()

    result: dict[str, list[Bar]] = {}
    valid_dates = set(days)
    for row in rows:
        # SQLite returns naive datetimes; attach IST (candle open times are IST-aligned).
        ts = row.ts if row.ts.tzinfo is not None else row.ts.replace(tzinfo=IST)
        row_date = ts.astimezone(IST).date()
        if row_date not in valid_dates:
            continue  # skip bars from non-trading days (should not happen, but be safe)
        bar = Bar(
            ts=ts,
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume,
        )
        result.setdefault(row.symbol, []).append(bar)
    return result


# ---------------------------------------------------------------------------
# after-close: aggregate the day's 1-minute fetched bars and persist as 5m
# ---------------------------------------------------------------------------

def persist_session_bars(
    session: Session,
    fetched_1m: Sequence[tuple[str, Bar]],
) -> int:
    """Aggregate 1-minute bars into 5-minute and upsert into candles_5m.

    Called once after the market close. The caller supplies the full session's
    1-minute bars (as returned by BarSource.bars_between). Idempotent: safe to
    call on every tick after 15:30 because upsert_candles_5m overwrites.

    Returns the number of 5-minute candle rows upserted.
    """
    bars_5m = aggregate_5m_by_symbol(fetched_1m)
    if not bars_5m:
        return 0
    return upsert_candles_5m(session, bars_5m)
