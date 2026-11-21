"""Tests for database persistence and querying of corporate earnings events (WP-50)."""

from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.earnings.models import EarningsEvent, EarningsStatus
from app.earnings.store import (
    load_active_blackouts,
    load_earnings_calendar,
    load_risk_earnings_calendar,
    seed_default_earnings,
    upsert_earnings_event,
)
from app.models import Base


def test_earnings_store_crud_and_seed(tmp_path):
    db_path = tmp_path / "test_earnings.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        # 1. Seed initial canonical calendar
        seeded_count = seed_default_earnings(session)
        session.commit()
        assert seeded_count == 13

        # 2. Query calendar as of 2026-11-08 (RELIANCE announcement day, BAJFINANCE tomorrow)
        as_of = date(2026, 11, 8)
        events = load_earnings_calendar(session, as_of=as_of, blackout_days=1)
        assert len(events) == 13

        # Check RELIANCE is blackout active
        rel_event = next(e for e in events if e.symbol == "RELIANCE")
        assert rel_event.blackout_active is True
        assert rel_event.status == EarningsStatus.BLACKOUT_ACTIVE.value

        # Check BAJFINANCE is blackout active (announcement 2026-11-09, T-1)
        baj_event = next(e for e in events if e.symbol == "BAJFINANCE")
        assert baj_event.blackout_active is True
        assert baj_event.status == EarningsStatus.BLACKOUT_ACTIVE.value

        # Check TCS is UPCOMING (announcement 2026-11-18, T-10)
        tcs_event = next(e for e in events if e.symbol == "TCS")
        assert tcs_event.blackout_active is False
        assert tcs_event.status == EarningsStatus.UPCOMING.value

        # Check SBIN is ANNOUNCED (announced 2026-10-28)
        sbin_event = next(e for e in events if e.symbol == "SBIN")
        assert sbin_event.blackout_active is False
        assert sbin_event.status == EarningsStatus.ANNOUNCED.value
        assert sbin_event.actual_eps == 22.45

        # 3. Query active blackouts
        blackouts = load_active_blackouts(session, as_of=as_of, blackout_days=1)
        blackout_symbols = {b.symbol for b in blackouts}
        assert "RELIANCE" in blackout_symbols
        assert "BAJFINANCE" in blackout_symbols
        assert "TCS" not in blackout_symbols
        assert "SBIN" not in blackout_symbols

        # 4. Query risk earnings calendar
        risk_cal = load_risk_earnings_calendar(session, as_of=as_of, blackout_days=1)
        assert "RELIANCE" in risk_cal
        assert "BAJFINANCE" in risk_cal
        assert "TCS" in risk_cal
        # Past announced results are excluded from risk blackout map
        assert "SBIN" not in risk_cal
        assert "TATASTEEL" not in risk_cal


def test_earnings_store_upsert_idempotency(tmp_path):
    db_path = tmp_path / "test_earnings_upsert.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        # Create initial event
        ev = EarningsEvent(
            id="earn_hdfc_q3",
            symbol="HDFCBANK",
            company_name="HDFC Bank Ltd",
            announcement_date=date(2026, 11, 25),
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.UPCOMING.value,
            consensus_eps=24.10,
        )
        saved = upsert_earnings_event(session, ev)
        session.commit()
        assert saved.symbol == "HDFCBANK"
        assert saved.status == EarningsStatus.UPCOMING.value

        # Update the event with declared actual results for same symbol & quarter
        updated_ev = EarningsEvent(
            id="earn_hdfc_q3",
            symbol="HDFCBANK",
            company_name="HDFC Bank Ltd",
            announcement_date=date(2026, 11, 25),
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.ANNOUNCED.value,
            consensus_eps=24.10,
            actual_eps=25.50,
            surprise_pct=5.81,
            post_earnings_move_pct=1.45,
            llm_summary="Solid NII growth and net interest margin holding at 3.45%.",
        )
        updated = upsert_earnings_event(session, updated_ev)
        session.commit()

        assert updated.status == EarningsStatus.ANNOUNCED.value
        assert updated.actual_eps == 25.50
        assert updated.surprise_pct == 5.81

        # Confirm only 1 row exists
        all_events = load_earnings_calendar(session, symbols=["HDFCBANK"])
        assert len(all_events) == 1
        assert all_events[0].actual_eps == 25.50

        # Attempt to demote already ANNOUNCED event with a late UPCOMING board meeting notice
        stale_notice = EarningsEvent(
            id="earn_hdfc_q3",
            symbol="HDFCBANK",
            company_name="HDFC Bank Ltd",
            announcement_date=date(2026, 11, 25),
            fiscal_quarter="Q3 FY27",
            status=EarningsStatus.UPCOMING.value,
        )
        not_demoted = upsert_earnings_event(session, stale_notice)
        session.commit()
        # Status must remain ANNOUNCED
        assert not_demoted.status == EarningsStatus.ANNOUNCED.value
        assert not_demoted.actual_eps == 25.50


def test_earnings_store_seed_persists_across_sessions(tmp_path):
    db_path = tmp_path / "test_earnings_persist.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)

    # 1. Seed without manual commit - seed_default_earnings must commit internally
    with Session(engine) as session1:
        count = seed_default_earnings(session1)
        assert count == 13

    # 2. Open fresh session and verify rows persisted
    with Session(engine) as session2:
        events = load_earnings_calendar(session2)
        assert len(events) == 13

        # Test TMPV query loads TATAMOTORS event
        tmpv_events = load_earnings_calendar(session2, symbols=["TMPV"])
        assert len(tmpv_events) == 1
        assert tmpv_events[0].symbol in ("TATAMOTORS", "TMPV")
