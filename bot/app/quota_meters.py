"""WP-61: Free-tier quota metering and 70% / 90% threshold alerting.

Estimates monthly bot host compute hours (Railway/Render) and Neon Postgres CU-hours
from `tick_runs` in the current UTC billing month, combines them with daily LLM call
usage, and dispatches deduplicated Telegram alerts when usage crosses 70% or 90%.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.llm import get_calls_today
from app.market_clock import IST, ist_midnight
from app.models import AuditLog, ConfigRegistry, LLMCall, TickRun
from app.settings import Settings, get_settings
from app.telegram_client import send_telegram_message

log = logging.getLogger(__name__)

RAILWAY_IDLE_SLEEP_SEC = 600.0  # Railway serverless sleeps after ~6-10 min idle
NEON_IDLE_SLEEP_SEC = 300.0     # Neon free tier autosuspends after 5 min idle
NEON_COMPUTE_CU = 0.25          # Neon free tier compute size (0.25 CU)

WARNING_THRESHOLD = 0.70
CRITICAL_THRESHOLD = 0.90
QUOTA_ALERT_ACTION = "quota.alert"


@dataclass(frozen=True, slots=True)
class QuotaStatus:
    meter: str
    used: float
    limit: float
    pct: float
    level: str  # "OK" | "WARNING_70" | "CRITICAL_90"


@dataclass(frozen=True, slots=True)
class QuotaAlert:
    meter: str
    level: str
    pct: float
    message: str


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _compute_active_seconds(
    runs: list[tuple[datetime, int | None]],
    idle_cap_sec: float,
) -> float:
    """Sum active container/DB seconds across ordered (started_at, latency_ms) pairs."""
    if not runs:
        return 0.0
    total = 0.0
    for idx, (started_at, latency_ms) in enumerate(runs):
        dur_sec = max((latency_ms or 1000) / 1000.0, 1.0)
        if idx + 1 < len(runs):
            next_started = runs[idx + 1][0]
            gap = (next_started - started_at).total_seconds()
            if 0.0 <= gap <= idle_cap_sec:
                total += max(gap, dur_sec)
            else:
                total += dur_sec
        else:
            total += dur_sec
    return total


def estimate_monthly_compute_meters(
    session: Session,
    now_utc: datetime | None = None,
) -> tuple[float, float]:
    """Return (render_hours_used, neon_cu_hours_used) for the current UTC billing month."""
    ref = _as_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    month_start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    rows = session.execute(
        select(TickRun.started_at, TickRun.latency_ms)
        .where(TickRun.started_at >= month_start, TickRun.started_at <= ref)
        .order_by(TickRun.started_at.asc())
    ).all()

    runs = [(_as_utc(ts), latency) for ts, latency in rows if ts is not None]
    bot_active_sec = _compute_active_seconds(runs, RAILWAY_IDLE_SLEEP_SEC)
    neon_active_sec = _compute_active_seconds(runs, NEON_IDLE_SLEEP_SEC)

    render_hours = round(bot_active_sec / 3600.0, 4)
    neon_cu_hours = round((neon_active_sec * NEON_COMPUTE_CU) / 3600.0, 4)
    return render_hours, neon_cu_hours


def get_effective_llm_limit(session: Session, settings: Settings) -> int:
    """Resolve daily LLM call cap from config_registry if set, else settings."""
    entry = session.get(ConfigRegistry, "llm.daily_call_cap")
    if entry is not None and isinstance(entry.value, int | float) and not isinstance(
        entry.value, bool
    ):
        val = int(entry.value)
        if val > 0:
            return val
    return settings.llm_calls_limit


def _classify_level(used: float, limit: float) -> tuple[float, str]:
    if limit <= 0:
        return 0.0, "OK"
    ratio = used / limit
    pct = round(ratio * 100.0, 1)
    if ratio >= CRITICAL_THRESHOLD:
        return pct, "CRITICAL_90"
    if ratio >= WARNING_THRESHOLD:
        return pct, "WARNING_70"
    return pct, "OK"


def evaluate_quota_statuses(
    *,
    render_used: float,
    render_limit: float,
    neon_used: float,
    neon_limit: float,
    llm_used: int,
    llm_limit: int,
) -> list[QuotaStatus]:
    """Evaluate all 3 free-tier meters against 70% and 90% thresholds."""
    specs = [
        ("render_hours", float(render_used), float(render_limit)),
        ("neon_cu_hours", float(neon_used), float(neon_limit)),
        ("llm_calls", float(llm_used), float(llm_limit)),
    ]
    out: list[QuotaStatus] = []
    for meter, used, limit in specs:
        pct, level = _classify_level(used, limit)
        out.append(QuotaStatus(meter=meter, used=used, limit=limit, pct=pct, level=level))
    return out


def _format_alert_message(status: QuotaStatus) -> str:
    tag = "CRITICAL (>=90%)" if status.level == "CRITICAL_90" else "WARNING (>=70%)"
    return (
        f"Free-tier quota {tag}: {status.meter} at {status.pct:.1f}% "
        f"({status.used}/{status.limit})."
    )


def check_and_alert_quotas(
    session: Session,
    now: datetime | None = None,
    *,
    settings: Settings | None = None,
    send: Callable[[str], bool] = send_telegram_message,
) -> list[QuotaAlert]:
    """Check free-tier meters and send deduplicated Telegram alerts at 70% / 90%."""
    cfg = settings or get_settings()
    ref_utc = _as_utc(now) if now is not None else datetime.now(UTC)
    ref_ist = ref_utc.astimezone(IST)

    render_used, neon_used = estimate_monthly_compute_meters(session, ref_utc)
    if now is None:
        llm_used = get_calls_today(session)
    else:
        since_utc = ist_midnight(ref_ist).astimezone(UTC)
        llm_used = (
            session.scalar(
                select(func.count(LLMCall.id)).where(
                    LLMCall.created_at >= since_utc,
                    LLMCall.created_at <= ref_utc,
                    LLMCall.status.in_(["SUCCESS", "FAILED"]),
                )
            )
            or 0
        )
    llm_limit = get_effective_llm_limit(session, cfg)

    statuses = evaluate_quota_statuses(
        render_used=render_used,
        render_limit=cfg.render_hours_limit,
        neon_used=neon_used,
        neon_limit=cfg.neon_cu_hours_limit,
        llm_used=llm_used,
        llm_limit=llm_limit,
    )

    alerts: list[QuotaAlert] = []
    for st in statuses:
        if st.level == "OK":
            continue
        period_key = (
            ref_ist.date().isoformat()
            if st.meter == "llm_calls"
            else ref_utc.strftime("%Y-%m")
        )
        target = f"{st.meter}:{st.level}:{period_key}"
        already_sent = session.scalar(
            select(AuditLog.id)
            .where(AuditLog.action == QUOTA_ALERT_ACTION, AuditLog.target == target)
            .limit(1)
        )
        if already_sent is not None:
            continue

        msg = _format_alert_message(st)
        if send(msg):
            session.add(
                AuditLog(
                    actor="system",
                    action=QUOTA_ALERT_ACTION,
                    target=target,
                    detail=msg,
                )
            )
            session.commit()
            alerts.append(QuotaAlert(meter=st.meter, level=st.level, pct=st.pct, message=msg))
    return alerts
