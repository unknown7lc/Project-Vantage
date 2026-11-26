"""WP-61: Free-tier quota metering and 70% / 90% alert tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.models import AuditLog, ConfigRegistry, LLMCall, TickRun
from app.quota_meters import (
    QUOTA_ALERT_ACTION,
    check_and_alert_quotas,
    estimate_monthly_compute_meters,
    evaluate_quota_statuses,
    get_effective_llm_limit,
)
from app.settings import Settings


def test_estimate_monthly_compute_meters_empty(session):
    render_h, neon_h = estimate_monthly_compute_meters(
        session, datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
    )
    assert render_h == 0.0
    assert neon_h == 0.0


def test_estimate_monthly_compute_meters_one_hour_window(session):
    base = datetime(2026, 11, 26, 4, 0, tzinfo=UTC)
    # 61 ticks spaced 60s apart = 60 minutes active (1.0h Railway, 0.25 CU-h Neon)
    for i in range(61):
        ts = base + timedelta(minutes=i)
        session.add(TickRun(started_at=ts, finished_at=ts, status="OK", latency_ms=1000))
    # Previous month tick must be ignored
    prev = datetime(2026, 10, 31, 10, 0, tzinfo=UTC)
    session.add(TickRun(started_at=prev, finished_at=prev, status="OK", latency_ms=1000))
    session.commit()

    render_h, neon_h = estimate_monthly_compute_meters(session, base + timedelta(hours=2))
    assert abs(render_h - 1.0003) < 0.005
    assert abs(neon_h - 0.2501) < 0.005


def test_estimate_monthly_compute_meters_idle_gap_distinction(session):
    base = datetime(2026, 11, 26, 4, 0, tzinfo=UTC)
    # 8-minute gap: Railway stays warm (<=10m), Neon autosuspends (>5m)
    session.add(TickRun(started_at=base, finished_at=base, status="OK", latency_ms=1000))
    session.add(
        TickRun(
            started_at=base + timedelta(minutes=8),
            finished_at=base + timedelta(minutes=8),
            status="OK",
            latency_ms=1000,
        )
    )
    session.commit()

    render_h, neon_h = estimate_monthly_compute_meters(session, base + timedelta(minutes=10))
    assert render_h > 0.13  # ~8 min = 0.133h
    assert neon_h < 0.001   # only 2x 1s active = 2s * 0.25 CU / 3600


def test_evaluate_quota_statuses_thresholds():
    statuses = evaluate_quota_statuses(
        render_used=525.0,   # 70.0%
        render_limit=750.0,
        neon_used=90.0,      # 90.0%
        neon_limit=100.0,
        llm_used=41,         # 68.3%
        llm_limit=60,
    )
    by_meter = {s.meter: s for s in statuses}
    assert by_meter["render_hours"].level == "WARNING_70"
    assert by_meter["neon_cu_hours"].level == "CRITICAL_90"
    assert by_meter["llm_calls"].level == "OK"


def test_check_and_alert_quotas_deduplicates_and_retries_on_send_failure(session):
    now = datetime.now(UTC)
    # Seed 42 LLM calls today (42/60 = 70% -> WARNING_70)
    for idx in range(42):
        session.add(
            LLMCall(
                id=f"llm_w_{idx}",
                prompt_name="news_scoring",
                provider="gemini",
                model="gemini-2.0-flash",
                prompt_hash=f"hash_{idx}",
                status="SUCCESS",
                created_at=now,
            )
        )
    session.commit()

    settings = Settings(database_url="sqlite://", llm_calls_limit=60)
    sent: list[str] = []

    # First attempt: Telegram fails -> no AuditLog recorded, retries later
    alerts = check_and_alert_quotas(session, now, settings=settings, send=lambda m: False)
    assert alerts == []
    assert session.query(AuditLog).filter_by(action=QUOTA_ALERT_ACTION).count() == 0

    # Second attempt: Telegram succeeds -> 1 alert sent and recorded
    alerts = check_and_alert_quotas(
        session, now, settings=settings, send=lambda m: (sent.append(m) or True)
    )
    assert len(alerts) == 1
    assert alerts[0].meter == "llm_calls"
    assert alerts[0].level == "WARNING_70"
    assert len(sent) == 1

    # Third attempt same day: deduplicated
    alerts_again = check_and_alert_quotas(
        session, now, settings=settings, send=lambda m: (sent.append(m) or True)
    )
    assert alerts_again == []
    assert len(sent) == 1

    # Cross 90% (54/60): CRITICAL_90 alert fires
    for idx in range(12):
        session.add(
            LLMCall(
                id=f"llm_c_{idx}",
                prompt_name="news_scoring",
                provider="gemini",
                model="gemini-2.0-flash",
                prompt_hash=f"hash_c_{idx}",
                status="SUCCESS",
                created_at=now,
            )
        )
    session.commit()
    alerts_crit = check_and_alert_quotas(
        session, now, settings=settings, send=lambda m: (sent.append(m) or True)
    )
    assert len(alerts_crit) == 1
    assert alerts_crit[0].level == "CRITICAL_90"


def test_get_effective_llm_limit_reads_config_registry(session):
    settings = Settings(database_url="sqlite://", llm_calls_limit=60)
    entry = session.get(ConfigRegistry, "llm.daily_call_cap")
    if entry is not None:
        entry.value = 45
        session.commit()
        assert get_effective_llm_limit(session, settings) == 45


def test_system_status_endpoint_reports_real_compute_meters(client, session):
    now = datetime.now(UTC)
    session.add(TickRun(started_at=now - timedelta(minutes=2), finished_at=now, status="OK",
                        latency_ms=2000))
    session.add(TickRun(started_at=now, finished_at=now, status="OK", latency_ms=2000))
    session.commit()

    body = client.get("/api/v1/system/status").json()
    meters = body["free_tier_meters"]
    assert meters["render_hours_used"] > 0
    assert meters["neon_cu_hours_used"] > 0
    assert meters["render_hours_limit"] == 750
    assert meters["neon_cu_hours_limit"] == 100


def test_estimate_monthly_compute_meters_respects_upper_bound(session):
    ref = datetime(2026, 11, 10, 8, 0, tzinfo=UTC)
    session.add(TickRun(started_at=ref - timedelta(minutes=1), finished_at=ref, status="OK",
                        latency_ms=1000))
    # Future tick in same month after ref must be excluded
    future = ref + timedelta(days=5)
    session.add(TickRun(started_at=future, finished_at=future, status="OK", latency_ms=1000))
    session.commit()

    render_h, neon_h = estimate_monthly_compute_meters(session, ref)
    assert render_h == round(1.0 / 3600.0, 4)
    assert neon_h == round(0.25 / 3600.0, 4)


def test_check_and_alert_quotas_respects_explicit_now_for_llm_calls(session):
    past = datetime(2026, 11, 5, 6, 0, tzinfo=UTC)
    for idx in range(42):
        session.add(
            LLMCall(
                id=f"llm_past_{idx}",
                prompt_name="news_scoring",
                provider="gemini",
                model="gemini-2.0-flash",
                prompt_hash=f"hp_{idx}",
                status="SUCCESS",
                created_at=past,
            )
        )
    session.commit()

    settings = Settings(database_url="sqlite://", llm_calls_limit=60)
    sent: list[str] = []
    alerts = check_and_alert_quotas(
        session,
        past + timedelta(minutes=5),
        settings=settings,
        send=lambda m: (sent.append(m) or True),
    )
    assert len(alerts) == 1
    assert alerts[0].meter == "llm_calls"
    assert alerts[0].level == "WARNING_70"
    row = session.query(AuditLog).filter_by(action=QUOTA_ALERT_ACTION).one()
    assert row.target == "llm_calls:WARNING_70:2026-11-05"
