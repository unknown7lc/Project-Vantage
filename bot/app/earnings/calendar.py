"""Corporate earnings calendar operations and Gate RC-09 blackout evaluation (WP-50).

Pure Python: zero SQLAlchemy, FastAPI, or network dependencies.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from app.earnings.models import EarningsEvent, EarningsStatus
from app.market_clock import IST


def build_risk_earnings_calendar(
    events: Sequence[EarningsEvent],
    as_of: date | None = None,
) -> dict[str, date]:
    """Build the symbol -> announcement_date mapping consumed by MarketRiskState for Gate RC-09.

    Only unannounced upcoming events on or after `as_of` (or currently in blackout) are included.
    If multiple events exist for a symbol, the earliest upcoming announcement date is retained.

    Args:
        events: Sequence of corporate earnings events.
        as_of: Current reference date in IST (defaults to today IST).

    Returns:
        dict[str, date] mapping symbol to announcement date.
    """
    ref_date = as_of or datetime.now(IST).date()
    calendar: dict[str, date] = {}

    for ev in events:
        # Announced results lift the blackout window and do not block entries
        if ev.status == EarningsStatus.ANNOUNCED.value:
            continue

        # Ignore lapsed events that passed without results and without active blackout
        if ev.announcement_date < ref_date:
            continue

        sym = ev.symbol.upper()
        # Keep the earliest upcoming announcement date for each symbol
        if sym not in calendar or ev.announcement_date < calendar[sym]:
            calendar[sym] = ev.announcement_date

        # Alias synchronization between TMPV and TATAMOTORS
        if sym == "TATAMOTORS" and (
            "TMPV" not in calendar or ev.announcement_date < calendar["TMPV"]
        ):
            calendar["TMPV"] = ev.announcement_date
        elif sym == "TMPV" and (
            "TATAMOTORS" not in calendar or ev.announcement_date < calendar["TATAMOTORS"]
        ):
            calendar["TATAMOTORS"] = ev.announcement_date

    return calendar


def get_active_blackouts(
    events: Sequence[EarningsEvent],
    as_of: date | None = None,
    blackout_days: int = 1,
) -> list[EarningsEvent]:
    """Retrieve all corporate earnings events whose Gate RC-09 blackout window is active.

    Args:
        events: Sequence of earnings events.
        as_of: Reference date in IST.
        blackout_days: Days before announcement date (default 1 = T-1).

    Returns:
        List of earnings events with active blackout window, sorted by announcement date.
    """
    ref_date = as_of or datetime.now(IST).date()
    active_blackouts: list[EarningsEvent] = []

    for ev in events:
        st, is_active, start_dt, end_dt = ev.compute_blackout_window(
            as_of=ref_date,
            blackout_days=blackout_days,
        )
        if is_active:
            ev.status = st
            ev.blackout_active = True
            ev.blackout_start = start_dt
            ev.blackout_end = end_dt
            active_blackouts.append(ev)

    active_blackouts.sort(key=lambda e: (e.announcement_date, e.symbol))
    return active_blackouts


def evaluate_blackout_gate(
    symbol: str,
    announcement_date: date | None,
    as_of: date,
    blackout_days: int = 1,
    horizon: str = "INTRADAY",
    swing_max_hold: int = 10,
    strategy: str = "",
) -> tuple[bool, str]:
    """Pure evaluation of Gate RC-09 pre-announcement earnings blackout.

    Args:
        symbol: Ticker symbol being evaluated.
        announcement_date: Next earnings announcement date (or None).
        as_of: Current date in IST.
        blackout_days: Intraday blackout window in days (default 1).
        horizon: Trade horizon ('INTRADAY' or 'SWING').
        swing_max_hold: Swing holding window in days (default 10).
        strategy: Strategy name (earnings-specialized strategies bypass blackout).

    Returns:
        (passed, reason_message)
    """
    if strategy in ("earnings_event", "earnings_drift"):
        return True, "Earnings announcement owned by specialized earnings strategy"

    if announcement_date is None:
        return True, "No upcoming earnings release in blackout window"

    days_until = (announcement_date - as_of).days

    # Intraday T-1 pre-announcement blackout (0 = today, 1 = tomorrow)
    if 0 <= days_until <= blackout_days:
        return False, f"{symbol} in T-{days_until} blackout (results on {announcement_date})"

    # Swing horizon check: results inside planned holding duration
    if horizon.upper() == "SWING" and 0 <= days_until <= swing_max_hold:
        msg = (
            f"{symbol} has results on {announcement_date} inside swing "
            f"hold window ({swing_max_hold} days)"
        )
        return False, msg

    return True, "No upcoming earnings release in blackout window"


def format_earnings_summary(event: EarningsEvent) -> dict[str, Any]:
    """Format an earnings event for decision journal transparent reporting."""
    return {
        "event_id": event.id,
        "symbol": event.symbol,
        "fiscal_quarter": event.fiscal_quarter,
        "announcement_date": event.announcement_date.isoformat(),
        "status": event.status,
        "blackout_active": event.blackout_active,
        "actual_eps": event.actual_eps,
        "consensus_eps": event.consensus_eps,
        "surprise_pct": event.surprise_pct,
    }
