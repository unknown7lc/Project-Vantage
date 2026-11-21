"""CLI operational tool for corporate earnings calendar and announcement detection (WP-50).

Usage:
    python scripts/ingest_earnings.py --seed
    python scripts/ingest_earnings.py --detect
    python scripts/ingest_earnings.py --list
"""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.db import get_engine, get_sessionmaker
from app.earnings.detector import EarningsDetector
from app.earnings.store import (
    bulk_upsert_earnings_events,
    load_active_blackouts,
    load_earnings_calendar,
    seed_default_earnings,
)
from app.market_clock import IST
from app.models import NewsItem


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Vantage - Corporate Earnings Calendar & Detection CLI (WP-50)"
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Seed initial corporate earnings calendar for NIFTY 50",
    )
    parser.add_argument(
        "--detect",
        action="store_true",
        help="Scan recent news items and announcements for board meetings and earnings results",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List upcoming earnings calendar and Gate RC-09 active blackouts",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=200,
        help="Max recent news items to scan during detection (default: 200)",
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="Filter by ticker symbol (e.g., RELIANCE)",
    )

    args = parser.parse_args()

    engine = get_engine()
    sessionmaker = get_sessionmaker(engine)

    with sessionmaker() as session:
        now_ist = datetime.now(IST)
        print(f"[*] Running Earnings Engine CLI as of {now_ist.strftime('%Y-%m-%d %H:%M:%S')} IST")

        if args.seed:
            count = seed_default_earnings(session)
            session.commit()
            print(f"[+] Successfully seeded {count} default NIFTY 50 earnings events.")

        if args.detect:
            print(f"[*] Scanning up to {args.limit} recent news announcements...")
            stmt = select(NewsItem).order_by(NewsItem.published_at.desc()).limit(args.limit)
            rows = session.execute(stmt).scalars().all()
            announcements: list[dict[str, Any]] = [
                {
                    "id": r.id,
                    "title": r.title,
                    "summary": r.summary,
                    "published_at": r.published_at,
                    "source": r.source,
                    "primary_ticker": r.primary_ticker,
                }
                for r in rows
            ]
            detector = EarningsDetector(blackout_days=1)
            detected = detector.detect_batch(announcements)
            if detected:
                bulk_upsert_earnings_events(session, detected)
                session.commit()
                print(f"[+] Detected and saved {len(detected)} earnings announcements:")
                for ev in detected:
                    print(
                        f"    - {ev.symbol:12} | {ev.fiscal_quarter:8} | "
                        f"Ann Date: {ev.announcement_date} | Status: {ev.status}"
                    )
            else:
                print("[-] No new corporate earnings announcements detected in scanned news items.")

        if args.list or (not args.seed and not args.detect):
            symbols = [args.symbol.upper()] if args.symbol else None
            events = load_earnings_calendar(
                session=session,
                symbols=symbols,
                as_of=now_ist.date(),
                blackout_days=1,
                include_announced=True,
            )
            blackouts = load_active_blackouts(
                session=session,
                as_of=now_ist.date(),
                blackout_days=1,
            )

            print(f"\n[+] Total Calendar Events: {len(events)}")
            print(f"[!] Active Gate RC-09 Blackouts: {len(blackouts)}")
            if blackouts:
                for b in blackouts:
                    print(
                        f"    [BLACKOUT ACTIVE] {b.symbol:12} | {b.fiscal_quarter:8} | "
                        f"Ann Date: {b.announcement_date} | "
                        f"Window: {b.blackout_start} to {b.blackout_end}"
                    )

            print("\n--- Upcoming & History ---")
            for ev in events:
                tag = f"[{ev.status}]"
                print(
                    f"{tag:18} {ev.symbol:12} | {ev.fiscal_quarter:8} | "
                    f"Date: {ev.announcement_date} | Company: {ev.company_name}"
                )


if __name__ == "__main__":
    main()
