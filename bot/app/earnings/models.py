"""Domain models for corporate quarterly earnings calendar and announcement detection (WP-50).

Pure Python: zero SQLAlchemy, FastAPI, or network dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from app.market_clock import IST


class EarningsStatus(StrEnum):
    """Lifecycle status of a corporate quarterly earnings event."""

    UPCOMING = "UPCOMING"
    BLACKOUT_ACTIVE = "BLACKOUT_ACTIVE"
    ANNOUNCED = "ANNOUNCED"


class HeadlineSurprise(StrEnum):
    """Normalized headline surprise classification for quarterly earnings."""

    POSITIVE = "POSITIVE"
    NEUTRAL = "NEUTRAL"
    NEGATIVE = "NEGATIVE"


@dataclass
class EarningsReport:
    """Detailed quarterly corporate financial statements and extracted metrics (WP-51).

    Attributes:
        id: Unique identifier for the report (e.g. 'rep_tcs_q2fy27').
        symbol: NSE equity symbol (e.g. 'TCS').
        fiscal_quarter: Fiscal reporting period (e.g. 'Q2 FY27').
        report_date: Date results were filed / declared in IST.
        revenue_cr: Revenue from operations in INR Crores.
        ebitda_cr: Operating profit / EBITDA in INR Crores.
        pat_cr: Profit after tax in INR Crores.
        ebitda_margin_pct: Operating margin percentage.
        yoy_revenue_growth_pct: Year-over-year revenue growth percentage.
        yoy_pat_growth_pct: Year-over-year PAT growth percentage.
        qoq_revenue_growth_pct: Quarter-over-quarter revenue growth percentage.
        qoq_pat_growth_pct: Quarter-over-quarter PAT growth percentage.
        eps: Reported earnings per share in INR.
        headline_surprise: POSITIVE | NEUTRAL | NEGATIVE.
        guidance_summary: One-sentence management commentary / guidance.
        one_offs: List of exceptional or one-off items.
        raw_text_snippet: Snippet of raw announcement text / filing.
        source_url: Source filing URL or attachment reference.
        source_type: Information medium ('PDF', 'XBRL', 'EXCHANGE_FILING', 'NEWS_TEXT').
        extraction_model: Model used for extraction ('gemini-2.0-flash', 'heuristic').
        event_id: Optional ID of the associated EarningsEvent.
        created_at: Creation timestamp in UTC.
        updated_at: Last update timestamp in UTC.
    """

    id: str
    symbol: str
    fiscal_quarter: str
    report_date: date
    revenue_cr: Decimal | float
    ebitda_cr: Decimal | float
    pat_cr: Decimal | float
    ebitda_margin_pct: Decimal | float
    yoy_revenue_growth_pct: Decimal | float
    yoy_pat_growth_pct: Decimal | float
    qoq_revenue_growth_pct: Decimal | float | None = None
    qoq_pat_growth_pct: Decimal | float | None = None
    eps: Decimal | float | None = None
    headline_surprise: str = HeadlineSurprise.NEUTRAL.value
    guidance_summary: str | None = None
    one_offs: list[str] = field(default_factory=list)
    raw_text_snippet: str | None = None
    source_url: str | None = None
    source_type: str = "EXCHANGE_FILING"
    extraction_model: str | None = None
    event_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary matching OpenAPI schema."""
        return {
            "id": self.id,
            "event_id": self.event_id,
            "symbol": self.symbol,
            "fiscal_quarter": self.fiscal_quarter,
            "report_date": self.report_date.isoformat(),
            "revenue_cr": float(self.revenue_cr),
            "ebitda_cr": float(self.ebitda_cr),
            "pat_cr": float(self.pat_cr),
            "ebitda_margin_pct": float(self.ebitda_margin_pct),
            "yoy_revenue_growth_pct": float(self.yoy_revenue_growth_pct),
            "yoy_pat_growth_pct": float(self.yoy_pat_growth_pct),
            "qoq_revenue_growth_pct": (
                float(self.qoq_revenue_growth_pct)
                if self.qoq_revenue_growth_pct is not None
                else None
            ),
            "qoq_pat_growth_pct": (
                float(self.qoq_pat_growth_pct)
                if self.qoq_pat_growth_pct is not None
                else None
            ),
            "eps": float(self.eps) if self.eps is not None else None,
            "headline_surprise": self.headline_surprise,
            "guidance_summary": self.guidance_summary,
            "one_offs": list(self.one_offs),
            "raw_text_snippet": self.raw_text_snippet,
            "source_url": self.source_url,
            "source_type": self.source_type,
            "extraction_model": self.extraction_model,
        }


@dataclass
class EarningsEvent:
    """Quarterly earnings announcement event and blackout window tracking.

    Attributes:
        id: Unique identifier for the earnings event (e.g., 'earn_rel_01').
        symbol: NSE equity symbol (e.g., 'RELIANCE').
        company_name: Full registered corporate entity name.
        announcement_date: Board meeting or declared results date in IST.
        fiscal_quarter: Fiscal reporting period (e.g., 'Q2 FY27').
        status: Status of the earnings event (UPCOMING, BLACKOUT_ACTIVE, ANNOUNCED).
        blackout_active: Whether Gate RC-09 blackout is currently active.
        blackout_start: Timestamp when the T-1 pre-announcement blackout begins.
        blackout_end: Timestamp when the pre-announcement blackout terminates.
        consensus_eps: Analyst consensus EPS estimate if available.
        actual_eps: Reported actual EPS if declared.
        surprise_pct: Percentage EPS surprise vs consensus.
        post_earnings_move_pct: 1-day stock price reaction percentage.
        llm_summary: Extracted summary and key drivers (WP-51 / WP-52).
        source: Information source (e.g., 'EXCHANGE_FILING', 'NEWS_INGESTION', 'MANUAL').
        raw_announcement_id: Optional ID of the raw news item / exchange disclosure.
        created_at: Creation timestamp in UTC.
        updated_at: Last update timestamp in UTC.
    """

    id: str
    symbol: str
    company_name: str
    announcement_date: date
    fiscal_quarter: str
    status: str = EarningsStatus.UPCOMING.value
    blackout_active: bool = False
    blackout_start: datetime | None = None
    blackout_end: datetime | None = None
    consensus_eps: float | None = None
    actual_eps: float | None = None
    surprise_pct: float | None = None
    post_earnings_move_pct: float | None = None
    llm_summary: str | None = None
    source: str = "EXCHANGE_FILING"
    raw_announcement_id: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def compute_blackout_window(
        self,
        as_of: date | None = None,
        blackout_days: int = 1,
    ) -> tuple[str, bool, datetime, datetime]:
        """Compute whether the event triggers a Gate RC-09 blackout window as of a given date.

        Args:
            as_of: Reference date in IST (defaults to today IST).
            blackout_days: Configurable pre-announcement days (default 1, meaning T-1).

        Returns:
            Tuple of (effective_status, is_blackout_active, start_dt, end_dt).
        """
        ref_date = as_of or datetime.now(IST).date()
        bo_days = max(0, blackout_days)

        # Start of blackout window: 00:00:00 IST on announcement_date - blackout_days
        start_date = self.announcement_date - timedelta(days=bo_days)
        start_dt = datetime.combine(start_date, time(0, 0, 0), tzinfo=IST)

        # End of blackout window: 23:59:59 IST on announcement_date
        end_dt = datetime.combine(self.announcement_date, time(23, 59, 59), tzinfo=IST)

        # If results have already been released/announced, blackout is lifted
        if self.status == EarningsStatus.ANNOUNCED.value:
            return EarningsStatus.ANNOUNCED.value, False, start_dt, end_dt

        # Check if reference date is inside blackout window [start_date, announcement_date]
        if start_date <= ref_date <= self.announcement_date:
            return EarningsStatus.BLACKOUT_ACTIVE.value, True, start_dt, end_dt

        # If reference date is past announcement date, results date has passed
        if ref_date > self.announcement_date:
            return EarningsStatus.ANNOUNCED.value, False, start_dt, end_dt

        # Future date before blackout begins
        return EarningsStatus.UPCOMING.value, False, start_dt, end_dt

    def refresh_blackout_state(self, as_of: date | None = None, blackout_days: int = 1) -> None:
        """Mutate status and blackout fields based on reference date."""
        st, active, start_dt, end_dt = self.compute_blackout_window(as_of, blackout_days)
        self.status = st
        self.blackout_active = active
        self.blackout_start = start_dt
        self.blackout_end = end_dt

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary matching OpenAPI schema."""
        return {
            "id": self.id,
            "symbol": self.symbol,
            "company_name": self.company_name,
            "announcement_date": self.announcement_date.isoformat(),
            "fiscal_quarter": self.fiscal_quarter,
            "status": self.status,
            "blackout_active": self.blackout_active,
            "blackout_start": self.blackout_start.isoformat() if self.blackout_start else None,
            "blackout_end": self.blackout_end.isoformat() if self.blackout_end else None,
            "consensus_eps": (
                float(self.consensus_eps)
                if isinstance(self.consensus_eps, Decimal | float)
                else None
            ),
            "actual_eps": (
                float(self.actual_eps)
                if isinstance(self.actual_eps, Decimal | float)
                else None
            ),
            "surprise_pct": (
                float(self.surprise_pct)
                if isinstance(self.surprise_pct, Decimal | float)
                else None
            ),
            "post_earnings_move_pct": (
                float(self.post_earnings_move_pct)
                if isinstance(self.post_earnings_move_pct, Decimal | float)
                else None
            ),
            "llm_summary": self.llm_summary,
        }
