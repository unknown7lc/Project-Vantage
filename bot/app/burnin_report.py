"""WP-70: Read-only burn-in monitoring & weekly review analytics (zero DB migrations).

Aggregates operational reliability (`tick_runs`, `system_state`, `audit_log`),
free-tier & AI guardrails (`llm_calls`, Railway/Neon compute meters), and
execution/PnL quality (`trades`, `orders`, `decision_journal`, `candles_5m`)
over a configurable IST date window.
"""

from __future__ import annotations

import html
import math
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.market_clock import IST
from app.models import AuditLog, LLMCall, SystemState, TickRun
from app.quota_meters import (
    QUOTA_ALERT_ACTION,
    estimate_monthly_compute_meters,
    get_effective_llm_limit,
)
from app.settings import get_settings
from app.trade_dataset import (
    build_decisions_dataset,
    build_orders_dataset,
    build_trades_dataset,
    summarize_trades,
)

RSS_BUDGET_MB = 250


def _aware_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _in_ist_window(dt: datetime, since: date, until: date) -> bool:
    d = _aware_utc(dt).astimezone(IST).date()
    return since <= d <= until


def _nearest_rank_p95(values: list[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return float(ordered[idx])


def _mean_or_none(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _fmt_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    return f"{sign}INR {abs(paise) / 100:,.2f}"


def build_burnin_report(
    session: Session,
    *,
    profile_id: str = "default",
    since: date | None = None,
    until: date | None = None,
    days: int = 7,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build a read-only burn-in monitoring and weekly review report."""
    ref_utc = _aware_utc(now_utc) if now_utc is not None else datetime.now(UTC)
    ref_ist = ref_utc.astimezone(IST)

    eff_until = until or ref_ist.date()
    eff_since = since or (eff_until - timedelta(days=max(1, days) - 1))
    if eff_since > eff_until:
        raise ValueError(f"since ({eff_since}) cannot be after until ({eff_until})")
    window_days = (eff_until - eff_since).days + 1
    query_start_utc = datetime.combine(eff_since, time(0, 0), tzinfo=IST).astimezone(
        UTC
    ) - timedelta(hours=6)
    query_end_utc = datetime.combine(
        eff_until + timedelta(days=1), time(0, 0), tzinfo=IST
    ).astimezone(UTC) + timedelta(hours=6)

    # 1. Operational telemetry (TickRun + SystemState)
    tick_rows = session.scalars(
        select(TickRun)
        .where(TickRun.started_at >= query_start_utc, TickRun.started_at < query_end_utc)
        .order_by(TickRun.started_at.asc())
    ).all()
    window_ticks = [
        t
        for t in tick_rows
        if t.started_at and _in_ist_window(t.started_at, eff_since, eff_until)
    ]

    ok_ticks = sum(1 for t in window_ticks if t.status == "OK")
    skipped_ticks = sum(1 for t in window_ticks if t.status == "SKIPPED")
    failed_ticks = sum(1 for t in window_ticks if t.status == "FAILED")
    running_ticks = sum(1 for t in window_ticks if t.status == "RUNNING")
    total_ticks = len(window_ticks)
    active_ticks = ok_ticks + failed_ticks

    if active_ticks > 0:
        uptime_pct = round((ok_ticks / active_ticks) * 100.0, 2)
    elif skipped_ticks > 0:
        uptime_pct = 100.0
    else:
        uptime_pct = 0.0

    trading_days_observed = len(
        {
            _aware_utc(t.started_at).astimezone(IST).date()
            for t in window_ticks
            if t.status in ("OK", "FAILED")
        }
    )
    cold_starts = sum(1 for t in window_ticks if t.cold_start is True)

    latencies = [int(t.latency_ms) for t in window_ticks if t.latency_ms is not None]
    rss_values = [int(t.rss_mb) for t in window_ticks if t.rss_mb is not None]

    latency_median = round(float(median(latencies)), 2) if latencies else None
    latency_p95 = _nearest_rank_p95(latencies)
    latency_max = max(latencies) if latencies else None
    rss_max = max(rss_values) if rss_values else None
    rss_avg = round(sum(rss_values) / len(rss_values), 2) if rss_values else None

    failed_rows = [t for t in window_ticks if t.status == "FAILED"]
    recent_errors = [
        {
            "started_at": _aware_utc(t.started_at).astimezone(IST).isoformat(),
            "error": (t.error or "Unknown tick error")[:300],
        }
        for t in failed_rows[-5:]
    ]

    sys_state = session.get(SystemState, 1)
    system_halted = bool(sys_state.halted) if sys_state is not None else False
    system_mode = sys_state.mode if sys_state is not None else "PAPER"

    operational: dict[str, Any] = {
        "total_ticks": total_ticks,
        "ok_ticks": ok_ticks,
        "skipped_ticks": skipped_ticks,
        "failed_ticks": failed_ticks,
        "running_ticks": running_ticks,
        "uptime_pct": uptime_pct,
        "trading_days_observed": trading_days_observed,
        "cold_starts": cold_starts,
        "latency_ms_median": latency_median,
        "latency_ms_p95": latency_p95,
        "latency_ms_max": latency_max,
        "rss_mb_max": rss_max,
        "rss_mb_avg": rss_avg,
        "rss_budget_mb": RSS_BUDGET_MB,
        "system_mode": system_mode,
        "system_halted": system_halted,
        "recent_errors": recent_errors,
    }

    # 2. Free-tier compute meters, LLM calls & AuditLog guardrails
    render_hours_used, neon_cu_hours_used = estimate_monthly_compute_meters(
        session, now_utc=ref_utc
    )
    settings = get_settings()
    llm_daily_cap = get_effective_llm_limit(session, settings)

    llm_rows = session.scalars(
        select(LLMCall)
        .where(LLMCall.created_at >= query_start_utc, LLMCall.created_at < query_end_utc)
        .order_by(LLMCall.created_at.asc())
    ).all()
    window_llm = [
        c for c in llm_rows if c.created_at and _in_ist_window(c.created_at, eff_since, eff_until)
    ]
    llm_calls_total = len(window_llm)
    llm_calls_failed = sum(1 for c in window_llm if c.status == "FAILED")
    llm_calls_quota_exceeded = sum(1 for c in window_llm if c.status == "QUOTA_EXCEEDED")
    llm_calls_cache_hits = sum(1 for c in window_llm if c.status == "CACHE_HIT")

    daily_llm_counts: dict[date, int] = defaultdict(int)
    for c in window_llm:
        if c.status in ("SUCCESS", "FAILED"):
            d_ist = _aware_utc(c.created_at).astimezone(IST).date()
            daily_llm_counts[d_ist] += 1
    llm_max_daily_calls = max(daily_llm_counts.values(), default=0)

    audit_rows = session.scalars(
        select(AuditLog)
        .where(AuditLog.ts >= query_start_utc, AuditLog.ts < query_end_utc)
        .order_by(AuditLog.ts.asc())
    ).all()
    window_audits = [
        a for a in audit_rows if a.ts and _in_ist_window(a.ts, eff_since, eff_until)
    ]
    kill_switch_events = sum(
        1
        for a in window_audits
        if any(tok in (a.action or "").lower() for tok in ("halt", "kill"))
    )
    config_changes = sum(
        1 for a in window_audits if (a.action or "").lower().startswith("config.")
    )
    quota_alerts = sum(1 for a in window_audits if a.action == QUOTA_ALERT_ACTION)

    quotas: dict[str, Any] = {
        "render_hours_used": render_hours_used,
        "neon_cu_hours_used": neon_cu_hours_used,
        "llm_calls_total": llm_calls_total,
        "llm_calls_failed": llm_calls_failed,
        "llm_calls_quota_exceeded": llm_calls_quota_exceeded,
        "llm_calls_cache_hits": llm_calls_cache_hits,
        "llm_max_daily_calls": llm_max_daily_calls,
        "llm_daily_cap": llm_daily_cap,
        "audit_events_total": len(window_audits),
        "kill_switch_events": kill_switch_events,
        "config_changes": config_changes,
        "quota_alerts": quota_alerts,
    }

    # 3. Trading & execution quality (reusing trade_dataset)
    trades = build_trades_dataset(
        session, profile_id=profile_id, since=eff_since, until=eff_until
    )
    orders = build_orders_dataset(
        session, profile_id=profile_id, since=eff_since, until=eff_until
    )
    decisions = build_decisions_dataset(
        session, profile_id=profile_id, since=eff_since, until=eff_until
    )
    summary = summarize_trades(trades, orders, decisions)

    gross_pnl = int(summary["total_gross_pnl_paise"])
    total_fees = int(summary["total_fees_paise"])
    fee_drag_pct = (
        round((total_fees / abs(gross_pnl)) * 100.0, 2) if gross_pnl != 0 else 0.0
    )

    entry_slips = [
        float(t["entry_slippage_bps"])
        for t in trades
        if t.get("entry_slippage_bps") is not None
    ]
    exit_slips = [
        float(t["exit_slippage_bps"])
        for t in trades
        if t.get("exit_slippage_bps") is not None
    ]
    avg_entry_slippage_bps = _mean_or_none(entry_slips)
    avg_exit_slippage_bps = _mean_or_none(exit_slips)

    total_orders = int(summary.get("total_orders", 0))
    filled_orders = int(summary.get("orders_by_status", {}).get("FILLED", 0))
    order_fill_rate_pct = (
        round((filled_orders / total_orders) * 100.0, 2) if total_orders > 0 else 0.0
    )
    blocked_decisions_count = int(summary.get("decisions_by_gate", {}).get("BLOCKED", 0))

    trading: dict[str, Any] = {
        "fee_drag_pct": fee_drag_pct,
        "avg_entry_slippage_bps": avg_entry_slippage_bps,
        "avg_exit_slippage_bps": avg_exit_slippage_bps,
        "order_fill_rate_pct": order_fill_rate_pct,
        "blocked_decisions_count": blocked_decisions_count,
        "summary": summary,
    }

    # 4. Burn-in M1 readiness checks
    checks: list[dict[str, str]] = []

    if total_ticks == 0:
        checks.append(
            {
                "name": "tick_reliability",
                "status": "WARN",
                "detail": "No tick runs recorded in the selected window.",
            }
        )
    elif failed_ticks == 0 and ok_ticks > 0:
        checks.append(
            {
                "name": "tick_reliability",
                "status": "PASS",
                "detail": f"{ok_ticks}/{active_ticks} active ticks OK ({uptime_pct:.2f}% uptime).",
            }
        )
    elif active_ticks > 0 and uptime_pct < 99.0:
        checks.append(
            {
                "name": "tick_reliability",
                "status": "FAIL",
                "detail": (
                    f"Uptime {uptime_pct:.2f}% is below 99.0% "
                    f"({failed_ticks} failed of {active_ticks} active ticks)."
                ),
            }
        )
    else:
        checks.append(
            {
                "name": "tick_reliability",
                "status": "WARN",
                "detail": (
                    f"Uptime {uptime_pct:.2f}% with {failed_ticks} failed ticks "
                    f"({skipped_ticks} skipped)."
                ),
            }
        )

    if rss_max is None:
        checks.append(
            {
                "name": "rss_memory_budget",
                "status": "PASS",
                "detail": f"No RSS samples recorded yet (budget <= {RSS_BUDGET_MB} MB).",
            }
        )
    elif rss_max <= RSS_BUDGET_MB:
        checks.append(
            {
                "name": "rss_memory_budget",
                "status": "PASS",
                "detail": f"Peak RSS {rss_max} MB <= {RSS_BUDGET_MB} MB budget.",
            }
        )
    else:
        checks.append(
            {
                "name": "rss_memory_budget",
                "status": "FAIL",
                "detail": f"Peak RSS {rss_max} MB exceeds {RSS_BUDGET_MB} MB budget.",
            }
        )

    if llm_max_daily_calls > llm_daily_cap:
        checks.append(
            {
                "name": "llm_daily_cap",
                "status": "FAIL",
                "detail": (
                    f"Peak daily LLM calls {llm_max_daily_calls} exceeded cap {llm_daily_cap}."
                ),
            }
        )
    elif llm_calls_quota_exceeded > 0:
        checks.append(
            {
                "name": "llm_daily_cap",
                "status": "WARN",
                "detail": (
                    f"LLM cap enforced ({llm_calls_quota_exceeded} QUOTA_EXCEEDED events; "
                    f"max daily={llm_max_daily_calls}/{llm_daily_cap})."
                ),
            }
        )
    else:
        checks.append(
            {
                "name": "llm_daily_cap",
                "status": "PASS",
                "detail": f"Max daily LLM calls {llm_max_daily_calls}/{llm_daily_cap}.",
            }
        )

    if kill_switch_events == 0 and not system_halted:
        checks.append(
            {
                "name": "kill_switch_clean",
                "status": "PASS",
                "detail": "Zero kill-switch activations; system active.",
            }
        )
    else:
        checks.append(
            {
                "name": "kill_switch_clean",
                "status": "WARN",
                "detail": (
                    f"Kill-switch events={kill_switch_events}, system_halted={system_halted}."
                ),
            }
        )

    total_trades = int(summary["total_trades"])
    if total_trades >= 10:
        checks.append(
            {
                "name": "execution_sample",
                "status": "PASS",
                "detail": f"{total_trades} closed trades observed in window.",
            }
        )
    else:
        checks.append(
            {
                "name": "execution_sample",
                "status": "WARN",
                "detail": f"Only {total_trades} closed trades observed (< 10 burn-in sample).",
            }
        )

    statuses = {c["status"] for c in checks}
    if "FAIL" in statuses:
        overall_status = "FAIL"
    elif "WARN" in statuses:
        overall_status = "WARN"
    else:
        overall_status = "PASS"

    return {
        "generated_at": ref_utc.isoformat(),
        "profile_id": profile_id,
        "since": eff_since.isoformat(),
        "until": eff_until.isoformat(),
        "days": window_days,
        "overall_status": overall_status,
        "checks": checks,
        "operational": operational,
        "quotas": quotas,
        "trading": trading,
    }


def format_burnin_markdown(report: Mapping[str, Any]) -> str:
    """Render a structured Markdown weekly burn-in review report."""
    op = report["operational"]
    q = report["quotas"]
    tr = report["trading"]
    s = tr["summary"]

    lat_med = f"{op['latency_ms_median']} ms" if op["latency_ms_median"] is not None else "N/A"
    lat_p95 = f"{op['latency_ms_p95']} ms" if op["latency_ms_p95"] is not None else "N/A"
    lat_max = f"{op['latency_ms_max']} ms" if op["latency_ms_max"] is not None else "N/A"
    rss_max = f"{op['rss_mb_max']} MB" if op["rss_mb_max"] is not None else "N/A"
    rss_avg = f"{op['rss_mb_avg']} MB" if op["rss_mb_avg"] is not None else "N/A"
    pf = str(s["profit_factor"]) if s["profit_factor"] is not None else "N/A"
    entry_slip = (
        f"{tr['avg_entry_slippage_bps']:.2f} bps"
        if tr["avg_entry_slippage_bps"] is not None
        else "N/A"
    )
    exit_slip = (
        f"{tr['avg_exit_slippage_bps']:.2f} bps"
        if tr["avg_exit_slippage_bps"] is not None
        else "N/A"
    )

    lines = [
        f"# Project Vantage — Burn-In Weekly Review ({report['since']} to {report['until']})",
        "",
        (
            f"- **Profile:** `{report['profile_id']}` | **Window:** {report['days']} days | "
            f"**Overall Status:** `{report['overall_status']}`"
        ),
        f"- **Generated At:** `{report['generated_at']}`",
        "",
        "## M1 Readiness Checks",
        "| Check | Status | Detail |",
        "| --- | --- | --- |",
    ]
    for chk in report["checks"]:
        lines.append(f"| `{chk['name']}` | **{chk['status']}** | {chk['detail']} |")

    lines.extend(
        [
            "",
            "## Operational Reliability",
            (
                f"- **Ticks:** {op['total_ticks']} total "
                f"({op['ok_ticks']} OK, {op['failed_ticks']} FAILED, {op['skipped_ticks']} SKIPPED)"
            ),
            (
                f"- **Uptime:** {op['uptime_pct']:.2f}% across "
                f"{op['trading_days_observed']} active day(s) | "
                f"**Cold Starts:** {op['cold_starts']}"
            ),
            f"- **Latency (med / p95 / max):** {lat_med} / {lat_p95} / {lat_max}",
            (
                f"- **Memory RSS (avg / max / budget):** "
                f"{rss_avg} / {rss_max} / {op['rss_budget_mb']} MB"
            ),
            f"- **System State:** mode=`{op['system_mode']}`, halted=`{op['system_halted']}`",
        ]
    )

    if op["recent_errors"]:
        lines.append("- **Recent Errors:**")
        for err in op["recent_errors"]:
            lines.append(f"  - `{err['started_at']}`: {err['error']}")

    lines.extend(
        [
            "",
            "## Free-Tier & AI Guardrails",
            (
                f"- **Monthly Compute Meters (MTD):** "
                f"Bot host `{q['render_hours_used']:.4f} hrs` | "
                f"Neon `{q['neon_cu_hours_used']:.4f} CU-hrs`"
            ),
            (
                f"- **LLM Calls:** {q['llm_calls_total']} total "
                f"(cache hits={q['llm_calls_cache_hits']}, failed={q['llm_calls_failed']}, "
                f"quota_exceeded={q['llm_calls_quota_exceeded']}, "
                f"peak daily={q['llm_max_daily_calls']}/{q['llm_daily_cap']})"
            ),
            (
                f"- **Audit Log:** {q['audit_events_total']} events "
                f"(kill-switch={q['kill_switch_events']}, "
                f"config changes={q['config_changes']}, quota alerts={q['quota_alerts']})"
            ),
            "",
            "## Trading & Execution Quality",
            (
                f"- **Closed Trades:** {s['total_trades']} "
                f"({s['wins']}W / {s['losses']}L, Win Rate {s['win_rate_pct']:.2f}%, PF {pf})"
            ),
            (
                f"- **PnL:** Net `{_fmt_inr(s['total_net_pnl_paise'])}` "
                f"(Gross `{_fmt_inr(s['total_gross_pnl_paise'])}`, "
                f"Fees `{_fmt_inr(s['total_fees_paise'])}`, "
                f"Fee Drag {tr['fee_drag_pct']:.2f}%)"
            ),
            (
                f"- **Execution:** Order Fill Rate {tr['order_fill_rate_pct']:.2f}% | "
                f"Avg Entry Slippage {entry_slip} | Avg Exit Slippage {exit_slip}"
            ),
            (
                f"- **Decisions:** {s.get('total_decisions', 0)} total | "
                f"Risk-Blocked {tr['blocked_decisions_count']}"
            ),
        ]
    )
    return "\n".join(lines)


def format_burnin_telegram(report: Mapping[str, Any]) -> str:
    """Render a compact HTML-safe burn-in digest (<= 1500 chars) for Telegram."""
    op = report["operational"]
    q = report["quotas"]
    tr = report["trading"]
    s = tr["summary"]

    profile = html.escape(str(report["profile_id"]))
    overall = html.escape(str(report["overall_status"]))
    since_s = html.escape(str(report["since"]))
    until_s = html.escape(str(report["until"]))
    checks_str = ", ".join(
        f"{html.escape(str(c['name']))}={html.escape(str(c['status']))}"
        for c in report["checks"]
    )

    lines = [
        f"Vantage Burn-In Review ({since_s} \u2192 {until_s})",
        f"Status: {overall} | Profile: {profile}",
        (
            f"Ticks: {op['ok_ticks']}/{op['total_ticks']} OK "
            f"(uptime {op['uptime_pct']:.2f}%, failed={op['failed_ticks']})"
        ),
        (
            f"RSS max: {op['rss_mb_max'] if op['rss_mb_max'] is not None else 'N/A'} MB / "
            f"{op['rss_budget_mb']} MB | "
            f"LLM peak/day: {q['llm_max_daily_calls']}/{q['llm_daily_cap']}"
        ),
        (
            f"Trades: {s['total_trades']} ({s['wins']}W/{s['losses']}L, "
            f"WR {s['win_rate_pct']:.1f}%) | Net {html.escape(_fmt_inr(s['total_net_pnl_paise']))}"
        ),
        (
            f"Fill rate: {tr['order_fill_rate_pct']:.1f}% | "
            f"Fee drag: {tr['fee_drag_pct']:.1f}% | "
            f"Blocked: {tr['blocked_decisions_count']}"
        ),
        f"Checks: {checks_str}",
    ]
    text = "\n".join(lines)
    if len(text) > 1500:
        return text[:1497] + "..."
    return text
