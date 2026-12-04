"""WP-70: Tests for burn-in monitoring, weekly review report, API, and CLI."""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.burnin_report import (
    _nearest_rank_p95,
    build_burnin_report,
    format_burnin_markdown,
    format_burnin_telegram,
)
from app.models import (
    AuditLog,
    Base,
    DecisionJournal,
    LLMCall,
    Order,
    Profile,
    SystemState,
    TickRun,
    Trade,
)

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "burnin_review.py"
_SPEC = importlib.util.spec_from_file_location("burnin_review", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
burnin_review = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(burnin_review)


def _ensure_profile(session: Session, profile_id: str = "default") -> None:
    if session.get(Profile, profile_id) is None:
        session.add(Profile(id=profile_id, name="Default Paper", starting_capital_paise=10_000_000))
    if session.get(SystemState, 1) is None:
        session.add(SystemState(id=1, mode="PAPER", halted=False))
    session.commit()


def test_burnin_report_empty_db_is_safe(session: Session) -> None:
    report = build_burnin_report(
        session,
        since=date(2026, 11, 24),
        until=date(2026, 11, 30),
        now_utc=datetime(2026, 11, 30, 11, 0, tzinfo=UTC),
    )
    assert report["overall_status"] == "WARN"
    assert report["operational"]["total_ticks"] == 0
    assert report["operational"]["uptime_pct"] == 0.0
    assert report["trading"]["order_fill_rate_pct"] == 0.0
    assert report["trading"]["fee_drag_pct"] == 0.0
    assert len(report["checks"]) == 5


def test_burnin_report_populated_metrics_and_checks(session: Session) -> None:
    _ensure_profile(session)
    base_utc = datetime(2026, 11, 27, 4, 0, tzinfo=UTC)  # 09:30 IST

    # 10 OK ticks + 1 SKIPPED tick, RSS 110 MB <= 250 MB
    for i in range(10):
        ts = base_utc + timedelta(minutes=i)
        session.add(
            TickRun(
                started_at=ts,
                finished_at=ts + timedelta(seconds=1),
                status="OK",
                latency_ms=400 + i * 50,
                rss_mb=100 + i,
                cold_start=(i == 0),
            )
        )
    session.add(
        TickRun(
            started_at=base_utc + timedelta(hours=8),
            finished_at=base_utc + timedelta(hours=8),
            status="SKIPPED",
        )
    )

    # LLM calls (within daily cap)
    for i in range(3):
        session.add(
            LLMCall(
                id=f"llm_{i}",
                prompt_name="news_score",
                provider="gemini",
                model="gemini-2.0-flash",
                prompt_hash=f"h_{i}",
                status="SUCCESS" if i < 2 else "CACHE_HIT",
                created_at=base_utc + timedelta(minutes=i),
            )
        )

    # 10 closed trades + orders + decisions so execution_sample passes
    for i in range(10):
        pos_id = f"pos_{i}"
        opened = base_utc + timedelta(minutes=10 + i * 5)
        closed = opened + timedelta(minutes=15)
        session.add(
            Order(
                id=f"ord_in_{i}",
                profile_id="default",
                position_id=pos_id,
                symbol="RELIANCE",
                side="BUY",
                order_type="MARKET",
                quantity=10,
                price=Decimal("2500.00"),
                status="FILLED",
                strategy="trend_breakout",
                horizon="INTRADAY",
                mode="PAPER",
                placed_at=opened,
                filled_at=opened,
                filled_price=Decimal("2501.00"),
                slippage_bps=Decimal("4.00"),
                fees_paise=500,
            )
        )
        session.add(
            Order(
                id=f"ord_out_{i}",
                profile_id="default",
                position_id=pos_id,
                symbol="RELIANCE",
                side="SELL",
                order_type="MARKET",
                quantity=10,
                price=Decimal("2525.00"),
                status="FILLED",
                strategy="trend_breakout",
                horizon="INTRADAY",
                mode="PAPER",
                placed_at=closed,
                filled_at=closed,
                filled_price=Decimal("2524.00"),
                slippage_bps=Decimal("3.00"),
                fees_paise=500,
            )
        )
        session.add(
            Trade(
                id=f"trd_{i}",
                profile_id="default",
                position_id=pos_id,
                symbol="RELIANCE",
                side="BUY",
                quantity=10,
                entry_price=Decimal("2501.00"),
                exit_price=Decimal("2524.00"),
                realized_pnl_paise=22000,
                fees_paise=1000,
                r_multiple=Decimal("1.50"),
                strategy="trend_breakout",
                horizon="INTRADAY",
                mode="PAPER",
                exit_reason="TARGET_HIT",
                opened_at=opened,
                closed_at=closed,
            )
        )

    session.add(
        DecisionJournal(
            id="dec_blocked_1",
            ts=base_utc + timedelta(minutes=5),
            symbol="TCS",
            strategy="trend_breakout",
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal("0.42"),
            llm_reasoning="Blocked by RC-03.",
            profile_id="default",
        )
    )
    session.commit()

    report = build_burnin_report(
        session,
        profile_id="default",
        since=date(2026, 11, 24),
        until=date(2026, 11, 30),
        now_utc=datetime(2026, 11, 30, 10, 0, tzinfo=UTC),
    )

    assert report["overall_status"] == "PASS"
    op = report["operational"]
    assert op["ok_ticks"] == 10
    assert op["skipped_ticks"] == 1
    assert op["failed_ticks"] == 0
    assert op["uptime_pct"] == 100.0
    assert op["cold_starts"] == 1
    assert op["rss_mb_max"] == 109
    assert op["latency_ms_max"] == 850

    q = report["quotas"]
    assert q["llm_calls_total"] == 3
    assert q["llm_calls_cache_hits"] == 1
    assert q["llm_max_daily_calls"] == 2

    tr = report["trading"]
    assert tr["order_fill_rate_pct"] == 100.0
    assert tr["avg_entry_slippage_bps"] == 4.0
    assert tr["avg_exit_slippage_bps"] == 3.0
    assert tr["blocked_decisions_count"] == 1
    assert tr["fee_drag_pct"] > 0.0

    md = format_burnin_markdown(report)
    assert "Burn-In Weekly Review" in md
    assert "| `tick_reliability` | **PASS** |" in md

    tg = format_burnin_telegram(report)
    assert len(tg) <= 1500
    assert "Status: PASS" in tg


def test_burnin_checks_trigger_failures_on_rss_uptime_and_llm_cap(session: Session) -> None:
    _ensure_profile(session)
    base_utc = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)

    # 1 OK + 1 FAILED -> 50% uptime (<99% FAIL) and RSS 275 MB (>250 MB FAIL)
    session.add(
        TickRun(
            started_at=base_utc,
            finished_at=base_utc,
            status="OK",
            latency_ms=500,
            rss_mb=275,
        )
    )
    session.add(
        TickRun(
            started_at=base_utc + timedelta(minutes=1),
            finished_at=base_utc + timedelta(minutes=1),
            status="FAILED",
            latency_ms=1200,
            rss_mb=180,
            error="Simulated Neon timeout",
        )
    )
    # 65 LLM calls on one day (exceeds default cap 60 -> FAIL)
    for i in range(65):
        session.add(
            LLMCall(
                id=f"cap_{i}",
                prompt_name="news_score",
                provider="gemini",
                model="gemini-2.0-flash",
                prompt_hash=f"ch_{i}",
                status="SUCCESS",
                created_at=base_utc + timedelta(seconds=i),
            )
        )
    session.add(
        AuditLog(
            ts=base_utc + timedelta(minutes=2),
            actor="telegram:1",
            action="system.halt",
            detail="Drill",
        )
    )
    session.commit()

    report = build_burnin_report(
        session,
        since=date(2026, 11, 28),
        until=date(2026, 11, 28),
        now_utc=datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
    )
    assert report["overall_status"] == "FAIL"
    by_name = {c["name"]: c["status"] for c in report["checks"]}
    assert by_name["tick_reliability"] == "FAIL"
    assert by_name["rss_memory_budget"] == "FAIL"
    assert by_name["llm_daily_cap"] == "FAIL"
    assert by_name["kill_switch_clean"] == "WARN"


def test_burnin_report_endpoint_and_validation(client: TestClient) -> None:
    resp = client.get("/api/v1/burnin/report?days=7")
    assert resp.status_code == 200
    body = resp.json()
    assert body["profile_id"] == "default"
    assert body["days"] == 7
    assert body["overall_status"] in ("PASS", "WARN", "FAIL")
    assert "operational" in body
    assert "quotas" in body
    assert "trading" in body

    bad = client.get("/api/v1/burnin/report?since=2026-11-30&until=2026-11-24")
    assert bad.status_code == 422

    # Unbounded future `since` without `until` must return 422, not 500
    bad_future = client.get("/api/v1/burnin/report?since=2099-01-01")
    assert bad_future.status_code == 422

    # Date span > 90 days must return 422
    bad_wide = client.get("/api/v1/burnin/report?since=2026-01-01&until=2026-12-31")
    assert bad_wide.status_code == 422


def test_burnin_p95_sql_window_and_html_escaping(session: Session) -> None:
    assert _nearest_rank_p95([100 * i for i in range(1, 11)]) == 1000.0

    _ensure_profile(session, "p<1>&test")
    in_win = datetime(2026, 11, 28, 4, 0, tzinfo=UTC)
    out_win = datetime(2026, 10, 1, 4, 0, tzinfo=UTC)
    session.add(TickRun(started_at=in_win, finished_at=in_win, status="OK", latency_ms=250))
    session.add(TickRun(started_at=out_win, finished_at=out_win, status="FAILED", latency_ms=999))
    session.commit()

    report = build_burnin_report(
        session,
        profile_id="p<1>&test",
        since=date(2026, 11, 24),
        until=date(2026, 11, 30),
        now_utc=datetime(2026, 11, 30, 12, 0, tzinfo=UTC),
    )
    assert report["operational"]["total_ticks"] == 1
    assert report["operational"]["failed_ticks"] == 0

    tg = format_burnin_telegram(report)
    assert "<" not in tg and ">" not in tg
    assert "&lt;" in tg and "&amp;" in tg


def test_burnin_review_cli_writes_outputs(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "burnin_cli.db"
    db_url = f"sqlite:///{db_path}"
    eng = create_engine(db_url)
    Base.metadata.create_all(bind=eng)
    sf = sessionmaker(bind=eng, expire_on_commit=False)
    with sf() as s:
        _ensure_profile(s)
        s.add(
            TickRun(
                started_at=datetime(2026, 11, 29, 4, 0, tzinfo=UTC),
                finished_at=datetime(2026, 11, 29, 4, 0, tzinfo=UTC),
                status="OK",
                latency_ms=320,
                rss_mb=95,
            )
        )
        s.commit()

    out_md = tmp_path / "review.md"
    out_json = tmp_path / "review.json"
    burnin_review.main(
        [
            "--since",
            "2026-11-24",
            "--until",
            "2026-11-30",
            "--database-url",
            db_url,
            "--out-md",
            str(out_md),
            "--out-json",
            str(out_json),
        ]
    )
    captured = capsys.readouterr()
    assert "Burn-In Weekly Review" in captured.out
    assert out_md.exists()
    assert out_json.exists()
    parsed = json.loads(out_json.read_text(encoding="utf-8"))
    assert parsed["operational"]["ok_ticks"] == 1
