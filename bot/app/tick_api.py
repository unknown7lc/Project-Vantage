"""WP-12: POST /api/v1/tick, called once a minute by the Cloudflare Worker (HMAC-signed).

Always answers 200 with the real status in the body, so the Worker retries only when the
container has not woken. Without UPSTOX_ANALYTICS_TOKEN the bar source cannot be built and
the endpoint answers 503.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.db import get_session, get_sessionmaker
from app.engine.ports import AccountStore, BarSource, Strategy
from app.engine.service import handle_tick
from app.paper_store import PostgresAccountStore
from app.settings import Settings, get_settings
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


def get_strategy() -> Strategy | None:
    return None  # WP-23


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