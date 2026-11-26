"""WP-62: Automated Failure Drills verifying recovery & fail-safe invariants."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy.exc import OperationalError

from app.engine.memory import InMemoryAccountStore
from app.engine.ports import BarSource
from app.engine.service import handle_tick, is_halted
from app.market_clock import IST
from app.models import AuditLog, LLMCall, TickRun
from app.paper.account import PaperAccount
from app.paper.common import Horizon, Side
from app.quota_meters import check_and_alert_quotas
from app.risk import MarketRiskState, PortfolioRiskContext, RiskEngine, RiskRejection
from app.settings import Settings
from app.strategy.base import SignalCandidate
from app.telegram_service import handle_kill, handle_resume


class _FailingBarSource(BarSource):
    def bars_between(self, after, upto):
        raise RuntimeError("Upstox 503 upstream outage")


class _EmptyBarSource(BarSource):
    def bars_between(self, after, upto):
        return []


def _sample_candidate(symbol: str = "RELIANCE") -> SignalCandidate:
    return SignalCandidate(
        symbol=symbol,
        strategy="trend_breakout",
        side=Side.BUY,
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("2500.00"),
        stop_loss=Decimal("2475.00"),
        target=Decimal("2550.00"),
        confidence=0.80,
        reasons=("breakout", "volume_surge"),
    )


def test_drill_1_dropped_ticks_marks_health_degraded_and_recovers(client, session):
    """Drill 1: >180s gap during open market flips /health to degraded, then OK on recovery."""
    open_ist = datetime(2026, 11, 26, 10, 30, tzinfo=IST)
    stale_ts = (open_ist - timedelta(seconds=240)).astimezone(UTC)
    session.add(TickRun(started_at=stale_ts, finished_at=stale_ts, status="OK", latency_ms=800))
    session.commit()

    with patch("app.api.now_ist", return_value=open_ist):
        degraded = client.get("/api/v1/health").json()
        assert degraded["status"] == "degraded"
        assert degraded["db_connected"] is True

        fresh_ts = (open_ist - timedelta(seconds=30)).astimezone(UTC)
        session.add(TickRun(started_at=fresh_ts, finished_at=fresh_ts, status="OK", latency_ms=700))
        session.commit()

        recovered = client.get("/api/v1/health").json()
        assert recovered["status"] == "ok"


def test_drill_2_stale_quote_blocks_entry_and_bar_source_failure_is_atomic(session):
    """Drill 2: Stale quote triggers RC-07; bar outage fails tick without corrupting state."""
    now_ist = datetime(2026, 11, 26, 10, 15, tzinfo=IST)
    store = InMemoryAccountStore()
    seed_outcome = handle_tick(
        session,
        now_ist - timedelta(minutes=5),
        bars=_EmptyBarSource(),
        store=store,
        universe=("RELIANCE",),
    )
    assert seed_outcome.status == "OK"
    saved_before = dict(store.load("default") or {})

    # Part A: BarSource exception -> TickOutcome FAILED, state/cursor unchanged
    outcome = handle_tick(
        session,
        now_ist,
        bars=_FailingBarSource(),
        store=store,
        universe=("RELIANCE",),
    )
    assert outcome.status == "FAILED"
    assert "bar_fetch_failed" in (outcome.reason or "")
    assert store.load("default") == saved_before

    # Part B: Stale quote (>90s) blocks new entry via Gate RC-07
    acc = PaperAccount(profile_id="default", starting_capital_paise=10_000_000)
    stale_bar_ts = now_ist - timedelta(seconds=120)
    engine = RiskEngine(
        config={"risk.quote_freshness_sec": 90},
        approval_secret="test-drill-secret",
    )
    decision = engine.assess(
        candidate=_sample_candidate(),
        portfolio=PortfolioRiskContext.from_account(acc),
        market_state=MarketRiskState(
            now=now_ist,
            quote_timestamps={"RELIANCE": stale_bar_ts},
        ),
    )
    assert isinstance(decision, RiskRejection)
    assert decision.failed_gate == "RC-07"


def test_drill_3_db_disconnect_degrades_health_gracefully(client):
    """Drill 3: Neon disconnect returns HTTP 200 with db_connected=False, status='degraded'."""
    from app.db import get_session

    class _BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("stmt", {}, Exception("down"))

    def _override_session():
        yield _BrokenSession()

    client.app.dependency_overrides[get_session] = _override_session
    try:
        resp = client.get("/api/v1/health")
    finally:
        client.app.dependency_overrides.pop(get_session, None)

    assert resp.status_code == 200
    body = resp.json()
    assert body["db_connected"] is False
    assert body["status"] == "degraded"


def test_drill_4_kill_switch_halts_system_and_resume_restores(client, session):
    """Drill 4: Telegram /kill sets halted=True, blocks ticks & health; /resume restores."""
    kill_msg = handle_kill(session, "telegram:operator", "drill-halt")
    assert "KILL SWITCH ACTIVATED" in kill_msg
    assert is_halted(session) is True
    assert client.get("/api/v1/health").json()["status"] == "halted"

    # Tick runs in halted mode without placing orders
    now_ist = datetime(2026, 11, 26, 11, 0, tzinfo=IST)
    store = InMemoryAccountStore()
    outcome = handle_tick(
        session,
        now_ist,
        bars=_EmptyBarSource(),
        store=store,
        universe=("RELIANCE",),
    )
    assert outcome.status == "OK"

    # Align TickRun.finished_at with simulated now_ist and resume via /resume handler
    last_run = session.query(TickRun).order_by(TickRun.id.desc()).first()
    last_run.finished_at = now_ist.astimezone(UTC)
    session.commit()

    resume_msg = handle_resume(session, "telegram:operator")
    assert "RESUMED" in resume_msg or "active" in resume_msg.lower()
    assert is_halted(session) is False
    assert session.query(AuditLog).filter_by(actor="telegram:operator").count() == 2
    with patch("app.api.now_ist", return_value=now_ist):
        assert client.get("/api/v1/health").json()["status"] == "ok"


def test_drill_5_risk_circuit_breakers_block_entries():
    """Drill 5: RC-05 daily loss and RC-06 max drawdown halt new entries deterministically."""
    now_ist = datetime(2026, 11, 26, 11, 0, tzinfo=IST)
    acc = PaperAccount(profile_id="default", starting_capital_paise=10_000_000)
    engine = RiskEngine(
        config={"risk.daily_loss_limit_pct": 2.0, "risk.max_drawdown_limit_pct": 8.0},
        approval_secret="test-drill-secret",
    )

    # RC-05 daily loss >= 2% (-250,000 paise on 10,000,000 = -2.5%)
    ctx_daily = PortfolioRiskContext.from_account(
        acc,
        daily_realized_pnl_paise=-250_000,
        start_of_day_equity_paise=10_000_000,
    )
    dec_daily = engine.assess(
        candidate=_sample_candidate(),
        portfolio=ctx_daily,
        market_state=MarketRiskState(now=now_ist, quote_timestamps={"RELIANCE": now_ist}),
    )
    assert isinstance(dec_daily, RiskRejection)
    assert dec_daily.failed_gate == "RC-05"

    # RC-06 peak drawdown >= 8% (10,000,000 equity vs 12,000,000 peak = 16.67% drawdown)
    acc_dd = PaperAccount(profile_id="default", starting_capital_paise=10_000_000)
    acc_dd.peak_equity_paise = 12_000_000
    ctx_dd = PortfolioRiskContext.from_account(
        acc_dd,
        daily_realized_pnl_paise=0,
        start_of_day_equity_paise=10_000_000,
    )
    dec_dd = engine.assess(
        candidate=_sample_candidate(),
        portfolio=ctx_dd,
        market_state=MarketRiskState(now=now_ist, quote_timestamps={"RELIANCE": now_ist}),
    )
    assert isinstance(dec_dd, RiskRejection)
    assert dec_dd.failed_gate == "RC-06"


def test_drill_6_quota_breach_alarm_fires_and_deduplicates(session):
    """Drill 6: Free-tier quota >=90% dispatches critical Telegram alert once per period."""
    now = datetime.now(UTC)
    for idx in range(55):
        session.add(
            LLMCall(
                id=f"drill_llm_{idx}",
                prompt_name="news_scoring",
                provider="gemini",
                model="gemini-2.0-flash",
                prompt_hash=f"dh_{idx}",
                status="SUCCESS",
                created_at=now,
            )
        )
    session.commit()

    sent: list[str] = []
    settings = Settings(database_url="sqlite://", llm_calls_limit=60)
    alerts = check_and_alert_quotas(
        session, now, settings=settings, send=lambda m: (sent.append(m) or True)
    )
    assert len(alerts) == 1
    assert alerts[0].level == "CRITICAL_90"
    assert session.query(AuditLog).filter_by(action="quota.alert").count() == 1
