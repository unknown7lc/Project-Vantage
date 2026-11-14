"""NSE equity-segment weekday trading holidays (IST dates).

2026 lists only the closures from 13 Nov onward (the next 2026 closures at the time of writing).
Earlier 2026 closures, and the full history WP-81 needs for the 2-year backtest, are not
here. Add the next year's list when NSE publishes its circular; until then `calendar_covers`
returns False for that year and the tick engine reports a warning (weekday fallback).
Ad hoc closures happen mid-year: add the date and deploy.
"""

from datetime import date

HOLIDAYS: dict[date, str] = {
    date(2026, 11, 24): "Guru Nanak Jayanti",
    date(2026, 12, 25): "Christmas",
}

COVERED_YEARS: frozenset[int] = frozenset({2026})


def is_holiday(d: date) -> bool:
    return d in HOLIDAYS


def holiday_name(d: date) -> str | None:
    return HOLIDAYS.get(d)


def calendar_covers(d: date) -> bool:
    """False for a year whose holiday list has not been added yet."""
    return d.year in COVERED_YEARS