"""Database persistence, query adapters, and seeding for corporate earnings events (WP-50).

Bridges the Neon Postgres persistence boundary (earnings_events table) to the pure Python
domain models (EarningsEvent) consumed by RiskEngine, Gate RC-09, and the web dashboard.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.earnings.calendar import build_risk_earnings_calendar
from app.earnings.models import (
    EarningsEvent,
    EarningsReport,
    EarningsStatus,
)
from app.earnings.signal import EarningsSignalSnapshot, evaluate_earnings_surprise
from app.market_clock import IST
from app.models import EarningsEvent as EarningsEventModel
from app.models import EarningsReport as EarningsReportModel

DEFAULT_EARNINGS_SEED: list[dict[str, Any]] = [
    {
        "id": "earn_rel_01",
        "symbol": "RELIANCE",
        "company_name": "Reliance Industries Ltd",
        "announcement_date": date(2026, 11, 8),
        "fiscal_quarter": "Q2 FY27",
        "status": "BLACKOUT_ACTIVE",
        "blackout_active": True,
        "blackout_start": datetime(2026, 11, 7, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 11, 8, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 36.40,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_bajfin_02",
        "symbol": "BAJFINANCE",
        "company_name": "Bajaj Finance Ltd",
        "announcement_date": date(2026, 11, 9),
        "fiscal_quarter": "Q2 FY27",
        "status": "BLACKOUT_ACTIVE",
        "blackout_active": True,
        "blackout_start": datetime(2026, 11, 8, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 11, 9, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 62.80,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_tcs_03",
        "symbol": "TCS",
        "company_name": "Tata Consultancy Services Ltd",
        "announcement_date": date(2026, 11, 18),
        "fiscal_quarter": "Q3 FY27",
        "status": "UPCOMING",
        "blackout_active": False,
        "blackout_start": datetime(2026, 11, 17, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 11, 18, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 33.20,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_infy_04",
        "symbol": "INFY",
        "company_name": "Infosys Limited",
        "announcement_date": date(2026, 11, 20),
        "fiscal_quarter": "Q3 FY27",
        "status": "UPCOMING",
        "blackout_active": False,
        "blackout_start": datetime(2026, 11, 19, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 11, 20, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 16.80,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_hdfc_05",
        "symbol": "HDFCBANK",
        "company_name": "HDFC Bank Ltd",
        "announcement_date": date(2026, 11, 25),
        "fiscal_quarter": "Q3 FY27",
        "status": "UPCOMING",
        "blackout_active": False,
        "blackout_start": datetime(2026, 11, 24, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 11, 25, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 24.10,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_icici_06",
        "symbol": "ICICIBANK",
        "company_name": "ICICI Bank Ltd",
        "announcement_date": date(2026, 11, 28),
        "fiscal_quarter": "Q3 FY27",
        "status": "UPCOMING",
        "blackout_active": False,
        "blackout_start": datetime(2026, 11, 27, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 11, 28, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 19.50,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_tm_07",
        "symbol": "TATAMOTORS",
        "company_name": "Tata Motors Ltd",
        "announcement_date": date(2026, 12, 2),
        "fiscal_quarter": "Q3 FY27",
        "status": "UPCOMING",
        "blackout_active": False,
        "blackout_start": datetime(2026, 12, 1, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 12, 2, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 22.40,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_lt_08",
        "symbol": "LT",
        "company_name": "Larsen & Toubro Ltd",
        "announcement_date": date(2026, 12, 8),
        "fiscal_quarter": "Q3 FY27",
        "status": "UPCOMING",
        "blackout_active": False,
        "blackout_start": datetime(2026, 12, 7, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 12, 8, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 31.80,
        "actual_eps": None,
        "surprise_pct": None,
        "post_earnings_move_pct": None,
        "llm_summary": None,
    },
    {
        "id": "earn_sbin_09",
        "symbol": "SBIN",
        "company_name": "State Bank of India",
        "announcement_date": date(2026, 10, 28),
        "fiscal_quarter": "Q2 FY27",
        "status": "ANNOUNCED",
        "blackout_active": False,
        "blackout_start": datetime(2026, 10, 27, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 10, 28, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 20.10,
        "actual_eps": 22.45,
        "surprise_pct": 11.69,
        "post_earnings_move_pct": 3.40,
        "llm_summary": (
            "Net interest margin held firm at 3.32%; loan slippages fell 18% YoY to ₹3,840 Cr. "
            "Robust treasury gains drove double-digit profit expansion ahead of expectations."
        ),
    },
    {
        "id": "earn_ts_10",
        "symbol": "TATASTEEL",
        "company_name": "Tata Steel Ltd",
        "announcement_date": date(2026, 10, 24),
        "fiscal_quarter": "Q2 FY27",
        "status": "ANNOUNCED",
        "blackout_active": False,
        "blackout_start": datetime(2026, 10, 23, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 10, 24, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 1.85,
        "actual_eps": 1.42,
        "surprise_pct": -23.24,
        "post_earnings_move_pct": -4.12,
        "llm_summary": (
            "European delivery realizations contracted 7% QoQ amid high energy overheads and "
            "Port Talbot furnace restructuring charges, triggering post-earnings gap-down."
        ),
    },
    {
        "id": "earn_airtel_11",
        "symbol": "BHARTIARTL",
        "company_name": "Bharti Airtel Ltd",
        "announcement_date": date(2026, 10, 20),
        "fiscal_quarter": "Q2 FY27",
        "status": "ANNOUNCED",
        "blackout_active": False,
        "blackout_start": datetime(2026, 10, 19, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 10, 20, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 6.80,
        "actual_eps": 7.40,
        "surprise_pct": 8.82,
        "post_earnings_move_pct": 2.15,
        "llm_summary": (
            "India mobile ARPU climbed to industry-leading ₹211/month on 4G/5G migration; "
            "enterprise cloud connectivity and Africa data traffic grew 20%+ YoY."
        ),
    },
    {
        "id": "earn_ms_12",
        "symbol": "MARUTI",
        "company_name": "Maruti Suzuki India Ltd",
        "announcement_date": date(2026, 10, 18),
        "fiscal_quarter": "Q2 FY27",
        "status": "ANNOUNCED",
        "blackout_active": False,
        "blackout_start": datetime(2026, 10, 17, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 10, 18, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 112.50,
        "actual_eps": 118.20,
        "surprise_pct": 5.07,
        "post_earnings_move_pct": 1.85,
        "llm_summary": (
            "Expanding SUV portfolio share (54% of dispatches) cushioned small-car softness; "
            "lower commodity costs (steel/precious metals) expanded gross margin by 95 bps."
        ),
    },
    {
        "id": "earn_itc_13",
        "symbol": "ITC",
        "company_name": "ITC Limited",
        "announcement_date": date(2026, 10, 15),
        "fiscal_quarter": "Q2 FY27",
        "status": "ANNOUNCED",
        "blackout_active": False,
        "blackout_start": datetime(2026, 10, 14, 0, 0, 0, tzinfo=IST),
        "blackout_end": datetime(2026, 10, 15, 23, 59, 59, tzinfo=IST),
        "consensus_eps": 4.10,
        "actual_eps": 4.02,
        "surprise_pct": -1.95,
        "post_earnings_move_pct": -0.85,
        "llm_summary": (
            "Cigarette business delivered steady 3% volume growth; agri exports faced "
            "stockholding friction. Hotels demerger process cleared regulatory threshold."
        ),
    },
]

DEFAULT_REPORTS_SEED: list[dict[str, Any]] = [
    {
        "id": "rep_sbin_q2fy27",
        "event_id": "earn_sbin_09",
        "symbol": "SBIN",
        "fiscal_quarter": "Q2 FY27",
        "report_date": date(2026, 10, 28),
        "revenue_cr": 112450.00,
        "ebitda_cr": 28120.00,
        "pat_cr": 18331.00,
        "ebitda_margin_pct": 25.01,
        "yoy_revenue_growth_pct": 14.20,
        "yoy_pat_growth_pct": 12.80,
        "qoq_revenue_growth_pct": 3.40,
        "qoq_pat_growth_pct": 4.10,
        "eps": 22.45,
        "headline_surprise": "POSITIVE",
        "guidance_summary": (
            "Net interest margin sustained above 3.30%; loan slippages fell 18% YoY."
        ),
        "one_offs": [],
        "source_type": "EXCHANGE_FILING",
        "extraction_model": "gemini-2.0-flash",
    },
    {
        "id": "rep_tatasteel_q2fy27",
        "event_id": "earn_ts_10",
        "symbol": "TATASTEEL",
        "fiscal_quarter": "Q2 FY27",
        "report_date": date(2026, 10, 24),
        "revenue_cr": 53905.00,
        "ebitda_cr": 6240.00,
        "pat_cr": 759.00,
        "ebitda_margin_pct": 11.58,
        "yoy_revenue_growth_pct": -3.20,
        "yoy_pat_growth_pct": -23.50,
        "qoq_revenue_growth_pct": -1.80,
        "qoq_pat_growth_pct": -15.40,
        "eps": 1.42,
        "headline_surprise": "NEGATIVE",
        "guidance_summary": (
            "European delivery realizations contracted 7% QoQ; Port Talbot overheads booked."
        ),
        "one_offs": ["Port Talbot restructuring charges: ₹340 Cr"],
        "source_type": "EXCHANGE_FILING",
        "extraction_model": "gemini-2.0-flash",
    },
    {
        "id": "rep_bhartiartl_q2fy27",
        "event_id": "earn_airtel_11",
        "symbol": "BHARTIARTL",
        "fiscal_quarter": "Q2 FY27",
        "report_date": date(2026, 10, 20),
        "revenue_cr": 41340.00,
        "ebitda_cr": 21840.00,
        "pat_cr": 3593.00,
        "ebitda_margin_pct": 52.83,
        "yoy_revenue_growth_pct": 11.90,
        "yoy_pat_growth_pct": 168.00,
        "qoq_revenue_growth_pct": 2.50,
        "qoq_pat_growth_pct": 14.80,
        "eps": 7.40,
        "headline_surprise": "POSITIVE",
        "guidance_summary": (
            "India mobile ARPU climbed to ₹211/month; cloud connectivity grew 20%+ YoY."
        ),
        "one_offs": [],
        "source_type": "EXCHANGE_FILING",
        "extraction_model": "gemini-2.0-flash",
    },
    {
        "id": "rep_maruti_q2fy27",
        "event_id": "earn_ms_12",
        "symbol": "MARUTI",
        "fiscal_quarter": "Q2 FY27",
        "report_date": date(2026, 10, 18),
        "revenue_cr": 37202.00,
        "ebitda_cr": 4417.00,
        "pat_cr": 3069.00,
        "ebitda_margin_pct": 11.87,
        "yoy_revenue_growth_pct": 0.40,
        "yoy_pat_growth_pct": -17.40,
        "qoq_revenue_growth_pct": 1.20,
        "qoq_pat_growth_pct": -5.20,
        "eps": 118.20,
        "headline_surprise": "NEUTRAL",
        "guidance_summary": (
            "SUV portfolio share cushioned small-car softness; gross margin expanded 95 bps."
        ),
        "one_offs": [],
        "source_type": "EXCHANGE_FILING",
        "extraction_model": "gemini-2.0-flash",
    },
    {
        "id": "rep_itc_q2fy27",
        "event_id": "earn_itc_13",
        "symbol": "ITC",
        "fiscal_quarter": "Q2 FY27",
        "report_date": date(2026, 10, 15),
        "revenue_cr": 19328.00,
        "ebitda_cr": 6335.00,
        "pat_cr": 5078.00,
        "ebitda_margin_pct": 32.78,
        "yoy_revenue_growth_pct": 8.50,
        "yoy_pat_growth_pct": 3.10,
        "qoq_revenue_growth_pct": 1.80,
        "qoq_pat_growth_pct": 2.20,
        "eps": 4.02,
        "headline_surprise": "NEUTRAL",
        "guidance_summary": (
            "Cigarette volume grew 3%; hotels demerger cleared regulatory threshold."
        ),
        "one_offs": [],
        "source_type": "EXCHANGE_FILING",
        "extraction_model": "gemini-2.0-flash",
    },
]


def _orm_to_domain_report(row: EarningsReportModel) -> EarningsReport:
    """Map SQLAlchemy ORM row to pure Python EarningsReport domain dataclass."""
    return EarningsReport(
        id=row.id,
        event_id=row.event_id,
        symbol=row.symbol,
        fiscal_quarter=row.fiscal_quarter,
        report_date=row.report_date,
        revenue_cr=float(row.revenue_cr),
        ebitda_cr=float(row.ebitda_cr),
        pat_cr=float(row.pat_cr),
        ebitda_margin_pct=float(row.ebitda_margin_pct),
        yoy_revenue_growth_pct=float(row.yoy_revenue_growth_pct),
        yoy_pat_growth_pct=float(row.yoy_pat_growth_pct),
        qoq_revenue_growth_pct=(
            float(row.qoq_revenue_growth_pct) if row.qoq_revenue_growth_pct is not None else None
        ),
        qoq_pat_growth_pct=(
            float(row.qoq_pat_growth_pct) if row.qoq_pat_growth_pct is not None else None
        ),
        eps=float(row.eps) if row.eps is not None else None,
        headline_surprise=row.headline_surprise,
        guidance_summary=row.guidance_summary,
        one_offs=list(row.one_offs) if isinstance(row.one_offs, list) else [],
        raw_text_snippet=row.raw_text_snippet,
        source_url=row.source_url,
        source_type=row.source_type,
        extraction_model=row.extraction_model,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _orm_to_domain(row: EarningsEventModel) -> EarningsEvent:
    """Map SQLAlchemy ORM row to pure Python EarningsEvent domain dataclass."""
    return EarningsEvent(
        id=row.id,
        symbol=row.symbol,
        company_name=row.company_name,
        announcement_date=row.announcement_date,
        fiscal_quarter=row.fiscal_quarter,
        status=row.status,
        blackout_active=row.blackout_active,
        blackout_start=row.blackout_start,
        blackout_end=row.blackout_end,
        consensus_eps=float(row.consensus_eps) if row.consensus_eps is not None else None,
        actual_eps=float(row.actual_eps) if row.actual_eps is not None else None,
        surprise_pct=float(row.surprise_pct) if row.surprise_pct is not None else None,
        post_earnings_move_pct=(
            float(row.post_earnings_move_pct) if row.post_earnings_move_pct is not None else None
        ),
        llm_summary=row.llm_summary,
        source=row.source,
        raw_announcement_id=row.raw_announcement_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def upsert_earnings_event(session: Session, event: EarningsEvent) -> EarningsEvent:
    """Insert or update a corporate earnings event based on (symbol, fiscal_quarter) or id."""
    existing = session.execute(
        select(EarningsEventModel).where(
            (
                (EarningsEventModel.symbol == event.symbol.upper())
                & (EarningsEventModel.fiscal_quarter == event.fiscal_quarter)
            )
            | (EarningsEventModel.id == event.id)
        )
    ).scalar_one_or_none()

    now_utc = datetime.now(UTC)

    if existing:
        existing.announcement_date = event.announcement_date
        existing.company_name = event.company_name
        # Never demote an already declared/announced result back to UPCOMING
        if (
            existing.status != EarningsStatus.ANNOUNCED.value
            or event.status == EarningsStatus.ANNOUNCED.value
        ):
            existing.status = event.status
        existing.blackout_active = event.blackout_active
        existing.blackout_start = event.blackout_start
        existing.blackout_end = event.blackout_end
        if event.consensus_eps is not None:
            existing.consensus_eps = Decimal(str(event.consensus_eps))
        if event.actual_eps is not None:
            existing.actual_eps = Decimal(str(event.actual_eps))
        if event.surprise_pct is not None:
            existing.surprise_pct = Decimal(str(event.surprise_pct))
        if event.post_earnings_move_pct is not None:
            existing.post_earnings_move_pct = Decimal(str(event.post_earnings_move_pct))
        if event.llm_summary is not None:
            existing.llm_summary = event.llm_summary
        if event.raw_announcement_id is not None:
            existing.raw_announcement_id = event.raw_announcement_id
        existing.updated_at = now_utc
        row = existing
    else:
        row = EarningsEventModel(
            id=event.id,
            symbol=event.symbol.upper(),
            company_name=event.company_name,
            announcement_date=event.announcement_date,
            fiscal_quarter=event.fiscal_quarter,
            status=event.status,
            blackout_active=event.blackout_active,
            blackout_start=event.blackout_start,
            blackout_end=event.blackout_end,
            consensus_eps=(
                Decimal(str(event.consensus_eps)) if event.consensus_eps is not None else None
            ),
            actual_eps=Decimal(str(event.actual_eps)) if event.actual_eps is not None else None,
            surprise_pct=(
                Decimal(str(event.surprise_pct)) if event.surprise_pct is not None else None
            ),
            post_earnings_move_pct=(
                Decimal(str(event.post_earnings_move_pct))
                if event.post_earnings_move_pct is not None
                else None
            ),
            llm_summary=event.llm_summary,
            source=event.source,
            raw_announcement_id=event.raw_announcement_id,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(row)

    session.flush()
    return _orm_to_domain(row)


def bulk_upsert_earnings_events(
    session: Session,
    events: Sequence[EarningsEvent],
) -> int:
    """Bulk insert or update a sequence of earnings events."""
    count = 0
    for ev in events:
        upsert_earnings_event(session, ev)
        count += 1
    session.flush()
    session.commit()
    return count


def load_earnings_calendar(
    session: Session,
    symbols: Collection[str] | None = None,
    as_of: date | None = None,
    blackout_days: int = 1,
    include_announced: bool = True,
) -> list[EarningsEvent]:
    """Load earnings events from Postgres and dynamically compute blackout windows.

    Args:
        session: Active SQLAlchemy session.
        symbols: Optional collection of ticker symbols to filter by.
        as_of: Current reference date in IST (defaults to today IST).
        blackout_days: Pre-announcement blackout duration in days.
        include_announced: Whether to include past/announced results.

    Returns:
        List of EarningsEvent domain models with refreshed blackout status.
    """
    ref_date = as_of or datetime.now(IST).date()

    has_rows = session.execute(select(EarningsEventModel.id).limit(1)).scalar_one_or_none()
    if has_rows is None:
        seed_default_earnings(session)

    stmt = select(EarningsEventModel)
    if symbols:
        sym_set = {s.upper() for s in symbols}
        # Synchronize TMPV and TATAMOTORS aliases
        if "TMPV" in sym_set:
            sym_set.add("TATAMOTORS")
        if "TATAMOTORS" in sym_set:
            sym_set.add("TMPV")
        stmt = stmt.where(EarningsEventModel.symbol.in_(sym_set))

    if not include_announced:
        stmt = stmt.where(EarningsEventModel.status != EarningsStatus.ANNOUNCED.value)

    stmt = stmt.order_by(
        EarningsEventModel.announcement_date.asc(),
        EarningsEventModel.symbol.asc(),
    )
    rows = session.execute(stmt).scalars().all()

    events: list[EarningsEvent] = []
    for r in rows:
        domain_ev = _orm_to_domain(r)
        # Dynamically evaluate blackout window relative to current reference date
        domain_ev.refresh_blackout_state(as_of=ref_date, blackout_days=blackout_days)
        events.append(domain_ev)

    return events


def load_active_blackouts(
    session: Session,
    as_of: date | None = None,
    blackout_days: int = 1,
) -> list[EarningsEvent]:
    """Load only corporate events whose Gate RC-09 blackout window is currently active."""
    all_events = load_earnings_calendar(
        session,
        as_of=as_of,
        blackout_days=blackout_days,
        include_announced=False,
    )
    return [ev for ev in all_events if ev.blackout_active]


def load_risk_earnings_calendar(
    session: Session,
    symbols: Collection[str] | None = None,
    as_of: date | None = None,
    blackout_days: int = 1,
) -> dict[str, date]:
    """Build the symbol -> announcement_date mapping consumed by MarketRiskState for Gate RC-09.

    Automatically seeds canonical default earnings if table is empty.
    """
    # Auto-seed if empty
    has_rows = session.execute(select(EarningsEventModel.id).limit(1)).scalar_one_or_none()
    if has_rows is None:
        seed_default_earnings(session)

    events = load_earnings_calendar(
        session,
        symbols=symbols,
        as_of=as_of,
        blackout_days=blackout_days,
        include_announced=True,
    )
    return build_risk_earnings_calendar(events, as_of=as_of)


def seed_default_earnings(session: Session) -> int:
    """Seed initial corporate earnings events for NIFTY 50 if table is empty."""
    count = 0
    for data in DEFAULT_EARNINGS_SEED:
        ev = EarningsEvent(
            id=data["id"],
            symbol=data["symbol"],
            company_name=data["company_name"],
            announcement_date=data["announcement_date"],
            fiscal_quarter=data["fiscal_quarter"],
            status=data["status"],
            blackout_active=data["blackout_active"],
            blackout_start=data["blackout_start"],
            blackout_end=data["blackout_end"],
            consensus_eps=data["consensus_eps"],
            actual_eps=data["actual_eps"],
            surprise_pct=data["surprise_pct"],
            post_earnings_move_pct=data["post_earnings_move_pct"],
            llm_summary=data["llm_summary"],
        )
        upsert_earnings_event(session, ev)
        count += 1
    session.flush()
    session.commit()
    return count


def upsert_earnings_report(session: Session, report: EarningsReport) -> EarningsReport:
    """Insert or update a quarterly corporate report based on (symbol, fiscal_quarter) or id."""
    sym = report.symbol.upper()
    existing = session.execute(
        select(EarningsReportModel).where(
            (
                (EarningsReportModel.symbol == sym)
                & (EarningsReportModel.fiscal_quarter == report.fiscal_quarter)
            )
            | (EarningsReportModel.id == report.id)
        )
    ).scalar_one_or_none()

    now_utc = datetime.now(UTC)

    if existing:
        existing.event_id = report.event_id or existing.event_id
        existing.report_date = report.report_date
        existing.revenue_cr = Decimal(str(report.revenue_cr))
        existing.ebitda_cr = Decimal(str(report.ebitda_cr))
        existing.pat_cr = Decimal(str(report.pat_cr))
        existing.ebitda_margin_pct = Decimal(str(report.ebitda_margin_pct))
        existing.yoy_revenue_growth_pct = Decimal(str(report.yoy_revenue_growth_pct))
        existing.yoy_pat_growth_pct = Decimal(str(report.yoy_pat_growth_pct))
        if report.qoq_revenue_growth_pct is not None:
            existing.qoq_revenue_growth_pct = Decimal(str(report.qoq_revenue_growth_pct))
        if report.qoq_pat_growth_pct is not None:
            existing.qoq_pat_growth_pct = Decimal(str(report.qoq_pat_growth_pct))
        if report.eps is not None:
            existing.eps = Decimal(str(report.eps))
        existing.headline_surprise = report.headline_surprise
        if report.guidance_summary is not None:
            existing.guidance_summary = report.guidance_summary
        if report.one_offs:
            existing.one_offs = list(report.one_offs)
        if report.raw_text_snippet is not None:
            existing.raw_text_snippet = report.raw_text_snippet
        if report.source_url is not None:
            existing.source_url = report.source_url
        existing.source_type = report.source_type
        if report.extraction_model is not None:
            existing.extraction_model = report.extraction_model
        existing.updated_at = now_utc
        row = existing
    else:
        row = EarningsReportModel(
            id=report.id,
            event_id=report.event_id,
            symbol=sym,
            fiscal_quarter=report.fiscal_quarter,
            report_date=report.report_date,
            revenue_cr=Decimal(str(report.revenue_cr)),
            ebitda_cr=Decimal(str(report.ebitda_cr)),
            pat_cr=Decimal(str(report.pat_cr)),
            ebitda_margin_pct=Decimal(str(report.ebitda_margin_pct)),
            yoy_revenue_growth_pct=Decimal(str(report.yoy_revenue_growth_pct)),
            yoy_pat_growth_pct=Decimal(str(report.yoy_pat_growth_pct)),
            qoq_revenue_growth_pct=(
                Decimal(str(report.qoq_revenue_growth_pct))
                if report.qoq_revenue_growth_pct is not None
                else None
            ),
            qoq_pat_growth_pct=(
                Decimal(str(report.qoq_pat_growth_pct))
                if report.qoq_pat_growth_pct is not None
                else None
            ),
            eps=Decimal(str(report.eps)) if report.eps is not None else None,
            headline_surprise=report.headline_surprise,
            guidance_summary=report.guidance_summary,
            one_offs=list(report.one_offs) if report.one_offs else [],
            raw_text_snippet=report.raw_text_snippet,
            source_url=report.source_url,
            source_type=report.source_type,
            extraction_model=report.extraction_model,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(row)

    session.flush()

    # Alias sync: TMPV <-> TATAMOTORS
    _sync_tatamotors_report_alias(session, report)

    return _orm_to_domain_report(row)


def _sync_tatamotors_report_alias(session: Session, report: EarningsReport) -> None:
    """Ensure TMPV and TATAMOTORS share synchronized earnings report state."""
    sym = report.symbol.upper()
    if sym not in ("TMPV", "TATAMOTORS"):
        return

    alias_sym = "TATAMOTORS" if sym == "TMPV" else "TMPV"
    alias_id = f"rep_{alias_sym.lower()}_{report.fiscal_quarter.lower().replace(' ', '')}"

    existing_alias = session.execute(
        select(EarningsReportModel).where(
            (EarningsReportModel.symbol == alias_sym)
            & (EarningsReportModel.fiscal_quarter == report.fiscal_quarter)
        )
    ).scalar_one_or_none()

    now_utc = datetime.now(UTC)

    if existing_alias:
        existing_alias.event_id = report.event_id or existing_alias.event_id
        existing_alias.report_date = report.report_date
        existing_alias.revenue_cr = Decimal(str(report.revenue_cr))
        existing_alias.ebitda_cr = Decimal(str(report.ebitda_cr))
        existing_alias.pat_cr = Decimal(str(report.pat_cr))
        existing_alias.ebitda_margin_pct = Decimal(str(report.ebitda_margin_pct))
        existing_alias.yoy_revenue_growth_pct = Decimal(str(report.yoy_revenue_growth_pct))
        existing_alias.yoy_pat_growth_pct = Decimal(str(report.yoy_pat_growth_pct))
        if report.qoq_revenue_growth_pct is not None:
            existing_alias.qoq_revenue_growth_pct = Decimal(str(report.qoq_revenue_growth_pct))
        if report.qoq_pat_growth_pct is not None:
            existing_alias.qoq_pat_growth_pct = Decimal(str(report.qoq_pat_growth_pct))
        if report.eps is not None:
            existing_alias.eps = Decimal(str(report.eps))
        existing_alias.headline_surprise = report.headline_surprise
        existing_alias.guidance_summary = report.guidance_summary
        existing_alias.one_offs = list(report.one_offs) if report.one_offs else []
        existing_alias.updated_at = now_utc
    else:
        alias_row = EarningsReportModel(
            id=alias_id,
            event_id=report.event_id,
            symbol=alias_sym,
            fiscal_quarter=report.fiscal_quarter,
            report_date=report.report_date,
            revenue_cr=Decimal(str(report.revenue_cr)),
            ebitda_cr=Decimal(str(report.ebitda_cr)),
            pat_cr=Decimal(str(report.pat_cr)),
            ebitda_margin_pct=Decimal(str(report.ebitda_margin_pct)),
            yoy_revenue_growth_pct=Decimal(str(report.yoy_revenue_growth_pct)),
            yoy_pat_growth_pct=Decimal(str(report.yoy_pat_growth_pct)),
            qoq_revenue_growth_pct=(
                Decimal(str(report.qoq_revenue_growth_pct))
                if report.qoq_revenue_growth_pct is not None
                else None
            ),
            qoq_pat_growth_pct=(
                Decimal(str(report.qoq_pat_growth_pct))
                if report.qoq_pat_growth_pct is not None
                else None
            ),
            eps=Decimal(str(report.eps)) if report.eps is not None else None,
            headline_surprise=report.headline_surprise,
            guidance_summary=report.guidance_summary,
            one_offs=list(report.one_offs) if report.one_offs else [],
            raw_text_snippet=report.raw_text_snippet,
            source_url=report.source_url,
            source_type=report.source_type,
            extraction_model=report.extraction_model,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(alias_row)

    session.flush()


def get_earnings_reports(
    session: Session,
    symbol: str | None = None,
    fiscal_quarter: str | None = None,
    limit: int = 50,
) -> list[EarningsReport]:
    """Retrieve quarterly earnings reports filtered by symbol and/or quarter."""
    # Auto-seed if empty
    has_rows = session.execute(select(EarningsReportModel.id).limit(1)).scalar_one_or_none()
    if has_rows is None:
        seed_default_reports(session)

    stmt = select(EarningsReportModel).order_by(EarningsReportModel.report_date.desc())

    if symbol:
        sym = symbol.strip().upper()
        if sym in ("TMPV", "TATAMOTORS"):
            stmt = stmt.where(EarningsReportModel.symbol.in_(["TMPV", "TATAMOTORS"]))
        else:
            stmt = stmt.where(EarningsReportModel.symbol == sym)

    if fiscal_quarter:
        stmt = stmt.where(EarningsReportModel.fiscal_quarter == fiscal_quarter.strip().upper())

    stmt = stmt.limit(limit)
    rows = session.execute(stmt).scalars().all()
    return [_orm_to_domain_report(r) for r in rows]


def get_latest_earnings_report(
    session: Session,
    symbol: str,
) -> EarningsReport | None:
    """Retrieve the most recent earnings report for a given stock symbol."""
    reports = get_earnings_reports(session, symbol=symbol, limit=1)
    return reports[0] if reports else None


def seed_default_reports(session: Session) -> int:
    """Seed initial corporate earnings reports for NIFTY 50 if table is empty."""
    count = 0
    for data in DEFAULT_REPORTS_SEED:
        rep = EarningsReport(
            id=data["id"],
            event_id=data["event_id"],
            symbol=data["symbol"],
            fiscal_quarter=data["fiscal_quarter"],
            report_date=data["report_date"],
            revenue_cr=data["revenue_cr"],
            ebitda_cr=data["ebitda_cr"],
            pat_cr=data["pat_cr"],
            ebitda_margin_pct=data["ebitda_margin_pct"],
            yoy_revenue_growth_pct=data["yoy_revenue_growth_pct"],
            yoy_pat_growth_pct=data["yoy_pat_growth_pct"],
            qoq_revenue_growth_pct=data.get("qoq_revenue_growth_pct"),
            qoq_pat_growth_pct=data.get("qoq_pat_growth_pct"),
            eps=data.get("eps"),
            headline_surprise=data["headline_surprise"],
            guidance_summary=data["guidance_summary"],
            one_offs=data.get("one_offs", []),
            source_type=data["source_type"],
            extraction_model=data["extraction_model"],
        )
        upsert_earnings_report(session, rep)
        count += 1
    session.flush()
    session.commit()
    return count


def load_recent_earnings_signals(
    session: Session,
    *,
    symbols: Collection[str] | None = None,
    as_of: date | None = None,
    drift_window_days: int = 5,
    lookback_days: int | None = None,
    min_pat_growth_pct: float = 10.0,
    min_surprise_score: float = 0.25,
) -> dict[str, EarningsSignalSnapshot]:
    """Load recent post-announcement earnings surprise signals for strategy/fusion."""
    ref_date = as_of or datetime.now(IST).date()
    effective_lookback = max(
        0,
        drift_window_days if lookback_days is None else max(drift_window_days, lookback_days),
    )
    cutoff_date = ref_date - timedelta(days=effective_lookback)

    stmt = (
        select(EarningsReportModel)
        .where(
            EarningsReportModel.report_date >= cutoff_date,
            EarningsReportModel.report_date <= ref_date,
        )
        .order_by(EarningsReportModel.report_date.desc())
    )
    if symbols:
        sym_set = {s.upper() for s in symbols}
        if "TMPV" in sym_set:
            sym_set.add("TATAMOTORS")
        if "TATAMOTORS" in sym_set:
            sym_set.add("TMPV")
        stmt = stmt.where(EarningsReportModel.symbol.in_(sym_set))

    report_rows = session.execute(stmt).scalars().all()
    latest_reports: dict[str, EarningsReport] = {}
    for row in report_rows:
        sym = row.symbol.upper()
        if sym not in latest_reports:
            latest_reports[sym] = _orm_to_domain_report(row)

    # Also load matching announced events for consensus EPS surprise_pct if available
    ev_stmt = (
        select(EarningsEventModel)
        .where(
            EarningsEventModel.announcement_date >= cutoff_date,
            EarningsEventModel.announcement_date <= ref_date,
            (
                (EarningsEventModel.status == EarningsStatus.ANNOUNCED.value)
                | (EarningsEventModel.surprise_pct.is_not(None))
            ),
        )
        .order_by(EarningsEventModel.announcement_date.desc())
    )
    if symbols:
        ev_stmt = ev_stmt.where(EarningsEventModel.symbol.in_(sym_set))
    ev_rows = session.execute(ev_stmt).scalars().all()
    latest_events: dict[str, EarningsEvent] = {}
    for erow in ev_rows:
        sym = erow.symbol.upper()
        if sym not in latest_events:
            latest_events[sym] = _orm_to_domain(erow)

    all_syms = set(latest_reports.keys()) | set(latest_events.keys())
    signals: dict[str, EarningsSignalSnapshot] = {}
    for sym in sorted(all_syms):
        rep = latest_reports.get(sym)
        ev = latest_events.get(sym)
        if rep is None and ev is not None and (
            ev.status != EarningsStatus.ANNOUNCED.value and ev.surprise_pct is None
        ):
            continue
        snap = evaluate_earnings_surprise(
            rep,
            ev,
            ref_date,
            drift_window_days=drift_window_days,
            min_pat_growth_pct=min_pat_growth_pct,
            min_surprise_score=min_surprise_score,
        )
        if snap is not None:
            signals[sym] = snap

    # Alias parity for TMPV <-> TATAMOTORS
    if "TATAMOTORS" in signals and "TMPV" not in signals:
        signals["TMPV"] = signals["TATAMOTORS"]
    elif "TMPV" in signals and "TATAMOTORS" not in signals:
        signals["TATAMOTORS"] = signals["TMPV"]

    return signals
