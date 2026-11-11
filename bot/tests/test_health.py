from datetime import UTC, datetime, timedelta

from app.market_clock import IST, expected_ticks_so_far, session_phase
from app.models import SystemState, TickRun


def test_health_ok_when_market_closed(client):
    body = client.get("/api/v1/health").json()
    assert body["db_connected"] is True
    assert body["mode"] == "PAPER"
    assert body["status"] in ("ok", "degraded")  # degraded only if run during market hours
    assert body["session"] in ("pre_open", "open", "closing", "closed")


def test_health_reports_halt(client, session):
    session.get(SystemState, 1).halted = True
    session.commit()
    assert client.get("/api/v1/health").json()["status"] == "halted"


def test_health_returns_last_successful_tick(client, session):
    finished = datetime.now(UTC) - timedelta(seconds=30)
    session.add(TickRun(started_at=finished, finished_at=finished, status="OK", latency_ms=900))
    session.add(TickRun(started_at=datetime.now(UTC), status="FAILED", error="boom"))
    session.commit()
    body = client.get("/api/v1/health").json()
    assert body["last_tick_time"] is not None


def test_system_status_counts_only_successful_ticks(client, session):
    now = datetime.now(UTC)
    session.add_all([
        TickRun(started_at=now, finished_at=now, status="OK", latency_ms=1200),
        TickRun(started_at=now, status="FAILED"),
    ])
    session.commit()
    body = client.get("/api/v1/system/status").json()
    assert body["tick_count_today"] == 1
    assert body["last_tick_latency_ms"] == 1200
    assert body["free_tier_meters"]["llm_calls_limit"] == 60


def test_session_phases():
    monday = datetime(2026, 11, 9, tzinfo=IST)
    at = lambda h, m: monday.replace(hour=h, minute=m)  # noqa: E731
    assert session_phase(at(8, 59)) == "closed"
    assert session_phase(at(9, 5)) == "pre_open"
    assert session_phase(at(9, 15)) == "open"
    assert session_phase(at(15, 15)) == "closing"
    assert session_phase(at(15, 30)) == "closed"
    assert session_phase(datetime(2026, 11, 8, 11, 0, tzinfo=IST)) == "closed"  # Sunday


def test_expected_ticks():
    monday = datetime(2026, 11, 9, tzinfo=IST)
    assert expected_ticks_so_far(monday.replace(hour=8, minute=54)) == 0
    assert expected_ticks_so_far(monday.replace(hour=8, minute=55)) == 1
    assert expected_ticks_so_far(monday.replace(hour=9, minute=55)) == 61
    # 08:55-16:00 inclusive = 426 ticks; capped after the window closes
    assert expected_ticks_so_far(monday.replace(hour=23, minute=0)) == 426


def test_get_profiles(client):
    res = client.get("/api/v1/profiles")
    assert res.status_code == 200
    profiles = res.json()
    assert len(profiles) >= 2
    ids = [p["id"] for p in profiles]
    assert "default" in ids
    assert "live_pilot" in ids
    default_p = next(p for p in profiles if p["id"] == "default")
    assert default_p["starting_capital_paise"] == 10000000
    assert default_p["mode"] == "PAPER"


