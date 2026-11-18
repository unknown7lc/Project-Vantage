"""Unit tests for app.archive.db_sync."""

from datetime import date, datetime, time
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.archive.db_sync import export_candles_5m_to_archive, import_archive_to_candles_5m
from app.archive.models import HistoricalBar
from app.archive.storage import (
    build_archive_manifest,
    load_bars_parquet,
    save_bars_parquet,
    verify_archive_integrity,
)
from app.market_clock import IST
from app.models import Base, Candle5m


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def _make_hist_bar(d: date, hh: int, mm: int, close: int = 100) -> HistoricalBar:
    ts = datetime.combine(d, time(hh, mm), tzinfo=IST)
    return HistoricalBar(
        ts=ts,
        open=Decimal(close - 1),
        high=Decimal(close + 2),
        low=Decimal(close - 2),
        close=Decimal(close),
        volume=5000,
        oi=100,
    )


def test_import_archive_to_candles_5m(tmp_path, db_session):
    # Tue 2026-11-17 is a trading day
    day = date(2026, 11, 17)
    bars = [
        _make_hist_bar(day, 9, 15, 100),
        _make_hist_bar(day, 9, 20, 102),
        _make_hist_bar(day, 9, 25, 105),
    ]
    save_bars_parquet("RELIANCE", "5m", bars, tmp_path)

    # Wed 2026-11-18 is reference today
    today = date(2026, 11, 18)
    count = import_archive_to_candles_5m(
        db_session,
        tmp_path,
        symbols=["RELIANCE"],
        n_sessions=3,
        today=today,
    )
    assert count == 3

    # Check rows in Candle5m
    rows = db_session.scalars(select(Candle5m).where(Candle5m.symbol == "RELIANCE")).all()
    assert len(rows) == 3
    assert rows[0].close == Decimal("100.00")
    assert rows[1].close == Decimal("102.00")
    assert rows[2].close == Decimal("105.00")

    # Idempotent re-run
    count2 = import_archive_to_candles_5m(
        db_session,
        tmp_path,
        symbols=["RELIANCE"],
        n_sessions=3,
        today=today,
    )
    assert count2 == 3
    total_rows = db_session.scalars(select(Candle5m)).all()
    assert len(total_rows) == 3


def test_export_candles_5m_to_archive(tmp_path, db_session):
    day = date(2026, 11, 17)
    db_session.add(
        Candle5m(
            symbol="TCS",
            ts=datetime.combine(day, time(9, 15), tzinfo=IST),
            open=Decimal("3500.00"),
            high=Decimal("3520.00"),
            low=Decimal("3490.00"),
            close=Decimal("3510.00"),
            volume=8000,
        )
    )
    db_session.commit()

    exported = export_candles_5m_to_archive(db_session, tmp_path, symbols=["TCS"])
    assert exported == 1

    loaded = load_bars_parquet("TCS", "5m", tmp_path)
    assert len(loaded) == 1
    assert loaded[0].close == Decimal("3510.00")
    assert loaded[0].volume == 8000

    # Ensure manifest was updated and integrity passes
    assert (tmp_path / "manifest.json").exists()
    check = verify_archive_integrity(tmp_path)
    assert check["valid"] is True
    assert check["verified_files"] == 1


def test_import_archive_verify_manifest_flag(tmp_path, db_session):
    day = date(2026, 11, 17)
    bars = [_make_hist_bar(day, 9, 15, 100)]
    save_bars_parquet("RELIANCE", "5m", bars, tmp_path)
    build_archive_manifest(tmp_path)

    # Valid manifest import succeeds
    count = import_archive_to_candles_5m(
        db_session,
        tmp_path,
        symbols=["RELIANCE"],
        n_sessions=1,
        today=date(2026, 11, 18),
        verify_manifest=True,
    )
    assert count == 1

    # Corrupted manifest raises
    with open(tmp_path / "5m" / "RELIANCE.parquet", "ab") as f:
        f.write(b"corrupt")

    with pytest.raises(ValueError, match="Archive integrity verification failed"):
        import_archive_to_candles_5m(
            db_session,
            tmp_path,
            symbols=["RELIANCE"],
            n_sessions=1,
            today=date(2026, 11, 18),
            verify_manifest=True,
        )
