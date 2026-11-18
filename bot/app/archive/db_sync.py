"""WP-24: Database sync bridge between Parquet archive and candles_5m."""

import logging
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.archive.models import HistoricalBar
from app.archive.storage import (
    build_archive_manifest,
    load_bars_parquet,
    save_bars_parquet,
    verify_archive_integrity,
)
from app.candles_store import _recent_trading_days, upsert_candles_5m
from app.market_clock import CLOSE, IST, OPEN
from app.models import Candle5m
from app.paper.fills import Bar
from app.universe import NIFTY50

log = logging.getLogger(__name__)


def import_archive_to_candles_5m(
    session: Session,
    archive_dir: Path | str,
    symbols: Sequence[str] | None = None,
    n_sessions: int = 5,
    today: date | None = None,
    verify_manifest: bool = False,
) -> int:
    """Import recent 5-minute bars from Parquet archive into DB candles_5m table.

    Useful for seeding local or dev database with indicator warm-up bars
    directly from the historical parquet archive without hitting Upstox API.
    """
    if verify_manifest:
        check = verify_archive_integrity(archive_dir)
        if not check["valid"]:
            raise ValueError(f"Archive integrity verification failed: {check['errors']}")

    ref_today = today or datetime.now(IST).date()
    days = _recent_trading_days(ref_today, n_sessions)
    if not days:
        log.warning("No completed trading days found before %s", ref_today)
        return 0

    target_symbols = list(symbols) if symbols else list(NIFTY50.keys())
    earliest = datetime.combine(min(days), OPEN, tzinfo=IST)
    latest = datetime.combine(max(days), CLOSE, tzinfo=IST)
    target_dates = set(days)

    pairs: list[tuple[str, Bar]] = []
    for sym in target_symbols:
        bars = load_bars_parquet(sym, "5m", archive_dir, from_ts=earliest, to_ts=latest)
        for b in bars:
            b_date = b.ts.astimezone(IST).date()
            if b_date in target_dates:
                pairs.append((sym, b.to_bar()))

    if not pairs:
        log.info(
            "No matching 5m bars found in archive for %d symbols across %s..%s",
            len(target_symbols),
            min(days),
            max(days),
        )
        return 0

    count = upsert_candles_5m(session, pairs)
    log.info(
        "Imported %d bars from archive into candles_5m across %d symbols",
        count,
        len(target_symbols),
    )
    return count


def export_candles_5m_to_archive(
    session: Session,
    archive_dir: Path | str,
    symbols: Sequence[str] | None = None,
) -> int:
    """Export candles_5m rows from database into the Parquet archive."""
    target_symbols = list(symbols) if symbols else list(NIFTY50.keys())

    total_exported = 0
    for sym in target_symbols:
        rows = session.scalars(
            select(Candle5m).where(Candle5m.symbol == sym).order_by(Candle5m.ts)
        ).all()
        if not rows:
            continue

        hist_bars: list[HistoricalBar] = []
        for r in rows:
            ts = r.ts if r.ts.tzinfo is not None else r.ts.replace(tzinfo=IST)
            hist_bars.append(
                HistoricalBar(
                    ts=ts,
                    open=r.open,
                    high=r.high,
                    low=r.low,
                    close=r.close,
                    volume=r.volume,
                    oi=0,
                )
            )

        save_bars_parquet(sym, "5m", hist_bars, archive_dir, merge=True)
        total_exported += len(hist_bars)

    if total_exported > 0:
        build_archive_manifest(archive_dir)

    log.info("Exported %d bars from candles_5m to archive at %s", total_exported, archive_dir)
    return total_exported
