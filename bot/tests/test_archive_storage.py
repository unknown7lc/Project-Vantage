"""Unit tests for app.archive.storage."""

from datetime import datetime
from decimal import Decimal

import pyarrow.parquet as pq

from app.archive.models import HistoricalBar
from app.archive.storage import (
    CANDLE_SCHEMA,
    build_archive_manifest,
    load_archive_manifest,
    load_bars_parquet,
    save_bars_parquet,
    verify_archive_integrity,
)
from app.market_clock import IST


def _sample_bars() -> list[HistoricalBar]:
    return [
        HistoricalBar(
            ts=datetime(2026, 11, 10, 9, 15, tzinfo=IST),
            open=Decimal("2500.25"),
            high=Decimal("2510.50"),
            low=Decimal("2498.00"),
            close=Decimal("2508.75"),
            volume=5000,
            oi=1000,
        ),
        HistoricalBar(
            ts=datetime(2026, 11, 10, 9, 20, tzinfo=IST),
            open=Decimal("2508.75"),
            high=Decimal("2515.00"),
            low=Decimal("2505.00"),
            close=Decimal("2512.50"),
            volume=6200,
            oi=1100,
        ),
        HistoricalBar(
            ts=datetime(2026, 11, 10, 9, 25, tzinfo=IST),
            open=Decimal("2512.50"),
            high=Decimal("2520.00"),
            low=Decimal("2510.00"),
            close=Decimal("2518.00"),
            volume=7100,
            oi=1250,
        ),
    ]


def test_save_and_load_parquet_round_trip(tmp_path):
    bars = _sample_bars()
    path = save_bars_parquet("RELIANCE", "5m", bars, tmp_path)
    assert path.exists()
    assert path.name == "RELIANCE.parquet"
    assert path.parent.name == "5m"

    # Schema verification
    table = pq.read_table(path)
    assert table.schema.equals(CANDLE_SCHEMA)
    assert table.num_rows == 3

    # Load back
    loaded = load_bars_parquet("RELIANCE", "5m", tmp_path)
    assert len(loaded) == 3
    for orig, loaded_bar in zip(bars, loaded, strict=True):
        assert loaded_bar.ts == orig.ts
        assert loaded_bar.open == orig.open
        assert loaded_bar.high == orig.high
        assert loaded_bar.low == orig.low
        assert loaded_bar.close == orig.close
        assert loaded_bar.volume == orig.volume
        assert loaded_bar.oi == orig.oi
        assert loaded_bar.open_paise == orig.open_paise
        assert loaded_bar.close_paise == orig.close_paise


def test_load_parquet_date_filtering(tmp_path):
    bars = _sample_bars()
    save_bars_parquet("RELIANCE", "5m", bars, tmp_path)

    # Filter to only the middle bar
    from_ts = datetime(2026, 11, 10, 9, 18, tzinfo=IST)
    to_ts = datetime(2026, 11, 10, 9, 22, tzinfo=IST)
    filtered = load_bars_parquet("RELIANCE", "5m", tmp_path, from_ts=from_ts, to_ts=to_ts)
    assert len(filtered) == 1
    assert filtered[0].ts == bars[1].ts


def test_save_parquet_idempotent_merge(tmp_path):
    bars = _sample_bars()
    save_bars_parquet("TCS", "5m", bars[:2], tmp_path)

    # Now save bars[1] and bars[2] (overlapping on index 1)
    new_batch = [bars[1], bars[2]]
    save_bars_parquet("TCS", "5m", new_batch, tmp_path, merge=True)

    loaded = load_bars_parquet("TCS", "5m", tmp_path)
    # Deduplicated, length is 3
    assert len(loaded) == 3
    assert [b.ts for b in loaded] == [b.ts for b in bars]


def test_manifest_generation_and_integrity_verification(tmp_path):
    bars = _sample_bars()
    save_bars_parquet("RELIANCE", "5m", bars, tmp_path)
    save_bars_parquet("INFY", "1d", bars[:1], tmp_path)

    manifest = build_archive_manifest(tmp_path)
    assert manifest.total_bars == 4
    assert len(manifest.files) == 2
    assert "5m/RELIANCE.parquet" in manifest.files
    assert "1d/INFY.parquet" in manifest.files

    # Loaded manifest
    loaded_manifest = load_archive_manifest(tmp_path)
    assert loaded_manifest is not None
    assert loaded_manifest.total_bars == 4

    # Verify integrity - should pass cleanly
    res = verify_archive_integrity(tmp_path)
    assert res["valid"] is True
    assert res["verified_files"] == 2
    assert len(res["errors"]) == 0


def test_integrity_detects_corrupted_file(tmp_path):
    bars = _sample_bars()
    rel_path = save_bars_parquet("RELIANCE", "5m", bars, tmp_path)
    build_archive_manifest(tmp_path)

    # Corrupt the file by appending garbage bytes
    with open(rel_path, "ab") as f:
        f.write(b"corrupting_checksum_bytes")

    res = verify_archive_integrity(tmp_path)
    assert res["valid"] is False
    assert any("Checksum mismatch" in err for err in res["errors"])


def test_integrity_detects_missing_file(tmp_path):
    bars = _sample_bars()
    rel_path = save_bars_parquet("RELIANCE", "5m", bars, tmp_path)
    build_archive_manifest(tmp_path)

    # Delete file
    rel_path.unlink()

    res = verify_archive_integrity(tmp_path)
    assert res["valid"] is False
    assert any("File missing on disk" in err for err in res["errors"])


def test_integrity_detects_unmanifested_file(tmp_path):
    bars = _sample_bars()
    save_bars_parquet("RELIANCE", "5m", bars, tmp_path)
    build_archive_manifest(tmp_path)

    # Create a new unmanifested parquet file
    save_bars_parquet("HDFCBANK", "5m", bars, tmp_path)

    res = verify_archive_integrity(tmp_path)
    assert res["valid"] is False
    assert any("Unmanifested file found" in err for err in res["errors"])
