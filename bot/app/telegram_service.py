"""WP-13 & WP-31: Telegram command handlers, update dispatcher and trade alert reporting.

Processes incoming Telegram updates (messages and inline callback queries).
Guards commands with the operator user-id allowlist and executes control operations:
- /status: Session, mode, kill-switch, tick health, open positions
- /kill [reason]: Emergency halt circuit breaker (sets SystemState.halted = True)
- /resume: Re-enables trading after an emergency halt
- /pending: Lists pending sensitive config change requests
- /confirm <id>: Applies a pending sensitive change (WP-11 2FA drill)
- /reject <id>: Rejects a pending sensitive change
- /positions [profile]: Open positions per profile
- /orders [profile]: Today's working and filled orders
- /pnl [profile]: Realized PnL, win rate, and equity per profile
- /risk: Risk budgets, circuit breaker limits, sector caps
- /digest: End-of-day market performance digest
"""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config_service as cfg
from app.market_clock import (
    IST,
    expected_ticks_so_far,
    ist_midnight,
    now_ist,
    session_phase,
)
from app.models import (
    AuditLog,
    ConfigChangeRequest,
    Order,
    Position,
    Profile,
    SystemState,
    TickRun,
    Trade,
    utcnow,
)
from app.settings import Settings
from app.telegram_client import (
    answer_callback_query,
    make_inline_approval_keyboard,
    send_telegram_message,
)

logger = logging.getLogger("telegram_service")


class TelegramAuthError(Exception):
    """Raised when the Telegram user is not on the allowlist."""


def verify_user_authorization(user_id: int | None, settings: Settings) -> None:
    """Verifies that the sender user_id is allowed to issue bot commands."""
    allowed = settings.allowed_telegram_users
    if not allowed:
        if settings.bot_env == "prod":
            logger.error("Rejecting Telegram command: allowlist is empty in prod environment")
            raise TelegramAuthError(
                "Operator allowlist is empty in production; all commands denied"
            )
        logger.warning(
            "Empty Telegram allowlist in dev environment; permitting user_id=%s", user_id
        )
        return

    if user_id is None or user_id not in allowed:
        logger.warning("Unauthorized Telegram access attempt from user_id=%s", user_id)
        raise TelegramAuthError(f"User ID {user_id} is not on the operator allowlist")


def format_help_message() -> str:
    return (
        "⚡ <b>PROJECT VANTAGE CONTROL BOT</b>\n\n"
        "<b>Control Commands:</b>\n"
        "• /status — System mode, session phase, kill-switch & tick health\n"
        "• /kill &lt;reason&gt; — 🚨 Emergency halt (blocks all new trading)\n"
        "• /resume — Resume normal trading after emergency halt\n"
        "• /pending — View pending sensitive config change requests\n"
        "• /confirm &lt;id&gt; — Approve sensitive change (2FA drill)\n"
        "• /reject &lt;id&gt; — Reject sensitive change\n\n"
        "<b>Portfolio & Risk Commands (WP-31):</b>\n"
        "• /positions [profile] — View active open positions\n"
        "• /orders [profile] — View today's working & filled orders\n"
        "• /pnl [profile] — View realized PnL & win rate breakdown\n"
        "• /risk — View risk budget, leverage caps & circuit breakers\n"
        "• /digest — Generate end-of-day market digest\n\n"
        "• /help — Show this message"
    )


def handle_status(session: Session) -> str:
    now = now_ist()
    phase = session_phase(now).upper()
    state = session.get(SystemState, 1)
    mode = state.mode if state else "PAPER"
    halted = state.halted if state else False

    since = ist_midnight(now).astimezone(UTC)
    ok_ticks = session.scalar(
        select(func.count()).select_from(TickRun)
        .where(TickRun.started_at >= since, TickRun.status == "OK")
    ) or 0
    missed_ticks = max(0, expected_ticks_so_far(now) - ok_ticks)

    open_positions = session.scalar(select(func.count()).select_from(Position)) or 0
    pending_approvals = session.scalar(
        select(func.count()).select_from(ConfigChangeRequest)
        .where(ConfigChangeRequest.status == "PENDING")
    ) or 0

    breaker_status = (
        f"🔴 <b>HALTED: {state.halted_reason or 'Manual kill'}</b>"
        if halted
        else "🟢 <b>NORMAL (ACTIVE)</b>"
    )

    return (
        "📊 <b>PROJECT VANTAGE STATUS</b>\n\n"
        f"• <b>Session:</b> {phase} ({now.strftime('%H:%M:%S IST')})\n"
        f"• <b>Mode:</b> <code>{mode}</code>\n"
        f"• <b>Circuit Breaker:</b> {breaker_status}\n"
        f"• <b>Today's Ticks:</b> {ok_ticks} OK / {missed_ticks} Missed\n"
        f"• <b>Open Positions:</b> {open_positions}\n"
        f"• <b>Pending 2FA Approvals:</b> {pending_approvals}"
    )


def handle_kill(session: Session, actor: str, reason: str | None) -> str:
    state = session.get(SystemState, 1)
    if state is None:
        state = SystemState(id=1, mode="PAPER", halted=True, halted_reason=reason)
        session.add(state)
    else:
        state.halted = True
        state.halted_reason = reason or "Manual emergency kill via Telegram"
        state.updated_at = utcnow()

    session.add(
        AuditLog(
            actor=actor,
            action="system.halt",
            target="system_state",
            detail=reason or "Emergency kill switch triggered via Telegram",
        )
    )
    session.commit()

    now = now_ist().strftime("%Y-%m-%d %H:%M:%S IST")
    return (
        "🚨 <b>EMERGENCY KILL SWITCH ACTIVATED</b>\n\n"
        "• <b>Status:</b> ALL NEW ENTRIES HALTED\n"
        f"• <b>Actor:</b> <code>{actor}</code>\n"
        f"• <b>Reason:</b> {reason or 'Manual operator trigger'}\n"
        f"• <b>Timestamp:</b> {now}\n\n"
        "Use /resume to clear the halt."
    )


def handle_resume(session: Session, actor: str) -> str:
    state = session.get(SystemState, 1)
    if state is None:
        state = SystemState(id=1, mode="PAPER", halted=False)
        session.add(state)
    else:
        if not state.halted:
            return "ℹ️ <b>System is already active.</b> Circuit breaker is not currently halted."
        state.halted = False
        state.halted_reason = None
        state.updated_at = utcnow()

    session.add(
        AuditLog(
            actor=actor,
            action="system.resume",
            target="system_state",
            detail="Emergency halt cleared via Telegram",
        )
    )
    session.commit()

    now = now_ist().strftime("%Y-%m-%d %H:%M:%S IST")
    return (
        "✅ <b>SYSTEM RESUMED</b>\n\n"
        "• <b>Status:</b> TRADING ENGINE RE-ENABLED\n"
        f"• <b>Actor:</b> <code>{actor}</code>\n"
        f"• <b>Timestamp:</b> {now}"
    )


def handle_pending(session: Session) -> tuple[str, dict[str, Any] | None]:
    now = utcnow()
    pending_list = list(
        session.scalars(
            select(ConfigChangeRequest)
            .where(ConfigChangeRequest.status == "PENDING", ConfigChangeRequest.expires_at > now)
            .order_by(ConfigChangeRequest.created_at.desc())
        )
    )

    if not pending_list:
        return (
            "ℹ️ <b>No pending configuration changes.</b> All systems operating on approved values.",
            None,
        )

    msg_lines = ["📋 <b>PENDING CONFIG CHANGE REQUESTS:</b>\n"]
    markup: dict[str, Any] | None = None

    for req in pending_list:
        raw_exp = req.expires_at
        expires_at = raw_exp.replace(tzinfo=UTC) if raw_exp.tzinfo is None else raw_exp
        mins_left = max(0, int((expires_at - now).total_seconds() // 60))
        msg_lines.append(
            f"• <b>ID:</b> <code>{req.id}</code>\n"
            f"  <b>Key:</b> <code>{req.key}</code>\n"
            f"  <b>Proposed Value:</b> <code>{req.new_value}</code>\n"
            f"  <b>Requested By:</b> <code>{req.requested_by}</code>\n"
            f"  <b>Reason:</b> {req.reason or 'None'}\n"
            f"  <b>Expires In:</b> ~{mins_left} min\n"
            f"  Approve: /confirm_{req.id}\n"
            f"  Reject: /reject_{req.id}\n"
        )
        if len(pending_list) == 1:
            markup = make_inline_approval_keyboard(req.id)

    return "\n".join(msg_lines), markup


def handle_confirm(session: Session, actor: str, request_id: str) -> str:
    clean_id = request_id.strip()
    try:
        entry = cfg.apply_change_request(session, clean_id, approver=actor)
        return (
            "✅ <b>CONFIG CHANGE APPLIED</b>\n\n"
            f"• <b>Key:</b> <code>{entry.key}</code>\n"
            f"• <b>New Value:</b> <code>{entry.value}</code> (v{entry.version})\n"
            f"• <b>Approver:</b> <code>{actor}</code>\n"
            "• <b>Status:</b> APPLIED TO LIVE REGISTRY"
        )
    except cfg.ConfigError as exc:
        return f"❌ <b>Confirmation Failed:</b> {exc}"


def handle_reject(session: Session, actor: str, request_id: str) -> str:
    clean_id = request_id.strip()
    try:
        cfg.reject_change_request(session, clean_id, approver=actor)
        return (
            "❌ <b>CONFIG CHANGE REJECTED</b>\n\n"
            f"• <b>Request ID:</b> <code>{clean_id}</code>\n"
            f"• <b>Approver:</b> <code>{actor}</code>\n"
            "• <b>Status:</b> CANCELLED"
        )
    except cfg.ConfigError as exc:
        return f"❌ <b>Rejection Failed:</b> {exc}"


def handle_positions(session: Session, profile_id: str | None = None) -> str:
    query = select(Position).order_by(Position.opened_at.desc())
    if profile_id:
        query = query.where(Position.profile_id == profile_id.strip())
    positions = list(session.scalars(query))
    if not positions:
        target = f" for profile '{profile_id.strip()}'" if profile_id else ""
        return f"ℹ️ <b>No open positions{target}.</b>"

    lines = ["📊 <b>OPEN POSITIONS:</b>\n"]
    for p in positions:
        entry = float(p.entry_price)
        stop = float(p.stop_loss)
        target = float(p.target)
        lines.append(
            f"• <b>{p.symbol}</b> {p.side} x {p.quantity} [<code>{p.horizon}</code>]\n"
            f"  <b>Profile:</b> <code>{p.profile_id}</code>\n"
            f"  <b>Entry:</b> ₹{entry:,.2f} | <b>Stop:</b> ₹{stop:,.2f} | "
            f"<b>Target:</b> ₹{target:,.2f}\n"
            f"  <b>Strategy:</b> <code>{p.strategy}</code>\n"
        )
    return "\n".join(lines)


def handle_orders(session: Session, profile_id: str | None = None) -> str:
    now = now_ist()
    since = ist_midnight(now).astimezone(UTC)
    query = select(Order).where(Order.placed_at >= since).order_by(Order.placed_at.desc())
    if profile_id:
        query = query.where(Order.profile_id == profile_id.strip())
    orders = list(session.scalars(query))
    if not orders:
        target = f" for profile '{profile_id.strip()}'" if profile_id else ""
        return f"ℹ️ <b>No orders placed today{target}.</b>"

    lines = ["📝 <b>TODAY'S ORDERS:</b>\n"]
    for o in orders:
        status_icon = "⏳" if o.status == "PENDING" else ("✅" if o.status == "FILLED" else "❌")
        price = float(o.price)
        lines.append(
            f"• {status_icon} <b>{o.symbol}</b> {o.side} {o.order_type} x {o.quantity} "
            f"@ ₹{price:,.2f}\n"
            f"  <b>Status:</b> <code>{o.status}</code> | "
            f"<b>Profile:</b> <code>{o.profile_id}</code> [<code>{o.horizon}</code>]\n"
            f"  <b>Strategy:</b> <code>{o.strategy}</code>\n"
        )
    return "\n".join(lines)


def handle_pnl(session: Session, profile_id: str | None = None) -> str:
    now = now_ist()
    since = ist_midnight(now).astimezone(UTC)

    profiles_query = (
        select(Profile).where(Profile.is_active == True).order_by(Profile.id)  # noqa: E712
    )
    if profile_id:
        profiles_query = profiles_query.where(Profile.id == profile_id.strip())
    profiles = list(session.scalars(profiles_query))
    if not profiles:
        return f"❌ <b>Profile not found:</b> <code>{profile_id}</code>"

    lines = [f"📈 <b>PNL SUMMARY — {now.strftime('%d %b %Y')}</b>\n"]

    for prof in profiles:
        trades = list(session.scalars(
            select(Trade).where(Trade.profile_id == prof.id, Trade.closed_at >= since)
        ))
        open_pos = list(session.scalars(
            select(Position).where(Position.profile_id == prof.id)
        ))

        realized_paise = sum(t.realized_pnl_paise for t in trades)
        fees_paise = sum(t.fees_paise for t in trades)
        wins = sum(1 for t in trades if t.realized_pnl_paise > 0)
        losses = sum(1 for t in trades if t.realized_pnl_paise < 0)
        total_closed = len(trades)
        win_rate = (wins / total_closed * 100.0) if total_closed > 0 else 0.0

        capital_inr = prof.starting_capital_paise / 100.0
        realized_inr = realized_paise / 100.0
        pnl_pct = (
            (realized_paise / prof.starting_capital_paise * 100.0)
            if prof.starting_capital_paise > 0
            else 0.0
        )
        pnl_sign = "+" if realized_inr >= 0 else ""
        icon = "🟢" if realized_inr >= 0 else "🔴"

        lines.append(
            f"👤 <b>{prof.name} (<code>{prof.id}</code>):</b>\n"
            f"• <b>Starting Capital:</b> ₹{capital_inr:,.2f}\n"
            f"• <b>Realized Day PnL:</b> {icon} {pnl_sign}₹{realized_inr:,.2f} "
            f"({pnl_sign}{pnl_pct:.2f}%)\n"
            f"• <b>Trades:</b> {total_closed} ({wins}W / {losses}L, {win_rate:.0f}% win rate)\n"
            f"• <b>Open Positions:</b> {len(open_pos)}\n"
            f"• <b>Fees Today:</b> ₹{fees_paise / 100.0:,.2f}\n"
        )
    return "\n".join(lines)


def handle_risk(session: Session) -> str:
    state = session.get(SystemState, 1)
    halted = state.halted if state else False
    status_str = (
        f"🔴 <b>HALTED: {state.halted_reason or 'Manual kill'}</b>"
        if halted
        else "🟢 <b>ACTIVE / NORMAL</b>"
    )

    entries = {e.key: e.value for e in cfg.list_entries(session)}
    daily_loss_limit = float(entries.get("risk.daily_loss_limit_pct", 2.0))
    max_dd_limit = float(entries.get("risk.max_drawdown_limit_pct", 8.0))
    max_open_pos = int(entries.get("risk.max_open_positions", 8))
    per_trade_risk = float(entries.get("risk.per_trade_risk_pct", 0.5))
    max_pos_size = float(entries.get("risk.max_position_size_pct", 10.0))
    freshness = int(entries.get("risk.quote_freshness_sec", 90))
    sector_cap = float(entries.get("universe.sector_cap_pct", 30.0))

    open_positions_count = session.scalar(select(func.count()).select_from(Position)) or 0

    return (
        "🛡️ <b>RISK ENGINE & CIRCUIT BREAKER CONSOLE</b>\n\n"
        f"• <b>System State:</b> {status_str}\n"
        f"• <b>Open Positions:</b> {open_positions_count} / {max_open_pos} max\n"
        f"• <b>Per-Trade Risk Cap:</b> {per_trade_risk}% of equity\n"
        f"• <b>Max Single Position:</b> {max_pos_size}% of equity\n"
        f"• <b>Daily Loss Circuit Breaker:</b> {daily_loss_limit}%\n"
        f"• <b>Max Drawdown Circuit Breaker:</b> {max_dd_limit}%\n"
        f"• <b>Sector Concentration Cap:</b> {sector_cap}%\n"
        f"• <b>Quote Freshness Limit:</b> {freshness}s\n\n"
        "<i>All autonomous safety gates active. Use /kill to manually halt.</i>"
    )


def format_trade_alert(
    symbol: str,
    side: str,
    quantity: int,
    entry_price: str | float,
    stop_loss: str | float,
    target: str | float,
    risk_paise: int,
    risk_pct: float,
    size_pct: float,
    strategy: str,
    confidence: float = 1.0,
    reasons: list[str] | None = None,
    risk_gate_status: str = "APPROVED (all 11 checks passed)",
    journal_id: str | None = None,
    tick_time: str | None = None,
    profile_id: str = "default",
    horizon: str = "INTRADAY",
    mode: str = "PAPER",
) -> str:
    risk_inr = risk_paise / 100.0
    tick_str = tick_time or now_ist().strftime("%H:%M IST")
    journal_str = f"/decisions/{journal_id}" if journal_id else "/journal"

    why_section = ""
    if reasons:
        why_section = "\n<b>Why:</b>\n" + "\n".join(f" {i+1}. {r}" for i, r in enumerate(reasons))

    entry_f = float(entry_price)
    stop_f = float(stop_loss)
    target_f = float(target)

    return (
        f"[{mode.upper()}] <b>{side.upper()} {symbol} x {quantity} [{horizon.upper()}]</b>\n"
        f"Profile: <code>{profile_id}</code>\n"
        f"Entry: ₹{entry_f:,.2f}   Stop: ₹{stop_f:,.2f}   Target: ₹{target_f:,.2f}\n"
        f"Risk: ₹{risk_inr:,.2f} ({risk_pct:.2f}% of equity)   Size: {size_pct:.1f}% of equity\n"
        f"Strategy: <code>{strategy}</code>   Confidence: {confidence:.2f}"
        f"{why_section}\n"
        f"Risk gate: <b>{risk_gate_status}</b>\n"
        f"Journal: <code>{journal_str}</code>   Tick: {tick_str}"
    )


def format_exit_alert(
    symbol: str,
    side: str,
    quantity: int,
    entry_price: str | float,
    exit_price: str | float,
    realized_pnl_paise: int,
    realized_pnl_pct: float,
    exit_reason: str,
    strategy: str,
    r_multiple: float | None = None,
    holding_time: str | None = None,
    profile_id: str = "default",
    horizon: str = "INTRADAY",
    mode: str = "PAPER",
) -> str:
    pnl_inr = realized_pnl_paise / 100.0
    pnl_sign = "+" if pnl_inr >= 0 else ""
    icon = "🟢" if pnl_inr >= 0 else "🔴"
    r_str = f" | R-Multiple: {pnl_sign}{r_multiple:.1f}R" if r_multiple is not None else ""
    hold_str = f"\nHolding Time: {holding_time}" if holding_time else ""

    entry_f = float(entry_price)
    exit_f = float(exit_price)

    return (
        f"[{mode.upper()}] <b>EXIT {symbol} x {quantity} [{horizon.upper()}]</b>\n"
        f"Profile: <code>{profile_id}</code>\n"
        f"Exit: ₹{exit_f:,.2f} (Entry: ₹{entry_f:,.2f})\n"
        f"Realized PnL: {icon} {pnl_sign}₹{pnl_inr:,.2f} "
        f"({pnl_sign}{realized_pnl_pct:.2f}%){r_str}\n"
        f"Reason: <b>{exit_reason}</b>\n"
        f"Strategy: <code>{strategy}</code>"
        f"{hold_str}"
    )


def format_daily_digest(session: Session, target_date: date | None = None) -> str:
    now = now_ist()
    d = target_date or now.date()
    midnight = datetime(d.year, d.month, d.day, tzinfo=IST)
    since = midnight.astimezone(UTC)
    until = (midnight + timedelta(days=1)).astimezone(UTC)

    profiles = list(
        session.scalars(
            select(Profile).where(Profile.is_active == True).order_by(Profile.id)  # noqa: E712
        )
    )

    ok_ticks = session.scalar(
        select(func.count()).select_from(TickRun)
        .where(TickRun.started_at >= since, TickRun.started_at < until, TickRun.status == "OK")
    ) or 0
    missed_ticks = max(0, expected_ticks_so_far(now) - ok_ticks) if d == now.date() else 0

    state = session.get(SystemState, 1)
    status_icon = "🔴 HALTED" if state and state.halted else "🟢 NORMAL"

    lines = [
        f"📅 <b>PROJECT VANTAGE DAILY DIGEST — {d.strftime('%d %b %Y')}</b>\n"
        f"Market Phase: <b>{session_phase(now).upper()}</b> ({now.strftime('%H:%M IST')})\n"
    ]

    for prof in profiles:
        trades = list(session.scalars(
            select(Trade).where(
                Trade.profile_id == prof.id, Trade.closed_at >= since, Trade.closed_at < until
            )
        ))
        open_pos = list(session.scalars(
            select(Position).where(Position.profile_id == prof.id)
        ))

        realized_paise = sum(t.realized_pnl_paise for t in trades)
        fees_paise = sum(t.fees_paise for t in trades)
        wins = sum(1 for t in trades if t.realized_pnl_paise > 0)
        losses = sum(1 for t in trades if t.realized_pnl_paise < 0)
        total_closed = len(trades)
        win_rate = (wins / total_closed * 100.0) if total_closed > 0 else 0.0

        pnl_inr = realized_paise / 100.0
        pnl_sign = "+" if pnl_inr >= 0 else ""
        icon = "🟢" if pnl_inr >= 0 else "🔴"
        pnl_pct = (
            (realized_paise / prof.starting_capital_paise * 100.0)
            if prof.starting_capital_paise > 0
            else 0.0
        )

        lines.append(
            f"📊 <b>Profile: {prof.name} (<code>{prof.id}</code>)</b>\n"
            f"• <b>Capital:</b> ₹{prof.starting_capital_paise / 100.0:,.2f}\n"
            f"• <b>Day PnL:</b> {icon} {pnl_sign}₹{pnl_inr:,.2f} ({pnl_sign}{pnl_pct:.2f}%)\n"
            f"• <b>Trades:</b> {total_closed} ({wins}W / {losses}L, {win_rate:.0f}% win rate)\n"
            f"• <b>Open Positions:</b> {len(open_pos)}\n"
            f"• <b>Fees Paid:</b> ₹{fees_paise / 100.0:,.2f}\n"
        )

    lines.append(
        "🛡️ <b>System Telemetry & Risk:</b>\n"
        f"• <b>Ticks Today:</b> {ok_ticks} OK / {missed_ticks} Missed\n"
        f"• <b>Circuit Breaker:</b> {status_icon}"
    )

    return "\n".join(lines)


def send_trade_alert(
    symbol: str,
    side: str,
    quantity: int,
    entry_price: str | float,
    stop_loss: str | float,
    target: str | float,
    risk_paise: int,
    risk_pct: float,
    size_pct: float,
    strategy: str,
    confidence: float = 1.0,
    reasons: list[str] | None = None,
    risk_gate_status: str = "APPROVED (all 11 checks passed)",
    journal_id: str | None = None,
    tick_time: str | None = None,
    profile_id: str = "default",
    horizon: str = "INTRADAY",
    mode: str = "PAPER",
    chat_id: str | int | None = None,
) -> bool:
    msg = format_trade_alert(
        symbol=symbol,
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target=target,
        risk_paise=risk_paise,
        risk_pct=risk_pct,
        size_pct=size_pct,
        strategy=strategy,
        confidence=confidence,
        reasons=reasons,
        risk_gate_status=risk_gate_status,
        journal_id=journal_id,
        tick_time=tick_time,
        profile_id=profile_id,
        horizon=horizon,
        mode=mode,
    )
    return send_telegram_message(msg, chat_id=chat_id)


def send_exit_alert(
    symbol: str,
    side: str,
    quantity: int,
    entry_price: str | float,
    exit_price: str | float,
    realized_pnl_paise: int,
    realized_pnl_pct: float,
    exit_reason: str,
    strategy: str,
    r_multiple: float | None = None,
    holding_time: str | None = None,
    profile_id: str = "default",
    horizon: str = "INTRADAY",
    mode: str = "PAPER",
    chat_id: str | int | None = None,
) -> bool:
    msg = format_exit_alert(
        symbol=symbol,
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        exit_price=exit_price,
        realized_pnl_paise=realized_pnl_paise,
        realized_pnl_pct=realized_pnl_pct,
        exit_reason=exit_reason,
        strategy=strategy,
        r_multiple=r_multiple,
        holding_time=holding_time,
        profile_id=profile_id,
        horizon=horizon,
        mode=mode,
    )
    return send_telegram_message(msg, chat_id=chat_id)


def send_daily_digest(
    session: Session,
    target_date: date | None = None,
    chat_id: str | int | None = None,
) -> bool:
    msg = format_daily_digest(session, target_date=target_date)
    return send_telegram_message(msg, chat_id=chat_id)


def parse_and_execute_command(
    text: str, session: Session, actor: str
) -> tuple[str, dict[str, Any] | None]:
    """Parse a message text command and execute the corresponding action."""
    cmd = text.strip()
    if not cmd.startswith("/"):
        return format_help_message(), None

    parts = cmd.split(maxsplit=1)
    # Strip optional bot username suffix, e.g. /status@Project_Vantage_Bot -> /status
    command_name = parts[0].lower().split("@")[0]
    arg = parts[1].strip() if len(parts) > 1 else ""

    if command_name in ("/start", "/help"):
        return format_help_message(), None

    if command_name == "/status":
        return handle_status(session), None

    if command_name == "/kill":
        return handle_kill(session, actor, arg or None), None

    if command_name == "/resume":
        return handle_resume(session, actor), None

    if command_name == "/pending":
        return handle_pending(session)

    # Support /confirm <id> and clickable /confirm_<id>
    if command_name == "/confirm":
        if not arg:
            return "⚠️ Usage: <code>/confirm &lt;request_id&gt;</code>", None
        return handle_confirm(session, actor, arg), None

    if command_name.startswith("/confirm_"):
        req_id = command_name[len("/confirm_") :]
        return handle_confirm(session, actor, req_id), None

    # Support /reject <id> and clickable /reject_<id>
    if command_name == "/reject":
        if not arg:
            return "⚠️ Usage: <code>/reject &lt;request_id&gt;</code>", None
        return handle_reject(session, actor, arg), None

    if command_name.startswith("/reject_"):
        req_id = command_name[len("/reject_") :]
        return handle_reject(session, actor, req_id), None

    if command_name == "/positions":
        return handle_positions(session, arg or None), None

    if command_name == "/orders":
        return handle_orders(session, arg or None), None

    if command_name == "/pnl":
        return handle_pnl(session, arg or None), None

    if command_name == "/risk":
        return handle_risk(session), None

    if command_name == "/digest":
        return format_daily_digest(session), None

    return f"❓ Unknown command <code>{command_name}</code>.\n\n" + format_help_message(), None


def process_telegram_update(
    update_data: dict[str, Any], session: Session, settings: Settings
) -> tuple[int | None, str, dict[str, Any] | None]:
    """Dispatches an incoming Telegram Update dictionary.

    Returns:
        (target_chat_id, response_text, reply_markup)
    """
    # 1. Handle standard message
    if "message" in update_data:
        msg = update_data["message"]
        chat_id = msg.get("chat", {}).get("id")
        user = msg.get("from", {})
        user_id = user.get("id")
        text = msg.get("text", "")

        actor = f"telegram:{user_id}" if user_id else "telegram:unknown"

        try:
            verify_user_authorization(user_id, settings)
        except TelegramAuthError:
            denied_msg = (
                f"⛔ <b>ACCESS DENIED</b>\n\n"
                f"User ID <code>{user_id}</code> is not on the operator allowlist."
            )
            return chat_id, denied_msg, None

        resp_text, markup = parse_and_execute_command(text, session, actor)
        return chat_id, resp_text, markup

    # 2. Handle callback query from inline buttons
    if "callback_query" in update_data:
        cb = update_data["callback_query"]
        cb_id = cb.get("id", "")
        data = cb.get("data", "")
        user = cb.get("from", {})
        user_id = user.get("id")
        msg = cb.get("message", {})
        chat_id = msg.get("chat", {}).get("id")

        actor = f"telegram:{user_id}" if user_id else "telegram:unknown"

        try:
            verify_user_authorization(user_id, settings)
        except TelegramAuthError:
            answer_callback_query(cb_id, text="Access denied: unauthorized user")
            denied_msg = (
                f"⛔ <b>ACCESS DENIED</b>\nUser ID <code>{user_id}</code> is not authorized."
            )
            return chat_id, denied_msg, None

        if data.startswith("confirm:"):
            req_id = data.split(":", 1)[1]
            answer_callback_query(cb_id, text="Applying change...")
            return chat_id, handle_confirm(session, actor, req_id), None

        if data.startswith("reject:"):
            req_id = data.split(":", 1)[1]
            answer_callback_query(cb_id, text="Rejecting change...")
            return chat_id, handle_reject(session, actor, req_id), None

        answer_callback_query(cb_id, text="Unknown action")
        return chat_id, "❓ Unknown button action.", None

    return None, "", None
