"""Unit tests for app.archive.models."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.archive.models import (
    ArchiveInterval,
    ArchiveManifest,
    HistoricalBar,
    ManifestFileEntry,
)
from app.market_clock import IST
from app.paper.fills import Bar


def test_historical_bar_creation_and_paise():
    ts = datetime(2026, 11, 18, 9, 15, tzinfo=IST)
    bar = HistoricalBar(
        ts=ts,
        open=Decimal("2500.50"),
        high=Decimal("2520.00"),
        low=Decimal("2495.25"),
        close=Decimal("2510.75"),
        volume=12500,
        oi=5000,
    )
    assert bar.open_paise == 250050
    assert bar.high_paise == 252000
    assert bar.low_paise == 249525
    assert bar.close_paise == 251075
    assert bar.volume == 12500
    assert bar.oi == 5000


def test_historical_bar_validation_naive_ts():
    with pytest.raises(ValueError, match="timezone-aware"):
        HistoricalBar(
            ts=datetime(2026, 11, 18, 9, 15),  # naive
            open=Decimal("100.00"),
            high=Decimal("105.00"),
            low=Decimal("95.00"),
            close=Decimal("102.00"),
        )


def test_historical_bar_validation_inconsistent_ohlc():
    ts = datetime(2026, 11, 18, 9, 15, tzinfo=UTC)
    # High lower than open
    with pytest.raises(ValueError, match="inconsistent OHLC"):
        HistoricalBar(
            ts=ts,
            open=Decimal("100.00"),
            high=Decimal("98.00"),
            low=Decimal("95.00"),
            close=Decimal("97.00"),
        )
    # Low higher than close
    with pytest.raises(ValueError, match="inconsistent OHLC"):
        HistoricalBar(
            ts=ts,
            open=Decimal("100.00"),
            high=Decimal("105.00"),
            low=Decimal("99.00"),
            close=Decimal("95.00"),
        )


def test_historical_bar_validation_negative_vol_or_oi():
    ts = datetime(2026, 11, 18, 9, 15, tzinfo=UTC)
    with pytest.raises(ValueError, match="volume cannot be negative"):
        HistoricalBar(
            ts=ts,
            open=Decimal("100.00"),
            high=Decimal("105.00"),
            low=Decimal("95.00"),
            close=Decimal("102.00"),
            volume=-1,
        )
    with pytest.raises(ValueError, match="open interest cannot be negative"):
        HistoricalBar(
            ts=ts,
            open=Decimal("100.00"),
            high=Decimal("105.00"),
            low=Decimal("95.00"),
            close=Decimal("102.00"),
            oi=-5,
        )


def test_historical_bar_conversion_to_and_from_fill_bar():
    ts = datetime(2026, 11, 18, 10, 0, tzinfo=IST)
    fill_bar = Bar(
        ts=ts,
        open=Decimal("150.00"),
        high=Decimal("155.00"),
        low=Decimal("148.00"),
        close=Decimal("152.00"),
        volume=800,
    )
    hist_bar = HistoricalBar.from_bar(fill_bar, oi=120)
    assert hist_bar.ts == ts
    assert hist_bar.open == Decimal("150.00")
    assert hist_bar.oi == 120

    converted_back = hist_bar.to_bar()
    assert converted_back == fill_bar


def test_historical_bar_from_raw_candle():
    candle = ["2026-11-18T09:15:00+05:30", 2450.5, 2460.0, 2445.0, 2455.25, 10500, 3200]
    bar = HistoricalBar.from_raw_candle(candle)
    assert bar.ts.astimezone(IST).hour == 9
    assert bar.ts.astimezone(IST).minute == 15
    assert bar.open == Decimal("2450.5")
    assert bar.high == Decimal("2460.0")
    assert bar.low == Decimal("2445.0")
    assert bar.close == Decimal("2455.25")
    assert bar.volume == 10500
    assert bar.oi == 3200


def test_historical_bar_from_raw_candle_string_float_vol_and_oi():
    # Broker sometimes returns float strings in json or float volumes
    candle = ["2026-11-18T09:15:00+05:30", 2450.5, 2460.0, 2445.0, 2455.25, "10500.0", "3200.0"]
    bar = HistoricalBar.from_raw_candle(candle)
    assert bar.volume == 10500
    assert bar.oi == 3200


def test_historical_bar_from_raw_candle_clamps_broker_micro_glitches():
    # Broker aggregation glitch where high is 2450.0 but open is 2450.05
    candle = ["2026-11-18T09:15:00+05:30", 2450.05, 2450.00, 2445.0, 2448.00, 500, 10]
    bar = HistoricalBar.from_raw_candle(candle)
    assert bar.high == Decimal("2450.05")  # clamped to open
    assert bar.low == Decimal("2445.0")


def test_archive_interval_canonicalization():
    assert ArchiveInterval.canonical("1m") == "1m"
    assert ArchiveInterval.canonical("1min") == "1m"
    assert ArchiveInterval.canonical("5m") == "5m"
    assert ArchiveInterval.canonical("5min") == "5m"
    assert ArchiveInterval.canonical("15m") == "15m"
    assert ArchiveInterval.canonical("30m") == "30m"
    assert ArchiveInterval.canonical("1d") == "1d"
    assert ArchiveInterval.canonical("day") == "1d"
    assert ArchiveInterval.canonical("daily") == "1d"
    assert ArchiveInterval.canonical("D") == "1d"
    assert ArchiveInterval.canonical("1w") == "1w"
    assert ArchiveInterval.canonical("1M") == "1M"

    with pytest.raises(ValueError, match="Unsupported interval"):
        ArchiveInterval.canonical("2h")


def test_archive_interval_upstox_unit_and_max_chunk_days():
    unit, intv = ArchiveInterval.upstox_unit_interval("1m")
    assert unit == "minutes"
    assert intv == "1"
    assert ArchiveInterval.max_chunk_days("1m") == 28  # 28-day cap avoids Feb 1-month UDAPI1148

    unit, intv = ArchiveInterval.upstox_unit_interval("5m")
    assert unit == "minutes"
    assert intv == "5"
    assert ArchiveInterval.max_chunk_days("5m") == 28

    unit, intv = ArchiveInterval.upstox_unit_interval("1d")
    assert unit == "days"
    assert intv == "1"
    assert ArchiveInterval.max_chunk_days("1d") == 365


def test_manifest_serialization_round_trip():
    entry = ManifestFileEntry(
        symbol="RELIANCE",
        interval="1m",
        file_path="1m/RELIANCE.parquet",
        from_ts="2026-11-10T09:15:00+05:30",
        to_ts="2026-11-18T15:30:00+05:30",
        bar_count=3000,
        file_size_bytes=45000,
        sha256="abcdef123456",
    )
    manifest = ArchiveManifest(
        archive_version="1.0",
        generated_at="2026-11-18T18:00:00Z",
        universe=["RELIANCE"],
        intervals=["1m"],
        files={"1m/RELIANCE.parquet": entry},
        total_bars=3000,
        total_size_bytes=45000,
    )
    d = manifest.to_dict()
    restored = ArchiveManifest.from_dict(d)
    assert restored.archive_version == "1.0"
    assert restored.total_bars == 3000
    assert "1m/RELIANCE.parquet" in restored.files
    f = restored.files["1m/RELIANCE.parquet"]
    assert f.symbol == "RELIANCE"
    assert f.sha256 == "abcdef123456"
