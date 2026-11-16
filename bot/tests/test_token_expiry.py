from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app import token_expiry
from app.engine.memory import InMemoryAccountStore, InMemoryBarSource
from app.engine.service import _warn_token_expiry, handle_tick
from app.market_clock import IST
from app.models import AuditLog
from app.settings import Settings
from app.token_expiry import (
    ACTION,
    build_message,
    check_token_expiry,
    parse_expiry,
    warning_level,
)

EXPIRY = date(2027, 11, 4)
NOW = datetime(2027, 10, 5, 4, 0, tzinfo=UTC)  # 09:30 IST, 30 days before EXPIRY
MONDAY_10 = datetime(2026, 11, 23, 10, 0, tzinfo=IST)


@pytest.fixture(autouse=True)
def fresh_day_gate(monkeypatch):
    monkeypatch.setattr(token_expiry, "_checked_on", None)


class Outbox:
    """A fake Telegram sender."""

    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.messages: list[str] = []

    def __call__(self, text: str) -> bool:
        self.messages.append(text)
        return self.ok


def settings(expiry: str | None = "2027-11-04") -> Settings:
    return Settings(database_url="sqlite://", upstox_token_expiry=expiry)


def rows(session):
    stmt = select(AuditLog).where(AuditLog.action == ACTION).order_by(AuditLog.id)
    return session.scalars(stmt).all()


def test_parse_expiry_accepts_a_date_and_ignores_junk():
    assert parse_expiry("2027-11-04") == EXPIRY
    assert parse_expiry(" 2027-11-04 ") == EXPIRY
    assert parse_expiry(None) is None
    assert parse_expiry("") is None
    assert parse_expiry("next november") is None


@pytest.mark.parametrize(
    ("days_left", "level"),
    [(31, None), (30, 30), (15, 30), (14, 14), (8, 14), (7, 7), (4, 7), (3, 3), (2, 2),
     (1, 1), (0, 0), (-5, 0)],
)
def test_warning_level_is_the_lowest_level_reached(days_left, level):
    assert warning_level(days_left) == level


def test_message_wording_for_each_stage():
    assert "expires in 30 days (2027-11-04)" in build_message(30, EXPIRY)
    assert "expires tomorrow" in build_message(1, EXPIRY)
    assert "expires today" in build_message(0, EXPIRY)
    assert "expired 3 day(s) ago" in build_message(-3, EXPIRY)
    assert "UPSTOX_ANALYTICS_TOKEN" in build_message(30, EXPIRY)


def test_first_warning_goes_out_30_days_before(session):
    out = Outbox()
    sent = check_token_expiry(session, NOW, settings=settings(), send=out)
    assert sent is not None
    assert out.messages == [sent]
    (row,) = rows(session)
    assert row.target == "2027-11-04:T-30"
    assert row.actor == "system"


def test_no_warning_while_more_than_30_days_remain(session):
    out = Outbox()
    early = NOW - timedelta(days=1)
    assert check_token_expiry(session, early, settings=settings(), send=out) is None
    assert out.messages == []
    assert rows(session) == []


def test_no_expiry_configured_or_a_bad_value_does_nothing(session):
    out = Outbox()
    assert check_token_expiry(session, NOW, settings=settings(None), send=out) is None
    token_expiry._checked_on = None
    assert check_token_expiry(session, NOW, settings=settings("soon"), send=out) is None
    assert out.messages == []
    assert rows(session) == []


def test_the_check_runs_once_per_day_per_process(session):
    out = Outbox(ok=False)  # a failed send is not retried until the next day
    check_token_expiry(session, NOW, settings=settings(), send=out)
    check_token_expiry(session, NOW + timedelta(hours=2), settings=settings(), send=out)
    assert len(out.messages) == 1


def test_a_restart_does_not_repeat_a_warning_already_sent(session):
    out = Outbox()
    check_token_expiry(session, NOW, settings=settings(), send=out)
    token_expiry._checked_on = None  # a new process the same day, or the next day
    again = check_token_expiry(session, NOW, settings=settings(), send=out)
    assert again is None
    assert len(out.messages) == 1
    assert len(rows(session)) == 1


def test_each_level_is_sent_once_as_the_days_pass(session):
    out = Outbox()
    for days_before in (30, 29, 14, 13, 7, 3, 2, 1, 0, -1):
        token_expiry._checked_on = None
        now = datetime.combine(EXPIRY - timedelta(days=days_before), datetime.min.time(),
                               tzinfo=IST).replace(hour=10)
        check_token_expiry(session, now, settings=settings(), send=out)
    assert [r.target for r in rows(session)] == [
        "2027-11-04:T-30", "2027-11-04:T-14", "2027-11-04:T-7", "2027-11-04:T-3",
        "2027-11-04:T-2", "2027-11-04:T-1", "2027-11-04:T-0",
    ]
    assert len(out.messages) == 7


def test_a_missed_stretch_sends_only_the_current_level(session):
    out = Outbox()
    now = datetime(2027, 10, 28, 4, 0, tzinfo=UTC)  # 7 days left, nothing sent before
    check_token_expiry(session, now, settings=settings(), send=out)
    assert [r.target for r in rows(session)] == ["2027-11-04:T-7"]


def test_a_new_token_with_a_new_date_rearms_the_warnings(session):
    out = Outbox()
    check_token_expiry(session, NOW, settings=settings("2027-11-04"), send=out)
    token_expiry._checked_on = None
    later = NOW + timedelta(days=1)  # 30 days before the new date
    sent = check_token_expiry(session, later, settings=settings("2027-11-05"), send=out)
    assert sent is not None
    assert [r.target for r in rows(session)] == ["2027-11-04:T-30", "2027-11-05:T-30"]


def test_an_undelivered_warning_is_not_recorded_and_retries_next_day(session):
    down = Outbox(ok=False)
    assert check_token_expiry(session, NOW, settings=settings(), send=down) is None
    assert rows(session) == []
    up = Outbox()
    next_day = NOW + timedelta(days=1)  # 29 days left: still level 30
    assert check_token_expiry(session, next_day, settings=settings(), send=up) is not None
    assert [r.target for r in rows(session)] == ["2027-11-04:T-30"]


def test_the_day_is_the_ist_day_not_the_utc_day(session):
    out = Outbox()
    # 2027-10-04 19:00 UTC is already 2027-10-05 00:30 IST: 30 days left.
    now = datetime(2027, 10, 4, 19, 0, tzinfo=UTC)
    assert check_token_expiry(session, now, settings=settings(), send=out) is not None


def test_a_failing_check_never_fails_the_tick(session, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("telegram exploded")

    monkeypatch.setattr("app.engine.service.check_token_expiry", boom)
    _warn_token_expiry(session, NOW)  # must not raise
    outcome = handle_tick(
        session, MONDAY_10, bars=InMemoryBarSource(), store=InMemoryAccountStore()
    )
    assert outcome.status == "OK"


def test_the_tick_runs_the_expiry_check_after_the_run(session, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "app.engine.service.check_token_expiry", lambda s, now: calls.append(now)
    )
    handle_tick(session, MONDAY_10, bars=InMemoryBarSource(), store=InMemoryAccountStore())
    assert calls == [MONDAY_10]
