"""One-off: a real end-to-end tick against Neon dev with the real Upstox bar source.

Run from bot/ with PYTHONPATH=. and DATABASE_URL, UPSTOX_ANALYTICS_TOKEN set (never printed).
Runs two ticks back to back, prints each outcome and the rows they left behind.
"""

import os
import sys
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.db import get_engine, get_sessionmaker
from app.engine.service import handle_tick
from app.models import PaperAccountState, TickRun
from app.paper_store import PostgresAccountStore
from app.universe import NIFTY50
from app.upstox_bars import UpstoxBarSource


def main() -> int:
    if get_engine().dialect.name != "postgresql":
        print("ABORT: DATABASE_URL is not a postgresql URL")
        return 1
    factory = get_sessionmaker()
    bars = UpstoxBarSource(os.environ["UPSTOX_ANALYTICS_TOKEN"], NIFTY50)
    store = PostgresAccountStore(factory)

    ok = True
    for n in (1, 2):
        now = datetime.now(UTC)
        with factory() as session:
            outcome = handle_tick(session, now, bars=bars, store=store, strategy=None)
        print(f"tick {n} at {now:%H:%M:%S} UTC: {outcome}")
        ok &= outcome.status == "OK"

    with factory() as session:
        runs = session.scalars(select(TickRun).order_by(TickRun.id.desc()).limit(2)).all()
        for run in runs:
            print(
                f"tick_runs id={run.id} status={run.status} rss_mb={run.rss_mb} "
                f"cold_start={run.cold_start} latency_ms={run.latency_ms}"
            )
        count = session.scalar(select(func.count()).select_from(PaperAccountState))
        print("paper_account_state rows:", count)

    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())