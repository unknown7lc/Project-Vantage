"""WP-11: control plane routes (health, system status, config registry, audit log)."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import config_service as cfg
from app.db import get_session
from app.market_clock import (
    IST,
    expected_ticks_so_far,
    ist_midnight,
    now_ist,
    session_phase,
)
from app.models import AuditLog, SystemState, TickRun
from app.schemas import (
    AuditLogEntry,
    ConfigEntry,
    ConfigUpdateRequest,
    ConfigUpdateResponse,
    FreeTierMeters,
    HealthResponse,
    SystemStatusResponse,
)
from app.security import require_admin
from app.settings import Settings, get_settings

router = APIRouter(prefix="/api/v1")

# During market hours, no successful tick for this long means the scheduler is failing.
STALE_TICK_SECONDS = 180


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@router.get("/health", response_model=HealthResponse, tags=["system"])
def get_health(session: Session = Depends(get_session)) -> HealthResponse:
    now = now_ist()
    phase = session_phase(now)
    try:
        session.execute(text("SELECT 1"))
        state = session.get(SystemState, 1)
        last_ok = session.scalar(
            select(func.max(TickRun.finished_at)).where(TickRun.status == "OK")
        )
        db_ok = True
    except SQLAlchemyError:
        state, last_ok, db_ok = None, None, False

    last_ok = _aware(last_ok)
    if state is not None and state.halted:
        overall = "halted"
    elif not db_ok:
        overall = "degraded"
    elif phase in ("open", "closing") and (
        last_ok is None or (now - last_ok).total_seconds() > STALE_TICK_SECONDS
    ):
        overall = "degraded"
    else:
        overall = "ok"

    return HealthResponse(
        status=overall,
        mode=state.mode if state else "PAPER",
        session=phase,
        server_time=now,
        db_connected=db_ok,
        last_tick_time=last_ok.astimezone(IST) if last_ok else None,
    )


@router.get("/system/status", response_model=SystemStatusResponse, tags=["system"])
def get_system_status(
    session: Session = Depends(get_session), settings: Settings = Depends(get_settings)
) -> SystemStatusResponse:
    now = now_ist()
    since = ist_midnight(now).astimezone(UTC)
    ok_today = session.scalar(
        select(func.count()).select_from(TickRun)
        .where(TickRun.started_at >= since, TickRun.status == "OK")
    ) or 0
    last_latency = session.scalar(
        select(TickRun.latency_ms).where(TickRun.status == "OK")
        .order_by(TickRun.started_at.desc()).limit(1)
    )
    return SystemStatusResponse(
        tick_count_today=ok_today,
        missed_ticks_today=max(0, expected_ticks_so_far(now) - ok_today),
        last_tick_latency_ms=last_latency or 0,
        # Usage metering lands with WP-61; limits are already configurable.
        free_tier_meters=FreeTierMeters(
            render_hours_used=0, render_hours_limit=settings.render_hours_limit,
            neon_cu_hours_used=0, neon_cu_hours_limit=settings.neon_cu_hours_limit,
            llm_calls_today=0, llm_calls_limit=settings.llm_calls_limit,
        ),
    )


@router.get("/config/schema", tags=["config"])
def get_config_schema(session: Session = Depends(get_session)) -> dict:
    return cfg.json_schema(cfg.list_entries(session))


@router.get("/config", response_model=list[ConfigEntry], tags=["config"])
def get_config(session: Session = Depends(get_session)) -> list[ConfigEntry]:
    return [ConfigEntry.model_validate(e) for e in cfg.list_entries(session)]


@router.put(
    "/config/{key}",
    response_model=ConfigUpdateResponse,
    tags=["config"],
    responses={202: {"model": ConfigUpdateResponse}, 401: {}, 404: {}, 409: {}, 422: {}},
)
def put_config(
    key: str,
    body: ConfigUpdateRequest,
    response: Response,
    session: Session = Depends(get_session),
    actor: str = Depends(require_admin),
) -> ConfigUpdateResponse:
    try:
        entry, req = cfg.request_update(
            session, key, body.value, body.expected_version, actor, body.reason
        )
    except cfg.ConfigError as exc:
        raise HTTPException(exc.http_status, str(exc)) from exc

    if req is None:
        return ConfigUpdateResponse(status="APPLIED", entry=ConfigEntry.model_validate(entry))
    response.status_code = status.HTTP_202_ACCEPTED
    return ConfigUpdateResponse(
        status="PENDING_CONFIRMATION",
        entry=ConfigEntry.model_validate(entry),
        change_request_id=req.id,
        expires_at=req.expires_at,
    )


@router.get("/audit", response_model=list[AuditLogEntry], tags=["config"])
def get_audit(
    limit: int = Query(100, ge=1, le=500),
    target: str | None = None,
    session: Session = Depends(get_session),
    _: str = Depends(require_admin),
) -> list[AuditLogEntry]:
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if target:
        q = q.where(AuditLog.target == target)
    return [AuditLogEntry.model_validate(r) for r in session.scalars(q)]

