"""WP-12 session clock and NSE holiday calendar."""

from datetime import date, datetime

from app.market_clock import (
    IST,
    expected_ticks_so_far,
    in_tick_window,
    is_trading_day,
    session_phase,
)
from app.nse_holidays import calendar_covers, holiday_name


def at(day: str, hh: int, mm: int) -> datetime:
    y, m, d = (int(x) for x in day.split("-"))
    return datetime(y, m, d, hh, mm, tzinfo=IST)


def test_weekdays_trade_and_weekends_do_not():
    assert is_trading_day(date(2026, 11, 23))  # Monday
    assert not is_trading_day(date(2026, 11, 21))  # Saturday
    assert not is_trading_day(date(2026, 11, 22))  # Sunday


def test_listed_holidays_are_not_trading_days():
    assert not is_trading_day(date(2026, 11, 24))
    assert not is_trading_day(date(2026, 12, 25))
    assert holiday_name(date(2026, 12, 25)) == "Christmas"
    assert is_trading_day(date(2026, 11, 25))


def test_session_phase_on_a_trading_day():
    assert session_phase(at("2026-11-23", 9, 0)) == "pre_open"
    assert session_phase(at("2026-11-23", 10, 0)) == "open"
    assert session_phase(at("2026-11-23", 15, 15)) == "closing"
    assert session_phase(at("2026-11-23", 15, 30)) == "closed"


def test_session_phase_is_closed_all_day_on_a_holiday():
    assert session_phase(at("2026-11-24", 10, 0)) == "closed"


def test_tick_window_edges_are_inclusive():
    assert not in_tick_window(at("2026-11-23", 8, 54))
    assert in_tick_window(at("2026-11-23", 8, 55))
    assert in_tick_window(at("2026-11-23", 16, 0))
    assert not in_tick_window(at("2026-11-23", 16, 1))


def test_no_tick_window_on_a_holiday_or_weekend():
    assert not in_tick_window(at("2026-11-24", 10, 0))
    assert not in_tick_window(at("2026-11-21", 10, 0))


def test_expected_ticks_so_far():
    assert expected_ticks_so_far(at("2026-11-23", 8, 54)) == 0
    assert expected_ticks_so_far(at("2026-11-23", 8, 55)) == 1
    assert expected_ticks_so_far(at("2026-11-23", 16, 0)) == 426
    assert expected_ticks_so_far(at("2026-11-23", 18, 0)) == 426
    assert expected_ticks_so_far(at("2026-11-24", 10, 0)) == 0


def test_calendar_covers_only_loaded_years():
    assert calendar_covers(date(2026, 11, 23))
    assert not calendar_covers(date(2027, 1, 4))