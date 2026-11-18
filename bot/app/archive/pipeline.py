"""WP-24: Historical archive pipeline orchestrator."""

import logging
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from app.archive.client import UpstoxHistoricalClient, date_chunks
from app.archive.models import ArchiveInterval, ArchiveManifest
from app.archive.storage import (
    build_archive_manifest,
    load_archive_manifest,
    save_bars_parquet,
    verify_archive_integrity,
)
from app.market_clock import IST
from app.universe import NIFTY50

log = logging.getLogger(__name__)

DEFAULT_ARCHIVE_DIR = "data/archive"


class HistoricalArchivePipeline:
    """Orchestrates pulling historical data from Upstox and saving to Parquet with a manifest."""

    def __init__(
        self,
        client: UpstoxHistoricalClient | None = None,
        archive_dir: Path | str = DEFAULT_ARCHIVE_DIR,
    ) -> None:
        self.client = client
        self.archive_dir = Path(archive_dir)

    def plan_backfill(
        self,
        symbols: list[str] | None,
        intervals: list[str],
        from_date: date,
        to_date: date,
        universe: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Compute execution plan (chunks, request counts) without making network calls."""
        univ = universe or NIFTY50
        target_symbols = symbols or list(univ.keys())
        canon_intervals = [ArchiveInterval.canonical(i) for i in intervals]

        today = datetime.now(IST).date()
        effective_to = min(to_date, today - timedelta(days=1)) if to_date >= today else to_date

        if from_date > to_date:
            raise ValueError(f"from_date ({from_date}) cannot be after to_date ({to_date})")

        no_completed_days = from_date > effective_to
        plan: dict[str, Any] = {
            "from_date": from_date.strftime("%Y-%m-%d"),
            "to_date": effective_to.strftime("%Y-%m-%d"),
            "symbols_count": len(target_symbols),
            "symbols": sorted(target_symbols),
            "intervals": canon_intervals,
            "requests_by_interval": {},
            "total_estimated_requests": 0,
            "has_completed_days": not no_completed_days,
        }

        if no_completed_days:
            log.warning(
                "Requested window [%s..%s] has no completed trading days before today (%s)",
                from_date,
                to_date,
                today,
            )
            for intv in canon_intervals:
                max_chunk = ArchiveInterval.max_chunk_days(intv)
                plan["requests_by_interval"][intv] = {
                    "chunks_per_symbol": 0,
                    "chunk_size_days": max_chunk,
                    "total_requests": 0,
                }
            return plan

        total_requests = 0
        for intv in canon_intervals:
            max_chunk = ArchiveInterval.max_chunk_days(intv)
            chunks = date_chunks(from_date, effective_to, max_chunk)
            reqs_per_symbol = len(chunks)
            total_intv_reqs = reqs_per_symbol * len(target_symbols)
            total_requests += total_intv_reqs
            plan["requests_by_interval"][intv] = {
                "chunks_per_symbol": reqs_per_symbol,
                "chunk_size_days": max_chunk,
                "total_requests": total_intv_reqs,
            }

        plan["total_estimated_requests"] = total_requests
        return plan

    def run_backfill(
        self,
        symbols: list[str] | None = None,
        intervals: list[str] = ["1d", "5m"],  # noqa: B006
        from_date: date | None = None,
        to_date: date | None = None,
        years: int | float | None = 2,
        dry_run: bool = False,
        merge: bool = True,
        universe: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Run historical backfill for requested symbols and intervals."""
        univ = universe or NIFTY50
        target_symbols = symbols or list(univ.keys())

        # Determine date range
        today = datetime.now(IST).date()
        yesterday = today - timedelta(days=1)
        user_to = (
            to_date
            if to_date is not None
            else (from_date if (from_date is not None and from_date > yesterday) else yesterday)
        )
        effective_to = min(user_to, yesterday) if user_to >= today else user_to

        if from_date is not None:
            effective_from = from_date
        elif years is not None:
            effective_from = effective_to - timedelta(days=int(years * 365.25))
        else:
            effective_from = yesterday - timedelta(days=730)

        plan = self.plan_backfill(target_symbols, intervals, effective_from, user_to, univ)

        if dry_run:
            log.info("Dry-run requested. Planned execution: %s", plan)
            return {
                "dry_run": True,
                "plan": plan,
                "success_count": 0,
                "failure_count": 0,
                "total_bars": 0,
            }

        if plan.get("has_completed_days") is False or effective_from > effective_to:
            msg = (
                f"No completed trading days in range [{effective_from}..{effective_to}] "
                f"before today ({today})"
            )
            log.warning(msg)
            return {
                "dry_run": False,
                "plan": plan,
                "success_count": 0,
                "failure_count": 0,
                "total_bars": 0,
                "saved_files": [],
                "errors": [msg],
                "elapsed_s": 0.0,
            }

        if self.client is None:
            raise RuntimeError("UpstoxHistoricalClient is required for active backfill")

        t0 = time.time()
        canon_intervals = plan["intervals"]
        success_count = 0
        failure_count = 0
        total_bars = 0
        saved_files: list[str] = []
        errors: list[str] = []

        total_tasks = len(target_symbols) * len(canon_intervals)
        current_task = 0

        for sym in target_symbols:
            key = univ.get(sym)
            if not key:
                msg = f"Symbol {sym} not found in universe mapping"
                log.error(msg)
                errors.append(msg)
                failure_count += len(canon_intervals)
                continue

            for intv in canon_intervals:
                current_task += 1
                log.info(
                    "[%d/%d] Backfilling %s %s [%s..%s]...",
                    current_task,
                    total_tasks,
                    sym,
                    intv,
                    effective_from,
                    effective_to,
                )
                try:
                    bars = self.client.fetch_symbol_history(
                        sym,
                        key,
                        intv,
                        effective_from,
                        effective_to,
                    )
                    path = save_bars_parquet(sym, intv, bars, self.archive_dir, merge=merge)
                    if path.exists():
                        saved_files.append(str(path))
                    total_bars += len(bars)
                    success_count += 1
                except Exception as exc:
                    err_msg = f"Failed {sym} {intv}: {exc}"
                    log.error(err_msg)
                    errors.append(err_msg)
                    failure_count += 1

        # Update manifest
        manifest = build_archive_manifest(self.archive_dir, universe=list(univ.keys()))

        elapsed = time.time() - t0
        log.info(
            "Backfill finished in %.1fs: %d succeeded, %d failed, %d bars total",
            elapsed,
            success_count,
            failure_count,
            total_bars,
        )

        return {
            "dry_run": False,
            "success_count": success_count,
            "failure_count": failure_count,
            "total_bars": total_bars,
            "saved_files": saved_files,
            "errors": errors,
            "elapsed_s": round(elapsed, 2),
            "manifest": manifest.to_dict(),
        }

    def verify_integrity(self) -> dict[str, Any]:
        """Verify the integrity of the archive."""
        return verify_archive_integrity(self.archive_dir)

    def get_manifest(self) -> ArchiveManifest | None:
        """Get the current archive manifest."""
        return load_archive_manifest(self.archive_dir)
