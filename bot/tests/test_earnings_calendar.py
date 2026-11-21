"""Unit tests for corporate earnings calendar and Gate RC-09 blackout calculations (WP-50)."""

from datetime import date, datetime, timedelta

import pytest

from app.earnings.calendar import (
    build_risk_earnings_calendar,
    evaluate_blackout_gate,
    get_active_blackouts,
)
from app.earnings.models import EarningsEvent, EarningsStatus
from app.market_clock import IST


@pytest.fixture
def sample_events() -> list[EarningsEvent]:
    base_date = date(2026, 11, 20)
    return [
        EarningsEvent(
            id="earn_rel_01",
            symbol="RELIANCE",
            company_name="Reliance Industries Ltd",
            announcement_date=base_date,  # Today (T-0)
            fiscal_quarter="Q2 FY27",
            status=EarningsStatus.UPCOMING.value,
        ),
        EarningsEvent(
            id="earn_tcs_02",
            symbol="TCS",
            company_name="Tata Consultancy Services Ltd",
            announcement_date=base_date + timedelta(days=1),  # Tomorrow (T-1)
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.UPCOMING.value,
        ),
        EarningsEvent(
            id="earn_infy_03",
            symbol="INFY",
            company_name="Infosys Limited",
            announcement_date=base_date + timedelta(days=5),  # In 5 days (inside swing hold)
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.UPCOMING.value,
        ),
        EarningsEvent(
            id="earn_sbin_04",
            symbol="SBIN",
            company_name="State Bank of India",
            announcement_date=base_date + timedelta(days=30),  # In 30 days (outside swing hold)
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.UPCOMING.value,
        ),
        EarningsEvent(
            id="earn_maruti_05",
            symbol="MARUTI",
            company_name="Maruti Suzuki India Ltd",
            announcement_date=base_date - timedelta(days=2),  # Past event
            fiscal_quarter="Q2 FY27",
            status=EarningsStatus.ANNOUNCED.value,
            actual_eps=118.20,
            surprise_pct=5.07,
        ),
    ]


def test_blackout_window_computation():
    ann_date = date(2026, 11, 21)
    ev = EarningsEvent(
        id="test_ev",
        symbol="HDFCBANK",
        company_name="HDFC Bank Ltd",
        announcement_date=ann_date,
        fiscal_quarter="Q3 FY27",
    )

    # 1. Day before announcement (2026-11-20): T-1 blackout active
    st, active, start_dt, end_dt = ev.compute_blackout_window(
        as_of=date(2026, 11, 20), blackout_days=1
    )
    assert active is True
    assert st == EarningsStatus.BLACKOUT_ACTIVE.value
    assert start_dt == datetime(2026, 11, 20, 0, 0, 0, tzinfo=IST)
    assert end_dt == datetime(2026, 11, 21, 23, 59, 59, tzinfo=IST)

    # 2. Announcement day itself (2026-11-21): T-0 blackout active
    st, active, _, _ = ev.compute_blackout_window(as_of=date(2026, 11, 21), blackout_days=1)
    assert active is True
    assert st == EarningsStatus.BLACKOUT_ACTIVE.value

    # 3. Two days before announcement (2026-11-19): outside T-1 window
    st, active, _, _ = ev.compute_blackout_window(as_of=date(2026, 11, 19), blackout_days=1)
    assert active is False
    assert st == EarningsStatus.UPCOMING.value

    # 4. Results already announced: blackout lifted even if inside window
    ev.status = EarningsStatus.ANNOUNCED.value
    st, active, _, _ = ev.compute_blackout_window(as_of=date(2026, 11, 20), blackout_days=1)
    assert active is False
    assert st == EarningsStatus.ANNOUNCED.value

    # 5. Day after announcement (2026-11-22): results date has passed -> status ANNOUNCED
    ev.status = EarningsStatus.UPCOMING.value
    st, active, _, _ = ev.compute_blackout_window(as_of=date(2026, 11, 22), blackout_days=1)
    assert active is False
    assert st == EarningsStatus.ANNOUNCED.value


def test_build_risk_earnings_calendar(sample_events):
    as_of = date(2026, 11, 20)
    risk_cal = build_risk_earnings_calendar(sample_events, as_of=as_of)

    # RELIANCE (today), TCS (tomorrow), INFY (in 5d), SBIN (in 30d) should be present
    assert "RELIANCE" in risk_cal
    assert risk_cal["RELIANCE"] == date(2026, 11, 20)
    assert "TCS" in risk_cal
    assert risk_cal["TCS"] == date(2026, 11, 21)
    assert "INFY" in risk_cal
    assert "SBIN" in risk_cal

    # MARUTI is ANNOUNCED and past -> must NOT be present
    assert "MARUTI" not in risk_cal

    # Test alias synchronization: TATAMOTORS event maps to both TATAMOTORS and TMPV
    tm_event = EarningsEvent(
        id="earn_tm_test",
        symbol="TATAMOTORS",
        company_name="Tata Motors Ltd",
        announcement_date=as_of + timedelta(days=2),
        fiscal_quarter="Q3 FY27",
    )
    cal_with_tm = build_risk_earnings_calendar([tm_event], as_of=as_of)
    assert cal_with_tm["TATAMOTORS"] == as_of + timedelta(days=2)
    assert cal_with_tm["TMPV"] == as_of + timedelta(days=2)


def test_get_active_blackouts(sample_events):
    as_of = date(2026, 11, 20)
    blackouts = get_active_blackouts(sample_events, as_of=as_of, blackout_days=1)

    # Only RELIANCE (T-0) and TCS (T-1) should have active blackout
    blackout_syms = {b.symbol for b in blackouts}
    assert blackout_syms == {"RELIANCE", "TCS"}
    for b in blackouts:
        assert b.blackout_active is True
        assert b.status == EarningsStatus.BLACKOUT_ACTIVE.value


def test_evaluate_blackout_gate_intraday():
    as_of = date(2026, 11, 20)

    # T-1: tomorrow -> blocked
    passed, msg = evaluate_blackout_gate(
        symbol="TCS",
        announcement_date=date(2026, 11, 21),
        as_of=as_of,
        blackout_days=1,
        horizon="INTRADAY",
    )
    assert passed is False
    assert "T-1 blackout" in msg

    # T-0: today -> blocked
    passed, msg = evaluate_blackout_gate(
        symbol="RELIANCE",
        announcement_date=date(2026, 11, 20),
        as_of=as_of,
        blackout_days=1,
        horizon="INTRADAY",
    )
    assert passed is False
    assert "T-0 blackout" in msg

    # T-2: day after tomorrow -> clean for intraday
    passed, msg = evaluate_blackout_gate(
        symbol="INFY",
        announcement_date=date(2026, 11, 22),
        as_of=as_of,
        blackout_days=1,
        horizon="INTRADAY",
    )
    assert passed is True
    assert "No upcoming earnings" in msg

    # No upcoming announcement -> clean
    passed, msg = evaluate_blackout_gate(
        symbol="WIPRO",
        announcement_date=None,
        as_of=as_of,
        blackout_days=1,
        horizon="INTRADAY",
    )
    assert passed is True


def test_evaluate_blackout_gate_swing_horizon():
    as_of = date(2026, 11, 20)

    # SWING position: results in 5 days (inside max_hold 10 days) -> blocked
    passed, msg = evaluate_blackout_gate(
        symbol="INFY",
        announcement_date=date(2026, 11, 25),
        as_of=as_of,
        blackout_days=1,
        horizon="SWING",
        swing_max_hold=10,
    )
    assert passed is False
    assert "inside swing hold window" in msg

    # SWING position: results in 15 days (outside max_hold 10 days) -> passed
    passed, msg = evaluate_blackout_gate(
        symbol="SBIN",
        announcement_date=date(2026, 12, 5),
        as_of=as_of,
        blackout_days=1,
        horizon="SWING",
        swing_max_hold=10,
    )
    assert passed is True


def test_evaluate_blackout_gate_strategy_bypass():
    as_of = date(2026, 11, 20)

    # Specialized earnings strategies bypass blackout
    passed, msg = evaluate_blackout_gate(
        symbol="RELIANCE",
        announcement_date=date(2026, 11, 20),
        as_of=as_of,
        blackout_days=1,
        strategy="earnings_event",
    )
    assert passed is True
    assert "owned by specialized earnings strategy" in msg

    passed, msg = evaluate_blackout_gate(
        symbol="TCS",
        announcement_date=date(2026, 11, 21),
        as_of=as_of,
        blackout_days=1,
        strategy="earnings_drift",
    )
    assert passed is True
