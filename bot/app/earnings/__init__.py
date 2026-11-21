"""Corporate quarterly earnings calendar and announcement detection module (WP-50)."""

from app.earnings.calendar import (
    build_risk_earnings_calendar,
    evaluate_blackout_gate,
    format_earnings_summary,
    get_active_blackouts,
)
from app.earnings.detector import (
    EarningsDetector,
    extract_date_from_text,
    extract_quarter_from_text,
    find_symbol_in_text,
)
from app.earnings.models import EarningsEvent, EarningsStatus
from app.earnings.store import (
    bulk_upsert_earnings_events,
    load_active_blackouts,
    load_earnings_calendar,
    load_risk_earnings_calendar,
    seed_default_earnings,
    upsert_earnings_event,
)

__all__ = [
    "EarningsDetector",
    "EarningsEvent",
    "EarningsStatus",
    "build_risk_earnings_calendar",
    "bulk_upsert_earnings_events",
    "evaluate_blackout_gate",
    "extract_date_from_text",
    "extract_quarter_from_text",
    "find_symbol_in_text",
    "format_earnings_summary",
    "get_active_blackouts",
    "load_active_blackouts",
    "load_earnings_calendar",
    "load_risk_earnings_calendar",
    "seed_default_earnings",
    "upsert_earnings_event",
]
