"""Point-in-time news archival, Parquet export, sha256 manifest, and retention pruning."""

import hashlib
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import NewsItem

logger = logging.getLogger(__name__)

DEFAULT_NEWS_ARCHIVE_DIR = Path("data/news_archive")

try:
    import pyarrow as pa
    import pyarrow.parquet as pq

    NEWS_ARCHIVE_SCHEMA: Any = pa.schema([
        ("id", pa.string()),
        ("title", pa.string()),
        ("summary", pa.string()),
        ("content", pa.string()),
        ("url", pa.string()),
        ("url_hash", pa.string()),
        ("source", pa.string()),
        ("published_at", pa.timestamp("us", tz="UTC")),
        ("fetched_at", pa.timestamp("us", tz="UTC")),
        ("primary_ticker", pa.string()),
        ("tickers_json", pa.string()),
        ("is_relevant", pa.bool_()),
        ("is_duplicate", pa.bool_()),
        ("duplicate_of_id", pa.string()),
        ("category", pa.string()),
        ("created_at", pa.timestamp("us", tz="UTC")),
    ])
except (ImportError, ModuleNotFoundError):
    pa = None  # type: ignore[assignment]
    pq = None  # type: ignore[assignment]
    NEWS_ARCHIVE_SCHEMA = None


def compute_file_sha256(path: Path | str) -> str:
    """Computes SHA-256 digest of a file in 64KB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def export_news_to_parquet(
    session: Session,
    archive_dir: Path | str = DEFAULT_NEWS_ARCHIVE_DIR,
    since_date: datetime | None = None,
    before_date: datetime | None = None,
    remove_from_db: bool = False,
) -> Path | None:
    """Exports news_items from the database to a Parquet file with manifest update."""
    if pa is None or pq is None or NEWS_ARCHIVE_SCHEMA is None:
        raise ImportError(
            "pyarrow is required for Parquet news archiving. "
            "Install it via `pip install pyarrow` or run in an environment with dev dependencies."
        )
    out_dir = Path(archive_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    query = select(NewsItem).order_by(NewsItem.published_at.asc())
    if since_date is not None:
        if since_date.tzinfo is None:
            since_date = since_date.replace(tzinfo=UTC)
        query = query.where(NewsItem.published_at >= since_date)
    if before_date is not None:
        if before_date.tzinfo is None:
            before_date = before_date.replace(tzinfo=UTC)
        query = query.where(NewsItem.published_at < before_date)

    rows = session.scalars(query).all()
    if not rows:
        logger.info("No news items matching criteria to export.")
        return None

    # Prepare columnar data for PyArrow table
    ids = [r.id for r in rows]
    titles = [r.title for r in rows]
    summaries = [r.summary for r in rows]
    contents = [r.content for r in rows]
    urls = [r.url for r in rows]
    url_hashes = [r.url_hash for r in rows]
    sources = [r.source for r in rows]
    published_ats = [r.published_at for r in rows]
    fetched_ats = [r.fetched_at for r in rows]
    primary_tickers = [r.primary_ticker for r in rows]
    tickers_jsons = [json.dumps(r.tickers or []) for r in rows]
    is_relevants = [r.is_relevant for r in rows]
    is_duplicates = [r.is_duplicate for r in rows]
    duplicate_of_ids = [r.duplicate_of_id for r in rows]
    categories = [r.category for r in rows]
    created_ats = [r.created_at for r in rows]

    table = pa.Table.from_arrays(
        [
            pa.array(ids, pa.string()),
            pa.array(titles, pa.string()),
            pa.array(summaries, pa.string()),
            pa.array(contents, pa.string()),
            pa.array(urls, pa.string()),
            pa.array(url_hashes, pa.string()),
            pa.array(sources, pa.string()),
            pa.array(published_ats, pa.timestamp("us", tz="UTC")),
            pa.array(fetched_ats, pa.timestamp("us", tz="UTC")),
            pa.array(primary_tickers, pa.string()),
            pa.array(tickers_jsons, pa.string()),
            pa.array(is_relevants, pa.bool_()),
            pa.array(is_duplicates, pa.bool_()),
            pa.array(duplicate_of_ids, pa.string()),
            pa.array(categories, pa.string()),
            pa.array(created_ats, pa.timestamp("us", tz="UTC")),
        ],
        schema=NEWS_ARCHIVE_SCHEMA,
    )

    min_ts = rows[0].published_at.strftime("%Y%m%d")
    max_ts = rows[-1].published_at.strftime("%Y%m%d")
    filename = f"news_archive_{min_ts}_{max_ts}_{len(rows)}.parquet"
    out_file = out_dir / filename

    pq.write_table(table, out_file, compression="snappy")
    sha256_hex = compute_file_sha256(out_file)
    file_size = os.path.getsize(out_file)

    # Update manifest
    manifest_file = out_dir / "news_manifest.json"
    manifest: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "files": [],
        "total_records": 0,
    }
    if manifest_file.exists():
        try:
            with open(manifest_file, encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as exc:
            logger.warning("Failed to load existing news manifest: %s", exc)

    # Remove existing entry for same filename if any
    manifest["files"] = [f for f in manifest.get("files", []) if f.get("filename") != filename]
    manifest["files"].append({
        "filename": filename,
        "path": str(out_file),
        "sha256": sha256_hex,
        "records": len(rows),
        "min_published_at": rows[0].published_at.isoformat(),
        "max_published_at": rows[-1].published_at.isoformat(),
        "size_bytes": file_size,
    })
    manifest["total_records"] = sum(f.get("records", 0) for f in manifest["files"])
    manifest["updated_at"] = datetime.now(UTC).isoformat()

    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    logger.info("Successfully exported %d news items to %s", len(rows), out_file)

    if remove_from_db:
        exported_ids = [r.id for r in rows]
        session.execute(delete(NewsItem).where(NewsItem.id.in_(exported_ids)))
        session.commit()
        logger.info("Removed %d exported news items from database.", len(exported_ids))

    return out_file


def load_news_parquet(parquet_path: Path | str) -> list[dict[str, Any]]:
    """Loads archived news items from a Parquet file."""
    if pq is None:
        raise ImportError(
            "pyarrow is required for Parquet news archiving. "
            "Install it via `pip install pyarrow` or run in an environment with dev dependencies."
        )
    path = Path(parquet_path)
    if not path.exists():
        raise FileNotFoundError(f"Parquet file not found: {path}")

    table = pq.read_table(path)
    pydict = table.to_pydict()
    num_rows = len(table)
    records: list[dict[str, Any]] = []

    for i in range(num_rows):
        rec = {col: pydict[col][i] for col in table.column_names}
        if rec.get("tickers_json"):
            try:
                rec["tickers"] = json.loads(rec["tickers_json"])
            except Exception:
                rec["tickers"] = []
        records.append(rec)

    return records


def prune_old_news(session: Session, retention_days: int = 60) -> int:
    """Prunes raw news_items older than retention_days from the database to save storage."""
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    stmt = delete(NewsItem).where(NewsItem.published_at < cutoff)
    result = session.execute(stmt)
    session.commit()
    deleted_count = result.rowcount
    logger.info("Pruned %d news items older than %d days.", deleted_count, retention_days)
    return deleted_count
