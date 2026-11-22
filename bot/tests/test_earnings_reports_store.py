"""Tests for earnings reports persistence and store operations (WP-51)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.earnings.models import EarningsReport, HeadlineSurprise
from app.earnings.store import (
    get_earnings_reports,
    get_latest_earnings_report,
    seed_default_reports,
    upsert_earnings_report,
)
from app.models import Base


def _create_sqlite_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_upsert_and_retrieve_report():
    session = _create_sqlite_session()

    report = EarningsReport(
        id="rep_test_01",
        symbol="TCS",
        fiscal_quarter="Q2 FY27",
        report_date=date(2026, 10, 10),
        revenue_cr=Decimal("64259.00"),
        ebitda_cr=Decimal("16707.00"),
        pat_cr=Decimal("11909.00"),
        ebitda_margin_pct=Decimal("26.00"),
        yoy_revenue_growth_pct=Decimal("7.60"),
        yoy_pat_growth_pct=Decimal("5.00"),
        eps=Decimal("32.80"),
        headline_surprise=HeadlineSurprise.POSITIVE.value,
        guidance_summary="Healthy demand environment",
    )

    upsert_earnings_report(session, report)
    session.commit()

    saved = get_latest_earnings_report(session, "TCS")
    assert saved is not None
    assert saved.symbol == "TCS"
    assert saved.revenue_cr == Decimal("64259.00")
    assert saved.pat_cr == Decimal("11909.00")
    assert saved.guidance_summary == "Healthy demand environment"

    # Update report
    report.revenue_cr = Decimal("64500.00")
    report.guidance_summary = "Updated guidance"
    upsert_earnings_report(session, report)
    session.commit()

    updated = get_latest_earnings_report(session, "TCS")
    assert updated is not None
    assert updated.revenue_cr == Decimal("64500.00")
    assert updated.guidance_summary == "Updated guidance"


def test_seed_default_reports():
    session = _create_sqlite_session()
    count = seed_default_reports(session)
    assert count == 5

    reports = get_earnings_reports(session)
    assert len(reports) >= 5
    symbols = {r.symbol for r in reports}
    assert "SBIN" in symbols
    assert "TATASTEEL" in symbols
    assert "BHARTIARTL" in symbols
    assert "MARUTI" in symbols
    assert "ITC" in symbols
