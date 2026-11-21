"""Database persistence, query adapters, and seeding for corporate earnings events (WP-50).

Bridges the Neon Postgres persistence boundary (earnings_events table) to the pure Python
domain models (EarningsEvent) consumed by RiskEngine, Gate RC-09, and the web dashboard.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.earnings.calendar import build_risk_earnings_calendar
from app.earnings.models import EarningsEvent, EarningsStatus
from app.market_clock import IST
from app.models import EarningsEvent as EarningsEventModel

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
