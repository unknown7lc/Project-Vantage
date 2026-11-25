"""WP-12: POST /api/v1/tick, called once a minute by the Cloudflare Worker (HMAC-signed).

Always answers 200 with the real status in the body, so the Worker retries only when the
container has not woken. Without UPSTOX_ANALYTICS_TOKEN the bar source cannot be built and
the endpoint answers 503.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.candles_store import load_warmup_bars
from app.db import get_session, get_sessionmaker
from app.earnings.store import (
    load_recent_earnings_signals,
    load_risk_earnings_calendar,
)
from app.engine.ports import AccountStore, BarSource, Strategy
from app.engine.service import handle_tick
from app.market_clock import IST
from app.models import ConfigRegistry
from app.news.loader import load_recent_news_scores
from app.paper_store import PostgresAccountStore
from app.settings import Settings, get_settings
from app.strategy.engine import VantageStrategyV1
from app.tick_auth import verify
from app.universe import NIFTY50
from app.upstox_bars import UpstoxBarSource

router = APIRouter(prefix="/api/v1")


class TickResponse(BaseModel):
    status: str
    reason: str | None = None
    latency_ms: int
    profiles: int
    bars_processed: int
    cold_start: bool


def get_now() -> datetime:
    return datetime.now(UTC)


def get_bar_source(settings: Settings = Depends(get_settings)) -> BarSource:
    if not settings.upstox_analytics_token:
        raise HTTPException(status_code=503, detail="Upstox token not configured")
    return UpstoxBarSource(settings.upstox_analytics_token, NIFTY50)


def get_account_store() -> AccountStore:
    # save() runs its own transaction, independent of the TickRun row on the request session.
    return PostgresAccountStore(get_sessionmaker())


_strategy_instance: VantageStrategyV1 | None = None


def get_strategy(
    session: Session = Depends(get_session),
    now: datetime = Depends(get_now),
) -> Strategy | None:
    global _strategy_instance
    cfg_rows = session.execute(
        select(ConfigRegistry.key, ConfigRegistry.value).where(
            ConfigRegistry.key.like("strategy.%")
            | ConfigRegistry.key.like("risk.%")
            | ConfigRegistry.key.like("swing.%")
            | ConfigRegistry.key.like("universe.%")
        )
    ).all()
    config_map = {k: v for k, v in cfg_rows}

    news_lookback = int(config_map.get("strategy.fusion.news_lookback_hours", 48))
    recent_news = load_recent_news_scores(
        session, symbols=NIFTY50, lookback_hours=max(48, news_lookback)
    )

    blackout_days = int(config_map.get("universe.earnings_blackout_days", 1))
    ref_now = now if isinstance(now, datetime) else get_now()
    as_of_date = ref_now.astimezone(IST).date()
    earnings_cal = load_risk_earnings_calendar(
        session, symbols=NIFTY50, as_of=as_of_date, blackout_days=blackout_days
    )

    drift_window = int(config_map.get("strategy.earnings_drift.window_days", 5))
    post_blackout_days = int(config_map.get("universe.post_earnings_negative_blackout_days", 1))
    min_pat_growth = float(config_map.get("strategy.earnings_drift.min_pat_growth_pct", 10.0))
    min_surprise = float(config_map.get("strategy.earnings_drift.min_surprise_score", 0.25))
    earnings_signals = load_recent_earnings_signals(
        session,
        symbols=NIFTY50,
        as_of=as_of_date,
        drift_window_days=drift_window,
        lookback_days=max(drift_window, post_blackout_days),
        min_pat_growth_pct=min_pat_growth,
        min_surprise_score=min_surprise,
    )

    if _strategy_instance is None:
        warmup = load_warmup_bars(session, NIFTY50, ref_now.astimezone(UTC).date(), n_sessions=3)
        _strategy_instance = VantageStrategyV1(config=config_map, warmup_bars=warmup)
    else:
        _strategy_instance.config = config_map
    _strategy_instance.update_news(recent_news)
    _strategy_instance.update_earnings_calendar(earnings_cal)
    _strategy_instance.update_earnings_signals(earnings_signals)
    return _strategy_instance


async def require_tick_signature(
    request: Request, settings: Settings = Depends(get_settings)
) -> None:
    if not settings.tick_hmac_secret:
        raise HTTPException(status_code=503, detail="tick secret not configured")
    body = await request.body()
    if not verify(
        settings.tick_hmac_secret,
        request.headers.get("X-Tick-Timestamp"),
        request.headers.get("X-Tick-Signature"),
        body,
    ):
        raise HTTPException(status_code=401, detail="invalid tick signature")


@router.post("/tick", response_model=TickResponse, tags=["engine"])
async def post_tick(
    _: None = Depends(require_tick_signature),
    now: datetime = Depends(get_now),
    session: Session = Depends(get_session),
    bars: BarSource = Depends(get_bar_source),
    store: AccountStore = Depends(get_account_store),
    strategy: Strategy | None = Depends(get_strategy),
) -> TickResponse:
    outcome = await run_in_threadpool(
        handle_tick,
        session,
        now,
        bars=bars,
        store=store,
        strategy=strategy,
        universe=frozenset(NIFTY50),
    )
    return TickResponse(
        status=outcome.status,
        reason=outcome.reason,
        latency_ms=outcome.latency_ms,
        profiles=outcome.profiles,
        bars_processed=outcome.bars_processed,
        cold_start=outcome.cold_start,
    )