"""NSE session clock (IST). Holidays come from app.nse_holidays (WP-12)."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.nse_holidays import is_holiday

IST = ZoneInfo("Asia/Kolkata")

PRE_OPEN = time(9, 0)
OPEN = time(9, 15)
CLOSING = time(15, 15)  # intraday square-off window begins
CLOSE = time(15, 30)
TICK_WINDOW = (time(8, 55), time(16, 0))


def now_ist() -> datetime:
    return datetime.now(IST)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and not is_holiday(d)


def in_tick_window(at: datetime) -> bool:
    """True on a trading day from the first to the last tick time (08:55-16:00 IST, inclusive).

    The tick engine checks this in memory before it touches the database.
    """
    local = at.astimezone(IST)
    return is_trading_day(local.date()) and TICK_WINDOW[0] <= local.time() <= TICK_WINDOW[1]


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

