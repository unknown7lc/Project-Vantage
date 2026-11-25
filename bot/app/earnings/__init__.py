"""Corporate earnings calendar, announcement detection, and extraction (WP-50 / WP-51)."""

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
from app.earnings.extractor import (
    EarningsReportExtractor,
    extract_financials_from_xbrl,
    extract_text_from_pdf_bytes,
    heuristic_extract_financials,
)
from app.earnings.models import (
    EarningsEvent,
    EarningsReport,
    EarningsStatus,
    HeadlineSurprise,
)
from app.earnings.signal import (
    EarningsSignalSnapshot,
    evaluate_earnings_surprise,
)
from app.earnings.store import (
    bulk_upsert_earnings_events,
    get_earnings_reports,
    get_latest_earnings_report,
    load_active_blackouts,
    load_earnings_calendar,
    load_recent_earnings_signals,
    load_risk_earnings_calendar,
    seed_default_earnings,
    seed_default_reports,
    upsert_earnings_event,
    upsert_earnings_report,
)

__all__ = [
    "EarningsDetector",
    "EarningsEvent",
    "EarningsReport",
    "EarningsReportExtractor",
    "EarningsSignalSnapshot",
    "EarningsStatus",
    "HeadlineSurprise",
    "build_risk_earnings_calendar",
    "bulk_upsert_earnings_events",
    "evaluate_blackout_gate",
    "evaluate_earnings_surprise",
    "extract_date_from_text",
    "extract_financials_from_xbrl",
    "extract_quarter_from_text",
    "extract_text_from_pdf_bytes",
    "find_symbol_in_text",
    "format_earnings_summary",
    "get_active_blackouts",
    "get_earnings_reports",
    "get_latest_earnings_report",
    "heuristic_extract_financials",
    "load_active_blackouts",
    "load_earnings_calendar",
    "load_recent_earnings_signals",
    "load_risk_earnings_calendar",
    "seed_default_earnings",
    "seed_default_reports",
    "upsert_earnings_event",
    "upsert_earnings_report",
]
