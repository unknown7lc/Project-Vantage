"""Unit tests for corporate earnings announcement and board meeting detection (WP-50)."""

from datetime import UTC, date, datetime

from app.earnings.detector import (
    EarningsDetector,
    extract_date_from_text,
    extract_quarter_from_text,
    find_symbol_in_text,
)
from app.earnings.models import EarningsStatus


def test_extract_date_from_text_formats():
    # 1. ISO format
    d1 = extract_date_from_text("Board meeting scheduled on 2026-11-25 to consider results")
    assert d1 == date(2026, 11, 25)

    # 2. Text Month with ordinals: "25th November 2026"
    d2 = extract_date_from_text("Board to meet on 28th November 2026 for quarterly results")
    assert d2 == date(2026, 11, 28)

    # 3. Text Month with comma: "November 08, 2026"
    d3 = extract_date_from_text("Results scheduled for November 8, 2026 by committee")
    assert d3 == date(2026, 11, 8)

    # 4. Abbreviated month: "15-Dec-2026"
    d4 = extract_date_from_text("Company intimates meeting on 15-Dec-2026")
    assert d4 == date(2026, 12, 15)

    # 5. DD-MM-YYYY format
    d5 = extract_date_from_text("Audit committee review on 30/10/2026")
    assert d5 == date(2026, 10, 30)

    # 6. DD.MM.YYYY dot format
    d6 = extract_date_from_text("Meeting scheduled on 25.11.2026")
    assert d6 == date(2026, 11, 25)

    # 7. Date without explicit year (inferred from reference_date)
    d7 = extract_date_from_text(
        "Board to meet on 28th November to consider Q3 results",
        reference_date=date(2026, 11, 15),
    )
    assert d7 == date(2026, 11, 28)

    d8 = extract_date_from_text(
        "Results announcement scheduled on Nov 28",
        reference_date=date(2026, 11, 1),
    )
    assert d8 == date(2026, 11, 28)

    # 8. Multiple dates in announcement: meeting date prioritized over intimation date
    d9 = extract_date_from_text(
        "Intimation dated 10th November 2026: Board meeting scheduled on "
        "28th November 2026 to consider financial results"
    )
    assert d9 == date(2026, 11, 28)

    # 9. None when no valid date present
    d10 = extract_date_from_text("Company announces generic expansion plans")
    assert d10 is None


def test_extract_quarter_from_text():
    # Explicit Q2 FY27
    q1 = extract_quarter_from_text("Unaudited financial results for Q2 FY27")
    assert q1 == "Q2 FY27"

    # Explicit Q3 without FY, inferred from date
    q2 = extract_quarter_from_text(
        "Board to consider Q3 results", fallback_date=date(2026, 11, 25)
    )
    assert q2 == "Q3 FY27"

    # Quarter ended September 30 phrasing (SEBI standard)
    q3_sebi = extract_quarter_from_text(
        "Financial results for the quarter ended September 30, 2026"
    )
    assert q3_sebi == "Q2 FY27"

    q1_sebi = extract_quarter_from_text("Results for the quarter ended 30th June 2026")
    assert q1_sebi == "Q1 FY27"

    # Inferred from November date (Q2 in Indian financial calendar)
    q3 = extract_quarter_from_text(
        "Financial results for the period", fallback_date=date(2026, 11, 8)
    )
    assert q3 == "Q2 FY27"

    # Inferred from January date (Q3)
    q4 = extract_quarter_from_text(
        "Financial results for the period", fallback_date=date(2027, 1, 15)
    )
    assert q4 == "Q3 FY27"


def test_find_symbol_in_text():
    assert find_symbol_in_text("Reliance Industries board to consider dividend") == "RELIANCE"
    assert find_symbol_in_text("TCS reports quarterly net profit") == "TCS"
    assert find_symbol_in_text("Tata Motors intimates meeting") == "TMPV"
    assert find_symbol_in_text("TATAMOTORS board to consider results") == "TMPV"
    assert find_symbol_in_text("Larsen & Toubro Ltd announces board meeting") == "LT"
    assert find_symbol_in_text("HDFC Bank Q2 net profit jumps 15%") == "HDFCBANK"
    assert find_symbol_in_text("Global oil prices stabilize") is None


def test_detect_board_meeting_scheduled():
    detector = EarningsDetector(blackout_days=1)
    published_at = datetime(2026, 11, 10, 10, 30, 0, tzinfo=UTC)

    # Board meeting notification for future date
    event = detector.detect_announcement(
        title="Infosys board meeting scheduled on 2026-11-20 to consider Q3 financial results",
        summary=(
            "The Board of Directors of Infosys Limited will meet on "
            "November 20, 2026 to approve unaudited results."
        ),
        published_at=published_at,
        announcement_id="news_infy_bm_01",
    )

    assert event is not None
    assert event.symbol == "INFY"
    assert event.company_name == "Infosys Limited"
    assert event.announcement_date == date(2026, 11, 20)
    assert event.fiscal_quarter == "Q3 FY27"
    assert event.status == EarningsStatus.UPCOMING.value
    assert event.raw_announcement_id == "news_infy_bm_01"


def test_detect_board_meeting_regulation_29():
    detector = EarningsDetector(blackout_days=1)
    published_at = datetime(2026, 11, 15, 9, 0, 0, tzinfo=UTC)

    # SEBI Regulation 29 filing without explicit 4-digit year in body
    event = detector.detect_announcement(
        title="TCS: Intimation under Regulation 29 of SEBI (LODR) Regulations, 2015",
        summary=(
            "Notice is given that a meeting of the Board of Directors is scheduled on "
            "28th November to consider and approve financial results."
        ),
        published_at=published_at,
        announcement_id="news_tcs_reg29",
    )

    assert event is not None
    assert event.symbol == "TCS"
    assert event.announcement_date == date(2026, 11, 28)
    assert event.status == EarningsStatus.UPCOMING.value


def test_detect_results_declared():
    detector = EarningsDetector(blackout_days=1)
    published_at = datetime(2026, 10, 24, 15, 45, 0, tzinfo=UTC)

    # Results declared / announced
    event = detector.detect_announcement(
        title="Tata Steel declares Q2 financial results: PAT drops 23% YoY to ₹1,420 Cr",
        summary="Consolidated revenue for the quarter stood at ₹53,490 Cr amid European headwinds.",
        published_at=published_at,
        announcement_id="news_ts_res_01",
    )

    assert event is not None
    assert event.symbol == "TATASTEEL"
    assert event.fiscal_quarter == "Q2 FY27"
    assert event.status == EarningsStatus.ANNOUNCED.value
    assert event.blackout_active is False


def test_detect_negative_non_earnings_news():
    detector = EarningsDetector(blackout_days=1)

    # General market commentary or operational news without financial results
    ev1 = detector.detect_announcement(
        title="Reliance Retail opens 50 new stores across Maharashtra",
        summary="Retail footprint expanded significantly during festive season.",
    )
    assert ev1 is None

    ev2 = detector.detect_announcement(
        title="Larsen & Toubro bags mega offshore EPC order worth ₹4,000 Cr in Middle East",
        summary="Hydrocarbon division secures major turnkey contract from international client.",
    )
    assert ev2 is None
