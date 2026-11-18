"""WP-12: the database side of a tick (lease claim, config, profiles, halt state, TickRun).

The engine itself (app.engine.tick) is pure; this module wires it to the tables.
"""

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from time import monotonic

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.candles_store import persist_session_bars
from app.engine.ports import AccountStore, BarSource, ProfileSpec, Strategy
from app.engine.rss import FIRST_TICK, format_tick_log, over_budget, read_rss_mb
from app.engine.tick import EngineSettings, TickResult, run_tick
from app.market_clock import CLOSE, IST, in_tick_window, ist_midnight
from app.models import ConfigRegistry, Profile, SystemState, TickRun
from app.token_expiry import check_token_expiry

log = logging.getLogger(__name__)

TICK_LOCK_KEY = 7_201_126  # arbitrary constant for pg_advisory_xact_lock
LEASE = timedelta(seconds=90)  # a RUNNING tick older than this is treated as abandoned
CONFIG_KEYS = {
    "squareoff_time": "intraday.squareoff_time",
    "slippage_bps": "execution.slippage_model_bps",
    "decision_timeframe": "strategy.decision_timeframe",
}


@dataclass(frozen=True, slots=True)
class TickOutcome:
    status: str  # OK | SKIPPED | FAILED
    reason: str | None = None
    latency_ms: int = 0
    profiles: int = 0
    bars_processed: int = 0
    cold_start: bool = False


def load_engine_settings(session: Session) -> EngineSettings:
    rows = session.execute(
        select(ConfigRegistry.key, ConfigRegistry.value).where(
            ConfigRegistry.key.in_(list(CONFIG_KEYS.values()))
        )
    ).all()
    values = {key: value for key, value in rows}
    return EngineSettings.from_config(
        **{name: values.get(key) for name, key in CONFIG_KEYS.items()}
    )


def load_profiles(session: Session) -> list[ProfileSpec]:
    """Active PAPER profiles only; a LIVE profile never runs through the paper engine."""
    rows = session.scalars(
        select(Profile)
        .where(Profile.is_active.is_(True), Profile.mode == "PAPER")
        .order_by(Profile.id)
    )
    return [ProfileSpec(p.id, p.starting_capital_paise) for p in rows]


def is_halted(session: Session) -> bool:
    """True when the kill switch is on. A missing state row counts as halted (fail safe)."""
    state = session.get(SystemState, 1)
    if state is None:
        log.warning("system_state row is missing; treating the bot as halted")
        return True
    return bool(state.halted)


def claim_tick(session: Session, now_utc: datetime) -> TickRun | None:
    """Open a RUNNING TickRun, or record an 'overlap' SKIPPED row and return None.

    The advisory lock only serialises this short claim; it is released at commit, which is
    why the lease is a RUNNING row rather than the lock itself (pooled Neon connections).
    """
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": TICK_LOCK_KEY})
    session.execute(
        update(TickRun)
        .where(TickRun.status == "RUNNING", TickRun.started_at <= now_utc - LEASE)
        .values(status="FAILED", finished_at=now_utc, error="abandoned: no completion")
    )
    if session.scalar(select(TickRun.id).where(TickRun.status == "RUNNING").limit(1)):
        session.add(TickRun(started_at=now_utc, finished_at=now_utc, status="SKIPPED",
                            latency_ms=0, error="overlap"))
        session.commit()
        return None
    run = TickRun(started_at=now_utc, status="RUNNING")
    session.add(run)
    session.commit()
    return run


def _error_text(result: TickResult) -> str | None:
    parts = [result.reason] if result.reason else []
    parts.extend(f"{pid}: {msg}" for pid, msg in result.errors.items())
    return "; ".join(parts)[:1000] or None


def _warn_token_expiry(session: Session, now: datetime) -> None:
    """WP-20: Telegram warning before the Upstox token expires; never allowed to fail a tick."""
    try:
        check_token_expiry(session, now)
    except Exception:
        log.exception("token expiry check failed")
        session.rollback()


# Module-level flag: set to the IST date once we have persisted bars for that day,
# so we do not repeat the aggregation on every tick after 15:30.
_persisted_date: date | None = None


def _persist_after_close(
    session: Session, now: datetime, bars: BarSource
) -> None:
    """D-035: aggregate today's 1-minute bars into 5-minute and upsert into candles_5m.

    Called once per IST day on the first tick at or after 15:30. Wrapped so it can never
    fail a tick.
    """
    global _persisted_date
    local = now.astimezone(IST)
    if local.time() < CLOSE:
        return
    if _persisted_date == local.date():
        return  # already persisted today

    try:
        floor = ist_midnight(now)
        fetched = bars.bars_between(floor, now)
        count = persist_session_bars(session, fetched)
        session.commit()
        _persisted_date = local.date()
        log.info("D-035: persisted %d 5-minute candles for %s", count, local.date())
    except Exception:
        log.exception("D-035: after-close candle persistence failed (non-fatal)")
        session.rollback()


def handle_tick(
    session: Session,
    now: datetime,
    *,
    bars: BarSource,
    store: AccountStore,
    strategy: Strategy | None = None,
    universe: Collection[str] | None = None,
) -> TickOutcome:
    if not in_tick_window(now):
        return TickOutcome("SKIPPED", "outside_tick_window")  # no database access at all
    began = monotonic()
    run = claim_tick(session, now.astimezone(UTC))
    if run is None:
        return TickOutcome("SKIPPED", "overlap")
    run_id, cold = run.id, FIRST_TICK.check()

    status, error, profiles, bars_processed = "FAILED", None, 0, 0
    try:
        result = run_tick(
            now,
            profiles=load_profiles(session),
            settings=load_engine_settings(session),
            halted=is_halted(session),
            bars=bars,
            store=store,
            strategy=strategy,
            universe=universe,
        )
        status, error = result.status, _error_text(result)
        profiles = len(result.profiles)
        bars_processed = sum(p.bars_processed for p in result.profiles)
    except Exception as exc:
        log.exception("tick crashed")
        session.rollback()
        error = f"crash: {exc}"[:1000]

    latency_ms = int((monotonic() - began) * 1000)
    rss_mb, peak_mb = read_rss_mb()
    row = session.get(TickRun, run_id)
    if row is not None:
        row.status, row.finished_at, row.latency_ms = status, datetime.now(UTC), latency_ms
        row.error = error
        row.rss_mb, row.cold_start = rss_mb, cold
    session.commit()

    log.info(format_tick_log(status, latency_ms, profiles, rss_mb, peak_mb, cold))
    if over_budget(rss_mb):
        log.warning("RSS %s MB is over the 250 MB budget (D-019)", rss_mb)
    _persist_after_close(session, now, bars)
    _warn_token_expiry(session, now)
    return TickOutcome(status, error, latency_ms, profiles, bars_processed, cold)