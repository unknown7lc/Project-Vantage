import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.engine.memory import InMemoryAccountStore, InMemoryBarSource
from app.engine.rss import FirstTick
from app.engine.service import is_halted, load_engine_settings, load_profiles
from app.engine.tick import EngineSettings
from app.market_clock import IST
from app.models import ConfigRegistry, Profile, SystemState, TickRun
from app.paper_store import PostgresAccountStore
from app.settings import Settings, get_settings
from app.tick_api import get_account_store, get_bar_source, get_now
from app.tick_auth import sign

SECRET = "endpoint-test-secret"
MONDAY_10 = datetime(2026, 11, 23, 10, 0, tzinfo=IST)
SUNDAY_10 = datetime(2026, 11, 22, 10, 0, tzinfo=IST)


class ExplodingStore(InMemoryAccountStore):
    def load(self, profile_id):
        raise RuntimeError("store down")


@pytest.fixture
def wired(client):
    store = InMemoryAccountStore()
    overrides = client.app.dependency_overrides
    overrides[get_settings] = lambda: Settings(database_url="sqlite://", tick_hmac_secret=SECRET)
    overrides[get_bar_source] = lambda: InMemoryBarSource()
    overrides[get_account_store] = lambda: store
    overrides[get_now] = lambda: MONDAY_10
    return client, store


def post_tick(client, body=b"{}", secret=SECRET, ts=None):
    ts = int(time.time()) if ts is None else ts
    headers = {"X-Tick-Timestamp": str(ts), "X-Tick-Signature": sign(secret, ts, body)}
    return client.post("/api/v1/tick", content=body, headers=headers)


def run_count(session):
    return session.scalar(select(func.count()).select_from(TickRun))


def test_requires_a_configured_secret(client):
    res = client.post("/api/v1/tick", content=b"{}")
    assert res.status_code == 503
    assert "secret" in res.json()["detail"]


def test_rejects_missing_wrong_or_stale_signatures(wired):
    client, _ = wired
    assert client.post("/api/v1/tick", content=b"{}").status_code == 401
    assert post_tick(client, secret="other").status_code == 401
    assert post_tick(client, ts=int(time.time()) - 600).status_code == 401


def test_outside_the_window_nothing_is_touched(wired, session):
    client, store = wired
    client.app.dependency_overrides[get_now] = lambda: SUNDAY_10
    res = post_tick(client)
    assert res.status_code == 200
    assert res.json()["status"] == "SKIPPED"
    assert res.json()["reason"] == "outside_tick_window"
    assert run_count(session) == 0
    assert store.loads == 0


def test_a_trading_day_tick_runs_the_engine_and_records_the_run(wired, session):
    client, store = wired
    res = post_tick(client)
    assert res.status_code == 200
    assert res.json()["status"] == "OK"
    assert res.json()["profiles"] >= 1
    run = session.scalars(select(TickRun)).one()
    assert run.status == "OK"
    assert run.finished_at is not None
    assert run.latency_ms is not None
    assert "default" in store.states


def test_an_overlapping_tick_is_skipped_and_a_stale_one_is_abandoned(wired, session):
    client, _ = wired
    recent = (MONDAY_10 - timedelta(seconds=10)).astimezone(UTC)
    session.add(TickRun(started_at=recent, status="RUNNING"))
    session.commit()
    res = post_tick(client)
    assert res.json()["status"] == "SKIPPED"
    assert res.json()["reason"] == "overlap"

    stale = (MONDAY_10 - timedelta(minutes=10)).astimezone(UTC)
    session.query(TickRun).delete()
    session.add(TickRun(started_at=stale, status="RUNNING"))
    session.commit()
    assert post_tick(client).json()["status"] == "OK"
    statuses = sorted(r.status for r in session.scalars(select(TickRun)))
    assert statuses == ["FAILED", "OK"]


def test_an_engine_failure_is_recorded_not_raised(wired, session):
    client, _ = wired
    client.app.dependency_overrides[get_account_store] = lambda: ExplodingStore()
    res = post_tick(client)
    assert res.status_code == 200
    assert res.json()["status"] == "FAILED"
    run = session.scalars(select(TickRun)).one()
    assert run.status == "FAILED"
    assert "default" in run.error


def test_engine_settings_come_from_the_config_registry(session):
    assert load_engine_settings(session) == EngineSettings()
    entry = session.get(ConfigRegistry, "intraday.squareoff_time")
    entry.value = "15:05"
    session.commit()
    loaded = load_engine_settings(session)
    assert (loaded.squareoff_time.hour, loaded.squareoff_time.minute) == (15, 5)


def test_only_active_paper_profiles_run(session):
    assert "default" in [p.id for p in load_profiles(session)]
    session.get(Profile, "default").is_active = False
    session.commit()
    assert "default" not in [p.id for p in load_profiles(session)]


def test_halt_flag_and_a_missing_state_row_both_halt(session):
    assert is_halted(session) is False
    session.get(SystemState, 1).halted = True
    session.commit()
    assert is_halted(session) is True
    session.delete(session.get(SystemState, 1))
    session.commit()
    assert is_halted(session) is True




def test_the_run_records_rss_and_cold_start(wired, session, monkeypatch):
    client, _ = wired
    monkeypatch.setattr("app.engine.service.read_rss_mb", lambda: (123, 140))
    monkeypatch.setattr("app.engine.service.FIRST_TICK", FirstTick())
    assert post_tick(client).json()["cold_start"] is True
    assert post_tick(client).json()["cold_start"] is False
    runs = session.scalars(select(TickRun).order_by(TickRun.id)).all()
    assert [r.rss_mb for r in runs] == [123, 123]
    assert [r.cold_start for r in runs] == [True, False]


def test_the_default_account_store_is_the_postgres_store(session_factory, monkeypatch):
    monkeypatch.setattr("app.tick_api.get_sessionmaker", lambda: session_factory)
    store = get_account_store()
    assert isinstance(store, PostgresAccountStore)
    assert store.load("default") is None


def test_tick_endpoint_wires_earnings_calendar_to_strategy(wired, session):
    from app.earnings.store import seed_default_earnings
    from app.tick_api import get_strategy
    seed_default_earnings(session)
    session.commit()

    client, _ = wired
    res = post_tick(client)
    assert res.status_code == 200
    strat = get_strategy(session)
    assert strat is not None
    assert hasattr(strat, "_earnings_calendar")
    assert len(strat._earnings_calendar) >= 1
