"""Detection engine for corporate earnings announcements and board meeting circulars (WP-50).

Extracts corporate earnings events from exchange filings, corporate announcements,
and news feeds. Pure Python: zero SQLAlchemy, FastAPI, or network dependencies.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

from app.earnings.models import EarningsEvent, EarningsStatus
from app.market_clock import IST
from app.news.entity_linker import NIFTY50_ALIASES, NewsEntityLinker

MONTH_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

# Regex patterns for detecting scheduled board meetings to consider financial results
BOARD_MEETING_PATTERNS = [
    re.compile(
        r"\b(?:board\s+meeting|to\s+consider|to\s+approve|intimation\s+of\s+board\s+meeting)\b.*?"
        r"\b(?:financial\s+results|unaudited\s+results|audited\s+results|quarterly\s+results|q[1-4]\s+results)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\b(?:financial\s+results|quarterly\s+results|q[1-4]\s+results)\b.*?"
        r"\b(?:board\s+meeting|to\s+be\s+considered|scheduled\s+on|to\s+meet\s+on)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\bboard\s+to\s+meet\s+on\b.*?\b(?:results|dividend|q[1-4])\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\b(?:regulation\s+29|reg\s+29)\b.*?\b(?:financial\s+results|unaudited|quarterly\s+results|board\s+meeting)\b",
        re.IGNORECASE | re.DOTALL,
    ),
]

# Regex patterns for detecting declared / released financial results
RESULTS_DECLARED_PATTERNS = [
    re.compile(
        r"\b(?:declares|reports|posts|announces|unveils)\b.*?"
        r"\b(?:q[1-4]\s+(?:net\s+)?profit|quarterly\s+results|financial\s+results|earnings)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\bq[1-4]\s+(?:pat|net\s+profit|revenue|ebitda)\s+(?:rises|falls|surges|drops|jumps|declines|up|down)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\b(?:outcome\s+of\s+board\s+meeting|submission\s+of\s+financial\s+results).*?\b(?:financial\s+results|unaudited|audited)\b",
        re.IGNORECASE | re.DOTALL,
    ),
]

# Meeting context trigger pattern to pinpoint board meeting date over publication/intimation date
MEETING_CONTEXT_PATTERN = re.compile(
    r"\b(?:meeting\s+(?:is\s+)?(?:scheduled|to\s+be\s+held|held)|scheduled\s+on|to\s+meet\s+on|board\s+meets\s+on|results\s+on|held\s+on)\b[:\s\-]+([^\n;.]+)",
    re.IGNORECASE,
)

# Date extraction regex patterns:
# 1. ISO format: 2026-11-25 or 2026-1-5
DATE_ISO_PATTERN = re.compile(r"\b(202[4-9])-(0?[1-9]|1[0-2])-([0-2]?[0-9]|3[01])\b")

# 2. DD-MM-YYYY or DD/MM/YYYY or DD.MM.YYYY: 25-11-2026, 25/11/2026, 25.11.2026
DATE_DMY_NUM_PATTERN = re.compile(
    r"\b([0-2]?[0-9]|3[01])[-/.](0?[1-9]|1[0-2])[-/.](202[4-9])\b"
)

# 3. Text Month with Day & Year: "November 25, 2026", "Nov 25 2026", "25-Nov-2026"
DATE_TEXT_PATTERN_1 = re.compile(
    r"\b([0-2]?[0-9]|3[01])(?:st|nd|rd|th)?[\s\-]+([a-zA-Z]+)[\s,\-]+(202[4-9])\b"
)
DATE_TEXT_PATTERN_2 = re.compile(
    r"\b([a-zA-Z]+)[\s\-]+([0-2]?[0-9]|3[01])(?:st|nd|rd|th)?[\s,\-]+(202[4-9])\b"
)

# 4. Text Month with Day (without explicit year, inferred from reference_date):
# "28th November", "28 Nov", "November 28", "Nov 28"
DATE_TEXT_NO_YEAR_1 = re.compile(
    r"\b([0-2]?[0-9]|3[01])(?:st|nd|rd|th)?[\s\-]+([a-zA-Z]+)\b"
)
DATE_TEXT_NO_YEAR_2 = re.compile(
    r"\b([a-zA-Z]+)[\s\-]+([0-2]?[0-9]|3[01])(?:st|nd|rd|th)?\b"
)

# Fiscal quarter patterns
QUARTER_EXPLICIT_PATTERN = re.compile(
    r"\b(Q[1-4])\s*(?:FY\s*(\d{2,4}))?\b", re.IGNORECASE
)
QUARTER_ENDED_PATTERN = re.compile(
    r"\bquarter\s+(?:and\s+half\s+year\s+)?ended\s*(?:[0-3]?[0-9](?:st|nd|rd|th)?[\s,\-]+)?([a-zA-Z]+)(?:[\s,\-]+(202[4-9]))?\b",
    re.IGNORECASE,
)

_LINKER = NewsEntityLinker()


def _parse_date_segment(text: str, reference_date: date | None = None) -> date | None:
    """Attempt parsing a single date from a short text segment."""
    if not text:
        return None

    # Check ISO format: YYYY-MM-DD
    iso_match = DATE_ISO_PATTERN.search(text)
    if iso_match:
        try:
            return date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
        except ValueError:
            pass

    # Check Day-Month-Year text format: e.g. "25th November 2026" or "25-Nov-2026"
    t1_match = DATE_TEXT_PATTERN_1.search(text)
    if t1_match:
        day_str, m_str, year_str = t1_match.groups()
        m_lower = m_str.lower()
        if m_lower in MONTH_MAP:
            try:
                return date(int(year_str), MONTH_MAP[m_lower], int(day_str))
            except ValueError:
                pass

    # Check Month-Day-Year text format: e.g. "November 25, 2026"
    t2_match = DATE_TEXT_PATTERN_2.search(text)
    if t2_match:
        m_str, day_str, year_str = t2_match.groups()
        m_lower = m_str.lower()
        if m_lower in MONTH_MAP:
            try:
                return date(int(year_str), MONTH_MAP[m_lower], int(day_str))
            except ValueError:
                pass

    # Check DD-MM-YYYY or DD/MM/YYYY or DD.MM.YYYY
    dmy_match = DATE_DMY_NUM_PATTERN.search(text)
    if dmy_match:
        try:
            return date(int(dmy_match.group(3)), int(dmy_match.group(2)), int(dmy_match.group(1)))
        except ValueError:
            pass

    # Text Month without explicit year -> infer year from reference_date
    ref_d = reference_date or datetime.now(IST).date()
    t1_ny = DATE_TEXT_NO_YEAR_1.search(text)
    if t1_ny:
        day_str, m_str = t1_ny.groups()
        m_lower = m_str.lower()
        if m_lower in MONTH_MAP:
            t_month = MONTH_MAP[m_lower]
            yr = ref_d.year
            # Cross-year boundary: announcing in Dec for Jan meeting
            if ref_d.month >= 11 and t_month <= 2:
                yr += 1
            elif ref_d.month <= 2 and t_month >= 11:
                yr -= 1
            try:
                return date(yr, t_month, int(day_str))
            except ValueError:
                pass

    t2_ny = DATE_TEXT_NO_YEAR_2.search(text)
    if t2_ny:
        m_str, day_str = t2_ny.groups()
        m_lower = m_str.lower()
        if m_lower in MONTH_MAP:
            t_month = MONTH_MAP[m_lower]
            yr = ref_d.year
            if ref_d.month >= 11 and t_month <= 2:
                yr += 1
            elif ref_d.month <= 2 and t_month >= 11:
                yr -= 1
            try:
                return date(yr, t_month, int(day_str))
            except ValueError:
                pass

    return None


def extract_date_from_text(text: str, reference_date: date | None = None) -> date | None:
    """Extract a calendar date from announcement text using regex heuristics.

    Prioritizes dates following meeting trigger phrases ('scheduled on', 'held on',
    'to meet on') over intimation/circular publication dates.
    """
    if not text:
        return None

    # 1. Search for meeting context first to avoid picking up intimation/circular date
    ctx_match = MEETING_CONTEXT_PATTERN.search(text)
    if ctx_match:
        ctx_snippet = ctx_match.group(1)
        parsed = _parse_date_segment(ctx_snippet, reference_date=reference_date)
        if parsed is not None:
            return parsed

    # 2. Fall back to parsing the full text linearly
    return _parse_date_segment(text, reference_date=reference_date)


def extract_quarter_from_text(text: str, fallback_date: date | None = None) -> str:
    """Extract or infer fiscal quarter string (e.g. 'Q2 FY27') from text and date.

    Indian financial year runs from April 1 to March 31.
    - Q1: April - June (results in July - August)
    - Q2: July - September (results in October - November)
    - Q3: October - December (results in January - February)
    - Q4: January - March (results in April - May)
    """
    ref_d = fallback_date or datetime.now(IST).date()

    if text:
        # Check explicit Q1-Q4
        match = QUARTER_EXPLICIT_PATTERN.search(text)
        if match:
            q_part = match.group(1).upper()
            yr_part = match.group(2)
            if yr_part:
                yr_clean = yr_part[-2:]
                return f"{q_part} FY{yr_clean}"
            elif fallback_date:
                fy_year = fallback_date.year if fallback_date.month <= 3 else fallback_date.year + 1
                return f"{q_part} FY{str(fy_year)[-2:]}"
            return f"{q_part} FY27"

        # Check 'quarter ended September 30, 2026' pattern
        qe_match = QUARTER_ENDED_PATTERN.search(text)
        if qe_match:
            m_str, yr_str = qe_match.groups()
            m_lower = m_str.lower()
            if m_lower in MONTH_MAP:
                end_m = MONTH_MAP[m_lower]
                yr = int(yr_str) if yr_str else ref_d.year
                fy_year = yr if end_m <= 3 else yr + 1
                fy_str = f"FY{str(fy_year)[-2:]}"
                if end_m in (5, 6, 7):
                    return f"Q1 {fy_str}"
                elif end_m in (8, 9, 10):
                    return f"Q2 {fy_str}"
                elif end_m in (11, 12, 1):
                    return f"Q3 {fy_str}"
                elif end_m in (2, 3, 4):
                    return f"Q4 {fy_str}"

    # Infer from announcement date month
    m = ref_d.month
    y = ref_d.year
    fy_year = y if m <= 3 else y + 1
    fy_str = f"FY{str(fy_year)[-2:]}"

    if m in (7, 8):
        return f"Q1 {fy_str}"
    elif m in (10, 11):
        return f"Q2 {fy_str}"
    elif m in (1, 2):
        return f"Q3 {fy_str}"
    elif m in (4, 5):
        return f"Q4 {fy_str}"
    elif m in (9, 12, 3, 6):
        # Transitional boundary months
        if m == 12:
            return f"Q3 {fy_str}"
        elif m == 9:
            return f"Q2 {fy_str}"
        elif m == 3:
            return f"Q4 {fy_str}"
        else:
            return f"Q1 {fy_str}"

    return f"Q2 {fy_str}"


def find_symbol_in_text(text: str) -> str | None:
    """Find matching NIFTY 50 ticker symbol in announcement text using NewsEntityLinker."""
    if not text:
        return None

    # 1. Use the canonical NewsEntityLinker
    res = _LINKER.link(text)
    if res.primary_ticker:
        return res.primary_ticker

    # 2. Fallback boundary regex check against canonical dictionary
    norm = text.upper()
    for symbol, aliases in NIFTY50_ALIASES.items():
        if re.search(rf"\b{re.escape(symbol)}\b", norm):
            return symbol
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias.upper())}\b", norm):
                return symbol

    return None


class EarningsDetector:
    """Detects corporate earnings board meetings and results declarations from announcements."""

    def __init__(self, blackout_days: int = 1) -> None:
        self.blackout_days = blackout_days

    def detect_announcement(
        self,
        title: str,
        summary: str | None = None,
        published_at: datetime | None = None,
        announcement_id: str | None = None,
        source: str = "EXCHANGE_FILING",
        primary_ticker: str | None = None,
    ) -> EarningsEvent | None:
        """Analyze an announcement headline/summary and generate an EarningsEvent if detected.

        Args:
            title: Headline or subject of the disclosure.
            summary: Body text or summary of the disclosure.
            published_at: Timestamp when announcement was published.
            announcement_id: Optional ID of the underlying news item.
            source: Source identifier.
            primary_ticker: Optional pre-linked ticker symbol.

        Returns:
            EarningsEvent if a valid earnings announcement was detected, else None.
        """
        full_text = f"{title} {summary or ''}"
        symbol = primary_ticker or find_symbol_in_text(full_text)
        if not symbol:
            return None

        # Normalize TATAMOTORS to TMPV for universe alignment if detected
        if symbol == "TATAMOTORS":
            symbol = "TMPV"

        pub_dt = published_at or datetime.now(UTC)
        pub_date = pub_dt.astimezone(IST).date()

        # 1. Check for RESULTS DECLARED / PUBLISHED
        is_declared = any(p.search(full_text) for p in RESULTS_DECLARED_PATTERNS)
        # 2. Check for BOARD MEETING SCHEDULED / UPCOMING
        is_scheduled = any(p.search(full_text) for p in BOARD_MEETING_PATTERNS)

        if not (is_declared or is_scheduled):
            return None

        # Extract meeting or declaration date with published_at date as reference
        extracted_d = extract_date_from_text(full_text, reference_date=pub_date)
        ann_date = extracted_d or pub_date

        # Extract or infer fiscal quarter
        quarter = extract_quarter_from_text(full_text, fallback_date=ann_date)

        company_name = NIFTY50_ALIASES.get(symbol, [symbol])[0]
        event_id = f"earn_{symbol.lower()}_{quarter.replace(' ', '').lower()}"

        if is_declared:
            # Results released -> status ANNOUNCED, blackout lifted
            event = EarningsEvent(
                id=event_id,
                symbol=symbol,
                company_name=company_name,
                announcement_date=ann_date,
                fiscal_quarter=quarter,
                status=EarningsStatus.ANNOUNCED.value,
                blackout_active=False,
                source=source,
                raw_announcement_id=announcement_id,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
            event.refresh_blackout_state(as_of=pub_date, blackout_days=self.blackout_days)
            return event
        else:
            # Board meeting scheduled -> status UPCOMING / BLACKOUT_ACTIVE
            event = EarningsEvent(
                id=event_id,
                symbol=symbol,
                company_name=company_name,
                announcement_date=ann_date,
                fiscal_quarter=quarter,
                status=EarningsStatus.UPCOMING.value,
                blackout_active=False,
                source=source,
                raw_announcement_id=announcement_id,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
            event.refresh_blackout_state(as_of=pub_date, blackout_days=self.blackout_days)
            return event

    def detect_batch(
        self,
        announcements: Sequence[dict[str, Any]],
    ) -> list[EarningsEvent]:
        """Detect earnings events from a batch of announcement dictionaries."""
        events: list[EarningsEvent] = []
        for ann in announcements:
            title = str(ann.get("title") or "")
            summary = ann.get("summary")
            pub_at = ann.get("published_at")
            ann_id = str(ann.get("id")) if ann.get("id") else None
            source = str(ann.get("source") or "EXCHANGE_FILING")
            p_ticker = ann.get("primary_ticker")

            ev = self.detect_announcement(
                title=title,
                summary=summary,
                published_at=pub_at,
                announcement_id=ann_id,
                source=source,
                primary_ticker=p_ticker,
            )
            if ev:
                events.append(ev)
        return events
