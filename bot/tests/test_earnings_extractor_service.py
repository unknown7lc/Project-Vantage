"""Tests for EarningsReportExtractor service and Gate RC-09 blackout integration (WP-51)."""

from __future__ import annotations

import zlib
from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.earnings.extractor import EarningsReportExtractor
from app.earnings.models import EarningsEvent, EarningsStatus
from app.earnings.store import (
    get_latest_earnings_report,
    load_earnings_calendar,
    upsert_earnings_event,
)
from app.models import Base
from app.models import EarningsEvent as EarningsEventModel


def _create_sqlite_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_extractor_with_text_and_blackout_lift():
    session = _create_sqlite_session()

    # 1. Seed an active blackout earnings event for TCS
    event = EarningsEvent(
        id="earn_tcs_test",
        symbol="TCS",
        company_name="Tata Consultancy Services Ltd",
        announcement_date=date(2026, 11, 22),
        fiscal_quarter="Q2 FY27",
        status=EarningsStatus.BLACKOUT_ACTIVE.value,
        blackout_active=True,
        consensus_eps=30.00,
    )
    upsert_earnings_event(session, event)
    session.commit()

    # Verify blackout is active before report extraction
    cal_before = load_earnings_calendar(session, symbols=["TCS"], as_of=date(2026, 11, 22))
    assert cal_before[0].blackout_active is True

    # 2. Extract earnings from press release text and save
    text = (
        "Tata Consultancy Services Limited (TCS) today reported Q2 FY27 results. "
        "Consolidated revenue from operations stood at Rs 64,259 crore, up 7.6% YoY. "
        "Operating profit (EBITDA) reached Rs 16,707 crore with a margin of 26.0%. "
        "Consolidated Net Profit (PAT) rose 5.0% YoY to Rs 11,909 crore. "
        "Basic EPS was Rs 32.80."
    )

    extractor = EarningsReportExtractor()
    report, meta = extractor.extract(
        content=text,
        ticker="TCS",
        quarter="Q2 FY27",
        session=session,
        use_llm=False,
        save=True,
    )

    assert report.symbol == "TCS"
    assert report.fiscal_quarter == "Q2 FY27"
    assert report.revenue_cr == Decimal("64259.00")
    assert report.pat_cr == Decimal("11909.00")
    assert report.eps == Decimal("32.80")
    assert meta["blackout_lifted"] is True

    # 3. Verify Gate RC-09 blackout was lifted on the event in DB
    ev_row = session.query(EarningsEventModel).filter_by(id="earn_tcs_test").one()
    assert ev_row.status == EarningsStatus.ANNOUNCED.value
    assert ev_row.blackout_active is False
    assert float(ev_row.actual_eps) == 32.80
    # Consensus was 30.00, actual 32.80 -> surprise = ((32.80 - 30.0) / 30.0) * 100 = 9.33%
    assert float(ev_row.surprise_pct) == 9.33
    assert "Revenue: ₹64259.00 Cr" in ev_row.llm_summary

    # 4. Verify report has event_id linked in Postgres store
    saved_rep = get_latest_earnings_report(session, "TCS")
    assert saved_rep is not None
    assert saved_rep.event_id == "earn_tcs_test"


def test_extractor_negative_consensus_eps_surprise():
    session = _create_sqlite_session()

    event = EarningsEvent(
        id="earn_loss_test",
        symbol="TATASTEEL",
        company_name="Tata Steel Ltd",
        announcement_date=date(2026, 11, 22),
        fiscal_quarter="Q2 FY27",
        status=EarningsStatus.BLACKOUT_ACTIVE.value,
        blackout_active=True,
        consensus_eps=-4.00,
    )
    upsert_earnings_event(session, event)
    session.commit()

    text = (
        "Tata Steel reports Q2 FY27: Revenue from operations stood at Rs 53,905 crore. "
        "PAT was Rs 759 crore. Basic EPS was Rs -1.00."
    )
    extractor = EarningsReportExtractor()
    report, meta = extractor.extract(
        content=text,
        ticker="TATASTEEL",
        quarter="Q2 FY27",
        session=session,
        use_llm=False,
        save=True,
    )

    ev_row = session.query(EarningsEventModel).filter_by(id="earn_loss_test").one()
    assert ev_row.status == EarningsStatus.ANNOUNCED.value
    assert ev_row.blackout_active is False
    assert float(ev_row.actual_eps) == -1.00
    # Surprise: ((-1.00 - (-4.00)) / abs(-4.00)) * 100 = (3.00 / 4.00) * 100 = +75.00%
    assert float(ev_row.surprise_pct) == 75.00

    saved_rep = get_latest_earnings_report(session, "TATASTEEL")
    assert saved_rep is not None
    assert saved_rep.event_id == "earn_loss_test"


def test_extractor_with_pdf_bytes():
    session = _create_sqlite_session()

    # Synthesize PDF with financial content
    stream = (
        "BT\n"
        "(Infosys Limited Q2 FY27 Results) Tj\n"
        "0 -15 Td\n"
        "(Revenue from operations reached Rs 40,986 crore, a growth of 5.1% YoY) Tj\n"
        "0 -15 Td\n"
        "(EBITDA stood at Rs 8,648 crore with EBITDA margin of 21.10%) Tj\n"
        "0 -15 Td\n"
        "(Profit after tax PAT rose 4.7% YoY to Rs 6,506 crore) Tj\n"
        "0 -15 Td\n"
        "(Basic earnings per share was Rs 15.70) Tj\n"
        "ET\n"
    ).encode("latin-1")

    compressed = zlib.compress(stream)
    pdf = (
        b"%PDF-1.4\n1 0 obj\n<< /Length "
        + str(len(compressed)).encode("latin-1")
        + b" /Filter /FlateDecode >>\nstream\n"
        + compressed
        + b"\nendstream\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
    )

    extractor = EarningsReportExtractor()
    report, meta = extractor.extract(
        content=pdf,
        ticker="INFY",
        source_type="PDF",
        session=session,
        use_llm=False,
        save=True,
    )

    assert report.symbol == "INFY"
    assert report.revenue_cr == Decimal("40986.00")
    assert report.ebitda_cr == Decimal("8648.00")
    assert report.pat_cr == Decimal("6506.00")
    assert report.source_type == "PDF"


def test_extractor_with_xbrl_content():
    session = _create_sqlite_session()

    xbrl_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrl>
        <Symbol>RELIANCE</Symbol>
        <FiscalQuarter>Q2 FY27</FiscalQuarter>
        <RevenueFromOperations unitRef="Crores">235481.00</RevenueFromOperations>
        <EBITDA unitRef="Crores">43934.00</EBITDA>
        <ProfitLossAfterTax unitRef="Crores">19850.00</ProfitLossAfterTax>
        <BasicEarningsLossPerShare>29.36</BasicEarningsLossPerShare>
        <YoYRevenueGrowthPct>11.20</YoYRevenueGrowthPct>
        <YoYPatGrowthPct>13.50</YoYPatGrowthPct>
    </xbrl>
    """

    extractor = EarningsReportExtractor()
    report, meta = extractor.extract(
        content=xbrl_xml,
        ticker="RELIANCE",
        source_type="XBRL",
        session=session,
        use_llm=False,
        save=True,
    )

    assert report.symbol == "RELIANCE"
    assert report.revenue_cr == Decimal("235481.00")
    assert report.pat_cr == Decimal("19850.00")
    assert meta["extraction_model"] == "xbrl-direct"


def test_tatamotors_alias_sync_on_report():
    session = _create_sqlite_session()

    text = (
        "Tata Motors consolidated Q2 FY27: Revenue from operations stood at "
        "Rs 101,450 crore. PAT rose to Rs 4,450 crore."
    )
    extractor = EarningsReportExtractor()
    report, _ = extractor.extract(
        content=text,
        ticker="TATAMOTORS",
        quarter="Q2 FY27",
        session=session,
        use_llm=False,
        save=True,
    )

    # Both TATAMOTORS and TMPV should be queryable
    rep_tmpv = get_latest_earnings_report(session, "TMPV")
    assert rep_tmpv is not None
    assert rep_tmpv.revenue_cr == Decimal("101450.00")

    rep_tm = get_latest_earnings_report(session, "TATAMOTORS")
    assert rep_tm is not None
    assert rep_tm.revenue_cr == Decimal("101450.00")
