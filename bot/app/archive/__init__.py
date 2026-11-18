"""WP-24: Historical backfill and backtest data archive module."""

from app.archive.client import UpstoxHistoricalClient, date_chunks
from app.archive.db_sync import export_candles_5m_to_archive, import_archive_to_candles_5m
from app.archive.models import (
    ArchiveInterval,
    ArchiveManifest,
    HistoricalBar,
    ManifestFileEntry,
)
from app.archive.pipeline import DEFAULT_ARCHIVE_DIR, HistoricalArchivePipeline
from app.archive.storage import (
    CANDLE_SCHEMA,
    build_archive_manifest,
    compute_file_sha256,
    load_archive_manifest,
    load_bars_parquet,
    save_bars_parquet,
    verify_archive_integrity,
)

__all__ = [
    "CANDLE_SCHEMA",
    "DEFAULT_ARCHIVE_DIR",
    "ArchiveInterval",
    "ArchiveManifest",
    "HistoricalArchivePipeline",
    "HistoricalBar",
    "ManifestFileEntry",
    "UpstoxHistoricalClient",
    "build_archive_manifest",
    "compute_file_sha256",
    "date_chunks",
    "export_candles_5m_to_archive",
    "import_archive_to_candles_5m",
    "load_archive_manifest",
    "load_bars_parquet",
    "save_bars_parquet",
    "verify_archive_integrity",
]
