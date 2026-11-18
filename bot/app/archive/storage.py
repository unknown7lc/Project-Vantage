"""WP-24: Parquet storage, schema definition, atomic writes, and manifest generation."""

import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from app.archive.models import (
    ArchiveInterval,
    ArchiveManifest,
    HistoricalBar,
    ManifestFileEntry,
)
from app.market_clock import IST

log = logging.getLogger(__name__)

# Canonical Parquet schema for historical OHLCV bars.
# Stores both float64 prices and exact integer paise to guarantee zero float drift
# and conform with Project Vantage financial precision standards.
CANDLE_SCHEMA = pa.schema([
    ("symbol", pa.string()),
    ("ts", pa.timestamp("us", tz="UTC")),
    ("open", pa.float64()),
    ("high", pa.float64()),
    ("low", pa.float64()),
    ("close", pa.float64()),
    ("volume", pa.int64()),
    ("oi", pa.int64()),
    ("open_paise", pa.int64()),
    ("high_paise", pa.int64()),
    ("low_paise", pa.int64()),
    ("close_paise", pa.int64()),
])


def compute_file_sha256(path: Path | str) -> str:
    """Compute hex SHA256 digest of a file in 64KB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _normalize_filter_ts(ts: datetime | None) -> datetime | None:
    """Normalize datetime bounds to UTC, treating naive datetimes as IST-aligned."""
    if ts is None:
        return None
    if ts.tzinfo is None:
        return ts.replace(tzinfo=IST).astimezone(UTC)
    return ts.astimezone(UTC)


def _bar_to_row(symbol: str, bar: HistoricalBar) -> dict[str, Any]:
    # Ensure ts is in UTC for Parquet standard storage
    utc_ts = bar.ts.astimezone(UTC)
    return {
        "symbol": symbol,
        "ts": utc_ts,
        "open": float(bar.open),
        "high": float(bar.high),
        "low": float(bar.low),
        "close": float(bar.close),
        "volume": int(bar.volume),
        "oi": int(bar.oi),
        "open_paise": bar.open_paise,
        "high_paise": bar.high_paise,
        "low_paise": bar.low_paise,
        "close_paise": bar.close_paise,
    }


def save_bars_parquet(
    symbol: str,
    interval: str,
    bars: list[HistoricalBar],
    archive_dir: Path | str,
    merge: bool = True,
) -> Path:
    """Save bars to {archive_dir}/{interval}/{symbol}.parquet atomically.

    If merge=True and the file already exists, merges new bars with existing bars,
    deduplicating by ts (newest bar wins) and sorting chronologically.
    """
    canon_intv = ArchiveInterval.canonical(interval)
    root = Path(archive_dir)
    target_dir = root / canon_intv
    _ensure_dir(target_dir)

    target_path = target_dir / f"{symbol}.parquet"

    final_bars: dict[datetime, HistoricalBar] = {}
    if merge and target_path.exists():
        existing_bars = load_bars_parquet(symbol, canon_intv, archive_dir)
        for b in existing_bars:
            final_bars[b.ts] = b

    for b in bars:
        final_bars[b.ts] = b

    sorted_bars = [final_bars[ts] for ts in sorted(final_bars.keys())]
    if not sorted_bars:
        log.warning("No bars to write for %s %s", symbol, canon_intv)
        return target_path

    # Build columnar arrays
    symbols = [symbol] * len(sorted_bars)
    timestamps = [b.ts.astimezone(UTC) for b in sorted_bars]
    opens = [float(b.open) for b in sorted_bars]
    highs = [float(b.high) for b in sorted_bars]
    lows = [float(b.low) for b in sorted_bars]
    closes = [float(b.close) for b in sorted_bars]
    volumes = [int(b.volume) for b in sorted_bars]
    ois = [int(b.oi) for b in sorted_bars]
    open_paise = [b.open_paise for b in sorted_bars]
    high_paise = [b.high_paise for b in sorted_bars]
    low_paise = [b.low_paise for b in sorted_bars]
    close_paise = [b.close_paise for b in sorted_bars]

    table = pa.Table.from_arrays(
        [
            pa.array(symbols, type=pa.string()),
            pa.array(timestamps, type=pa.timestamp("us", tz="UTC")),
            pa.array(opens, type=pa.float64()),
            pa.array(highs, type=pa.float64()),
            pa.array(lows, type=pa.float64()),
            pa.array(closes, type=pa.float64()),
            pa.array(volumes, type=pa.int64()),
            pa.array(ois, type=pa.int64()),
            pa.array(open_paise, type=pa.int64()),
            pa.array(high_paise, type=pa.int64()),
            pa.array(low_paise, type=pa.int64()),
            pa.array(close_paise, type=pa.int64()),
        ],
        schema=CANDLE_SCHEMA,
    )

    tmp_path = target_dir / f"{symbol}.parquet.tmp"
    try:
        pq.write_table(table, tmp_path, compression="snappy")
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    log.info(
        "Saved %d bars to %s (size %d bytes)",
        len(sorted_bars),
        target_path,
        target_path.stat().st_size,
    )
    return target_path


def load_bars_parquet(
    symbol: str,
    interval: str,
    archive_dir: Path | str,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
) -> list[HistoricalBar]:
    """Load historical bars from {archive_dir}/{interval}/{symbol}.parquet."""
    canon_intv = ArchiveInterval.canonical(interval)
    target_path = Path(archive_dir) / canon_intv / f"{symbol}.parquet"
    if not target_path.exists():
        return []

    table = pq.read_table(target_path)
    bars: list[HistoricalBar] = []

    # Filter bounds in UTC if provided (normalizing naive timestamps to IST first)
    utc_from = _normalize_filter_ts(from_ts)
    utc_to = _normalize_filter_ts(to_ts)

    # Read columns via python lists for significantly faster iteration
    ts_list = table["ts"].to_pylist()
    open_list = table["open"].to_pylist()
    high_list = table["high"].to_pylist()
    low_list = table["low"].to_pylist()
    close_list = table["close"].to_pylist()
    vol_list = table["volume"].to_pylist()
    has_col = table.column_names
    oi_list = table["oi"].to_pylist() if "oi" in has_col else None
    open_paise_list = table["open_paise"].to_pylist() if "open_paise" in has_col else None
    high_paise_list = table["high_paise"].to_pylist() if "high_paise" in has_col else None
    low_paise_list = table["low_paise"].to_pylist() if "low_paise" in has_col else None
    close_paise_list = table["close_paise"].to_pylist() if "close_paise" in has_col else None

    paise_divisor = Decimal(100)
    cent_unit = Decimal("0.01")
    num_rows = table.num_rows

    for i in range(num_rows):
        py_ts = ts_list[i]
        if py_ts.tzinfo is None:
            py_ts = py_ts.replace(tzinfo=UTC)

        if utc_from is not None and py_ts < utc_from:
            continue
        if utc_to is not None and py_ts > utc_to:
            continue

        # If paise is present in file, reconstruct Decimal from paise with 2-decimal alignment
        if open_paise_list is not None and open_paise_list[i] is not None:
            o_dec = (Decimal(open_paise_list[i]) / paise_divisor).quantize(cent_unit)
            h_dec = (Decimal(high_paise_list[i]) / paise_divisor).quantize(cent_unit)
            l_dec = (Decimal(low_paise_list[i]) / paise_divisor).quantize(cent_unit)
            c_dec = (Decimal(close_paise_list[i]) / paise_divisor).quantize(cent_unit)
        else:
            o_dec = Decimal(f"{open_list[i]:.2f}")
            h_dec = Decimal(f"{high_list[i]:.2f}")
            l_dec = Decimal(f"{low_list[i]:.2f}")
            c_dec = Decimal(f"{close_list[i]:.2f}")

        vol = int(vol_list[i] or 0)
        oi = int(oi_list[i] or 0) if oi_list is not None else 0

        # Preserve IST timezone convention for trading bars
        ist_ts = py_ts.astimezone(IST)
        bars.append(
            HistoricalBar(
                ts=ist_ts,
                open=o_dec,
                high=h_dec,
                low=l_dec,
                close=c_dec,
                volume=vol,
                oi=oi,
            )
        )

    return bars


def build_archive_manifest(
    archive_dir: Path | str,
    universe: list[str] | None = None,
) -> ArchiveManifest:
    """Scan archive directory and build or update manifest.json."""
    root = Path(archive_dir)
    _ensure_dir(root)

    files_dict: dict[str, ManifestFileEntry] = {}
    found_symbols: set[str] = set()
    found_intervals: set[str] = set()
    total_bars = 0
    total_bytes = 0

    for path in sorted(root.glob("*/*.parquet")):
        if path.name.endswith(".tmp"):
            continue
        interval = path.parent.name
        symbol = path.stem
        found_symbols.add(symbol)
        found_intervals.add(interval)

        file_size = path.stat().st_size
        if file_size == 0:
            log.warning("Skipping 0-byte parquet file: %s", path)
            continue

        try:
            sha256 = compute_file_sha256(path)
            table = pq.read_table(path)
            bar_count = table.num_rows
            total_bars += bar_count
            total_bytes += file_size
        except Exception as exc:
            log.error("Failed to read parquet file %s for manifest: %s", path, exc)
            continue

        from_ts_str = ""
        to_ts_str = ""
        if bar_count > 0:
            ts_col = table["ts"]
            first_ts = ts_col[0].as_py()
            last_ts = ts_col[bar_count - 1].as_py()
            from_ts_str = first_ts.isoformat() if hasattr(first_ts, "isoformat") else str(first_ts)
            to_ts_str = last_ts.isoformat() if hasattr(last_ts, "isoformat") else str(last_ts)

        rel_path = path.relative_to(root).as_posix()
        files_dict[rel_path] = ManifestFileEntry(
            symbol=symbol,
            interval=interval,
            file_path=rel_path,
            from_ts=from_ts_str,
            to_ts=to_ts_str,
            bar_count=bar_count,
            file_size_bytes=file_size,
            sha256=sha256,
        )

    now_iso = datetime.now(UTC).isoformat()
    univ = sorted(universe) if universe else sorted(found_symbols)
    manifest = ArchiveManifest(
        archive_version="1.0",
        generated_at=now_iso,
        universe=univ,
        intervals=sorted(found_intervals),
        files=files_dict,
        total_bars=total_bars,
        total_size_bytes=total_bytes,
    )

    manifest_path = root / "manifest.json"
    tmp_path = root / "manifest.json.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(manifest.to_dict(), f, indent=2)
    os.replace(tmp_path, manifest_path)

    log.info(
        "Manifest written to %s: %d files, %d total bars, %d total bytes",
        manifest_path,
        len(files_dict),
        total_bars,
        total_bytes,
    )
    return manifest


def load_archive_manifest(archive_dir: Path | str) -> ArchiveManifest | None:
    """Load manifest.json from archive directory, or return None if missing."""
    manifest_path = Path(archive_dir) / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        with open(manifest_path, encoding="utf-8") as f:
            data = json.load(f)
        return ArchiveManifest.from_dict(data)
    except Exception as exc:
        log.error("Failed to load manifest at %s: %s", manifest_path, exc)
        return None


def verify_archive_integrity(archive_dir: Path | str) -> dict[str, Any]:
    """Verify archive integrity against manifest.json.

    Validates:
    1. manifest.json exists.
    2. Every file in manifest exists on disk.
    3. File sha256 checksums match manifest.
    4. Row count matches manifest.
    5. Parquet timestamps are non-decreasing.
    6. Identifies unmanifested parquet files on disk.
    """
    root = Path(archive_dir)
    manifest = load_archive_manifest(root)
    errors: list[str] = []

    if manifest is None:
        return {
            "valid": False,
            "errors": [f"manifest.json not found in {root}"],
            "total_files": 0,
            "total_bars": 0,
            "manifest_files": 0,
        }

    verified_files = 0
    total_bars = 0

    # 1. Verify manifest entries
    for rel_path, entry in manifest.files.items():
        file_path = root / rel_path
        if not file_path.exists():
            errors.append(f"File missing on disk: {rel_path}")
            continue

        actual_sha = compute_file_sha256(file_path)
        if actual_sha != entry.sha256:
            errors.append(
                f"Checksum mismatch on {rel_path}: manifest={entry.sha256} actual={actual_sha}"
            )

        try:
            table = pq.read_table(file_path)
            if table.num_rows != entry.bar_count:
                errors.append(
                    f"Row count mismatch on {rel_path}: "
                    f"manifest={entry.bar_count} actual={table.num_rows}"
                )
            total_bars += table.num_rows

            # Check timestamp ordering (must be strictly monotonically increasing)
            if table.num_rows > 1:
                ts_col = table["ts"]
                prev_ts = ts_col[0].as_py()
                for i in range(1, table.num_rows):
                    curr_ts = ts_col[i].as_py()
                    if curr_ts <= prev_ts:
                        errors.append(
                            f"Non-monotonic timestamp in {rel_path} at row {i}: "
                            f"{prev_ts} >= {curr_ts}"
                        )
                        break
                    prev_ts = curr_ts
            verified_files += 1
        except Exception as exc:
            errors.append(f"Failed reading parquet table {rel_path}: {exc}")

    # 2. Check for unmanifested parquet files
    disk_files = {
        p.relative_to(root).as_posix()
        for p in root.glob("*/*.parquet")
        if not p.name.endswith(".tmp")
    }
    manifest_files = set(manifest.files.keys())
    unmanifested = disk_files - manifest_files
    for extra in unmanifested:
        errors.append(f"Unmanifested file found on disk: {extra}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "verified_files": verified_files,
        "manifest_files": len(manifest.files),
        "total_bars": total_bars,
    }
