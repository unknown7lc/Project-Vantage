"""One-off: first real run of claim_tick's Postgres advisory-lock branch against Neon dev.

Run from bot/ with DATABASE_URL set (never printed) and PYTHONPATH=. so `app` imports.
Writes only tick_runs rows dated 2030-01-01 and deletes them again at the end.
"""

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic

from sqlalchemy import delete, select, text

from app.db import get_engine, get_sessionmaker
from app.engine.service import LEASE, claim_tick
from app.models import TickRun

BASE = datetime(2030, 1, 1, 4, 0, tzinfo=UTC)
DAY_END = BASE + timedelta(days=1)


def main() -> int:
    engine = get_engine()
    print("dialect:", engine.dialect.name)
    if engine.dialect.name != "postgresql":
        print("FAIL: DATABASE_URL is not a postgresql URL")
        return 1

    began = monotonic()
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    print(f"first connection: {int((monotonic() - began) * 1000)} ms")

    factory = get_sessionmaker()
    in_test_day = (TickRun.started_at >= BASE, TickRun.started_at < DAY_END)

    with factory() as s:
        if s.scalar(select(TickRun.id).where(TickRun.status == "RUNNING").limit(1)):
            print("ABORT: tick_runs already has a RUNNING row; not touching it")
            return 1
        s.execute(delete(TickRun).where(*in_test_day))
        s.commit()

    ok = True
    try:
        barrier = threading.Barrier(2)

        def claim(now: datetime) -> tuple[bool, int]:
            with factory() as session:
                barrier.wait()
                t = monotonic()
                run = claim_tick(session, now)
                return run is not None, int((monotonic() - t) * 1000)

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(claim, [BASE, BASE + timedelta(seconds=1)]))
        print("simultaneous claims (claimed, ms):", results)
        ok &= sorted(r[0] for r in results) == [False, True]

        with factory() as s:
            for row in s.scalars(
                select(TickRun).where(TickRun.status == "RUNNING", *in_test_day)
            ):
                row.status, row.finished_at = "OK", row.started_at
            s.commit()

            t = monotonic()
            run = claim_tick(s, BASE + timedelta(minutes=1))
            print(f"claim after completion: {run is not None} ({int((monotonic() - t) * 1000)} ms)")
            ok &= run is not None

            stale_now = BASE + timedelta(minutes=1) + LEASE + timedelta(seconds=10)
            run = claim_tick(s, stale_now)
            print("claim after a stale lease:", run is not None)
            ok &= run is not None

            statuses = sorted(s.scalars(select(TickRun.status).where(*in_test_day)))
            print("final statuses:", statuses)
            ok &= statuses == ["FAILED", "OK", "RUNNING", "SKIPPED"]
    finally:
        with factory() as s:
            s.execute(delete(TickRun).where(*in_test_day))
            s.commit()
        print("test rows deleted")

    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())