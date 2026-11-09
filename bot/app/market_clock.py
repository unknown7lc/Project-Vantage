"""Minimal NSE session clock (IST). WP-12 (Shaan) adds the exchange holiday calendar."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

PRE_OPEN = time(9, 0)
OPEN = time(9, 15)
CLOSING = time(15, 15)  # intraday square-off window begins
CLOSE = time(15, 30)
TICK_WINDOW = (time(8, 55), time(16, 0))


def now_ist() -> datetime:
    return datetime.now(IST)


def is_trading_day(d: date) -> bool:
    # TODO(WP-12): consult the NSE holiday calendar.
    return d.weekday() < 5


def session_phase(at: datetime) -> str:
    """Returns one of the contract values: pre_open | open | closing | closed."""
    local = at.astimezone(IST)
    if not is_trading_day(local.date()):
        return "closed"
    t = local.time()
    if PRE_OPEN <= t < OPEN:
        return "pre_open"
    if OPEN <= t < CLOSING:
        return "open"
    if CLOSING <= t < CLOSE:
        return "closing"
    return "closed"


def ist_midnight(at: datetime) -> datetime:
    local = at.astimezone(IST)
    return datetime.combine(local.date(), time(0), tzinfo=IST)


def expected_ticks_so_far(at: datetime) -> int:
    """Number of one-minute ticks that should have fired today up to `at`."""
    local = at.astimezone(IST)
    if not is_trading_day(local.date()):
        return 0
    start = datetime.combine(local.date(), TICK_WINDOW[0], tzinfo=IST)
    end = datetime.combine(local.date(), TICK_WINDOW[1], tzinfo=IST)
    if local < start:
        return 0
    elapsed = min(local, end) - start
    return elapsed // timedelta(minutes=1) + 1

