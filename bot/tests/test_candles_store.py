"""Tests for bot/app/candles_store.py (D-035 warm-up history persistence)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.candles_store import (
    _recent_trading_days,
    load_warmup_bars,
    persist_session_bars,
    upsert_candles_5m,
)
from app.market_clock import IST
from app.models import Base, Candle5m
from app.paper.fills import Bar

DAY = date(2026, 11, 18)  # Wednesday
ONE_MINUTE = timedelta(minutes=1)


def at(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=IST)


def make_bar(d: date, hh: int, mm: int, close: int = 100, volume: int = 1000) -> Bar:
    return Bar(
        ts=at(d, hh, mm),
        open=Decimal(close - 1),
        high=Decimal(close + 2),
        low=Decimal(close - 2),
        close=Decimal(close),
        volume=volume,
    )


def make_1m_bars(
    d: date, symbol: str, start_hh: int = 9, start_mm: int = 15, count: int = 5
) -> list[tuple[str, Bar]]:
    """Generate `count` consecutive 1-minute bars for one symbol starting at hh:mm."""
    return [
        (symbol, Bar(
            ts=at(d, start_hh, start_mm) + ONE_MINUTE * i,
            open=Decimal(100 + i),
            high=Decimal(102 + i),
            low=Decimal(99 + i),
            close=Decimal(101 + i),
            volume=1000 * (i + 1),
        ))
        for i in range(count)
    ]


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session_ = sessionmaker(bind=engine, expire_on_commit=False)
    with Session_() as session:
        yield session


# ---------------------------------------------------------------------------
# upsert_candles_5m
# ---------------------------------------------------------------------------


class TestUpsertCandles5m:
    def test_insert_new_bars(self, db_session: Session):
        bars = [
            ("RELIANCE", make_bar(DAY, 9, 15)),
            ("RELIANCE", make_bar(DAY, 9, 20, close=105)),
            ("TCS", make_bar(DAY, 9, 15, close=200)),
        ]
        count = upsert_candles_5m(db_session, bars)
        db_session.commit()
        assert count == 3
        rows = db_session.scalars(select(Candle5m)).all()
        assert len(rows) == 3

    def test_idempotent_upsert(self, db_session: Session):
        bar = ("RELIANCE", make_bar(DAY, 9, 15))
        upsert_candles_5m(db_session, [bar])
        db_session.commit()

        # Upsert again with different close
        updated_bar = ("RELIANCE", make_bar(DAY, 9, 15, close=999))
        count = upsert_candles_5m(db_session, [updated_bar])
        db_session.commit()

        assert count == 1
        row = db_session.get(Candle5m, ("RELIANCE", at(DAY, 9, 15)))
        assert row is not None
        assert row.close == Decimal(999)

    def test_empty_list_returns_zero(self, db_session: Session):
        assert upsert_candles_5m(db_session, []) == 0


# ---------------------------------------------------------------------------
# _recent_trading_days
# ---------------------------------------------------------------------------


class TestRecentTradingDays:
    def test_skips_weekends(self):
        # Monday 18 Nov 2026: the 3 trading days before it are Fri 14, Thu 13, Wed 12
        # (but 14 Nov is a weekday; assuming no holidays other than what nse_holidays has)
        mon = date(2026, 11, 18)
        days = _recent_trading_days(mon, 3)
        assert len(days) == 3
        assert all(d.weekday() < 5 for d in days)
        assert all(d < mon for d in days)

    def test_skips_holidays(self):
        # 24 Nov 2026 is Guru Nanak Jayanti (a holiday in nse_holidays)
        # So days before 25 Nov should skip 24 Nov
        wed = date(2026, 11, 25)
        days = _recent_trading_days(wed, 3)
        assert date(2026, 11, 24) not in days
        assert len(days) == 3

    def test_zero_sessions(self):
        assert _recent_trading_days(DAY, 0) == []


# ---------------------------------------------------------------------------
# load_warmup_bars
# ---------------------------------------------------------------------------


class TestLoadWarmupBars:
    def test_reads_bars_from_previous_sessions(self, db_session: Session):
        # Seed bars for Fri 13 Nov and Mon 17 Nov (both trading days before 18 Nov)
        # 13 Nov 2026 is a Friday, 17 Nov is a Monday
        fri = date(2026, 11, 13)
        mon = date(2026, 11, 17)
        bars = [
            ("RELIANCE", make_bar(fri, 9, 15, close=100)),
            ("RELIANCE", make_bar(fri, 9, 20, close=101)),
            ("RELIANCE", make_bar(mon, 9, 15, close=110)),
            ("RELIANCE", make_bar(mon, 9, 20, close=111)),
        ]
        upsert_candles_5m(db_session, bars)
        db_session.commit()

        result = load_warmup_bars(db_session, ["RELIANCE"], DAY, n_sessions=3)
        assert "RELIANCE" in result
        loaded = result["RELIANCE"]
        assert len(loaded) == 4
        # Sorted oldest first
        assert loaded[0].ts < loaded[-1].ts

    def test_returns_empty_when_no_bars(self, db_session: Session):
        result = load_warmup_bars(db_session, ["RELIANCE"], DAY, n_sessions=3)
        assert result == {}

    def test_filters_by_symbols(self, db_session: Session):
        mon = date(2026, 11, 17)
        bars = [
            ("RELIANCE", make_bar(mon, 9, 15, close=100)),
            ("TCS", make_bar(mon, 9, 15, close=200)),
        ]
        upsert_candles_5m(db_session, bars)
        db_session.commit()

        result = load_warmup_bars(db_session, ["RELIANCE"], DAY, n_sessions=3)
        assert "RELIANCE" in result
        assert "TCS" not in result


# ---------------------------------------------------------------------------
# persist_session_bars (aggregate 1m -> 5m then upsert)
# ---------------------------------------------------------------------------


class TestPersistSessionBars:
    def test_aggregates_and_persists(self, db_session: Session):
        # 5 consecutive 1-minute bars from 09:15 -> one complete 5-minute bar
        one_m = make_1m_bars(DAY, "RELIANCE", 9, 15, 5)
        count = persist_session_bars(db_session, one_m)
        db_session.commit()

        assert count == 1
        row = db_session.get(Candle5m, ("RELIANCE", at(DAY, 9, 15)))
        assert row is not None
        assert row.open == Decimal(100)
        assert row.close == Decimal(105)

    def test_incomplete_bucket_not_persisted(self, db_session: Session):
        # Only 4 of 5 minutes -> no 5-minute bar
        one_m = make_1m_bars(DAY, "RELIANCE", 9, 15, 4)
        count = persist_session_bars(db_session, one_m)
        db_session.commit()
        assert count == 0

    def test_multiple_symbols(self, db_session: Session):
        bars = make_1m_bars(DAY, "RELIANCE", 9, 15, 10) + make_1m_bars(DAY, "TCS", 9, 15, 5)
        count = persist_session_bars(db_session, bars)
        db_session.commit()
        assert count == 3  # RELIANCE: 09:15, 09:20; TCS: 09:15

    def test_idempotent_persist(self, db_session: Session):
        bars = make_1m_bars(DAY, "RELIANCE", 9, 15, 5)
        persist_session_bars(db_session, bars)
        db_session.commit()

        # Call again: should overwrite, not duplicate
        persist_session_bars(db_session, bars)
        db_session.commit()

        rows = db_session.scalars(
            select(Candle5m).where(Candle5m.symbol == "RELIANCE")
        ).all()
        assert len(rows) == 1

    def test_empty_input_returns_zero(self, db_session: Session):
        assert persist_session_bars(db_session, []) == 0


# ---------------------------------------------------------------------------
# _persist_after_close in engine/service.py
# ---------------------------------------------------------------------------


class DummyBarSource:
    def __init__(self, bars: list[tuple[str, Bar]]) -> None:
        self._bars = bars

    def bars_between(self, after: datetime, upto: datetime) -> list[tuple[str, Bar]]:
        return self._bars


class ExplodingBarSource:
    def bars_between(self, after: datetime, upto: datetime) -> list[tuple[str, Bar]]:
        raise RuntimeError("Upstox connection dropped")


class TestPersistAfterClose:
    def test_before_close_does_nothing(self, db_session: Session, monkeypatch):
        from app.engine import service
        monkeypatch.setattr(service, "_persisted_date", None)
        one_m = make_1m_bars(DAY, "RELIANCE", 9, 15, 5)
        bars = DummyBarSource(one_m)

        # 15:20 IST is before CLOSE (15:30)
        service._persist_after_close(db_session, at(DAY, 15, 20), bars)
        rows = db_session.scalars(select(Candle5m)).all()
        assert len(rows) == 0

    def test_after_close_persists_and_dedupes(self, db_session: Session, monkeypatch):
        from app.engine import service
        monkeypatch.setattr(service, "_persisted_date", None)
        one_m = make_1m_bars(DAY, "RELIANCE", 9, 15, 5)
        bars = DummyBarSource(one_m)

        # 15:35 IST is after CLOSE
        service._persist_after_close(db_session, at(DAY, 15, 35), bars)
        rows = db_session.scalars(select(Candle5m)).all()
        assert len(rows) == 1
        assert service._persisted_date == DAY

        # Second call on same day should be a no-op
        empty_bars = DummyBarSource([])
        service._persist_after_close(db_session, at(DAY, 15, 36), empty_bars)
        assert len(db_session.scalars(select(Candle5m)).all()) == 1

    def test_error_never_raises(self, db_session: Session, monkeypatch):
        from app.engine import service
        monkeypatch.setattr(service, "_persisted_date", None)
        bars = ExplodingBarSource()

        # Must not raise an exception even if bars_between explodes
        service._persist_after_close(db_session, at(DAY, 15, 35), bars)

