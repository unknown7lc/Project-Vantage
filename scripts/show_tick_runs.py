"""One-off: print the last 5 tick_runs rows. Run from bot/ with PYTHONPATH=. and DATABASE_URL."""

from sqlalchemy import select

from app.db import get_sessionmaker
from app.models import TickRun

with get_sessionmaker()() as session:
    for run in session.scalars(select(TickRun).order_by(TickRun.id.desc()).limit(5)):
        print(
            f"id={run.id} {run.status} started={run.started_at:%m-%d %H:%M:%S} "
            f"latency_ms={run.latency_ms} rss_mb={run.rss_mb} cold_start={run.cold_start}"
        )