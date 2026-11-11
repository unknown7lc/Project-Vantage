"""WP-13: Telegram command handlers and update dispatcher.

Processes incoming Telegram updates (messages and inline callback queries).
Guards commands with the operator user-id allowlist and executes control operations:
- /status: Session, mode, kill-switch, tick health, open positions
- /kill [reason]: Emergency halt circuit breaker (sets SystemState.halted = True)
- /resume: Re-enables trading after an emergency halt
- /pending: Lists pending sensitive config change requests
- /confirm <id>: Applies a pending sensitive change (WP-11 2FA drill)
- /reject <id>: Rejects a pending sensitive change
"""

import logging
from datetime import UTC
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config_service as cfg
from app.market_clock import (
    expected_ticks_so_far,
    ist_midnight,
    now_ist,
    session_phase,
)
from app.models import (
    AuditLog,
    ConfigChangeRequest,
    Position,
    SystemState,
    TickRun,
    utcnow,
)
from app.settings import Settings
from app.telegram_client import answer_callback_query, make_inline_approval_keyboard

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
        "<b>Available Commands:</b>\n"
        "• /status — System mode, session phase, kill-switch & tick health\n"
        "• /kill &lt;reason&gt; — 🚨 Emergency halt (blocks all new trading)\n"
        "• /resume — Resume normal trading after emergency halt\n"
        "• /pending — View pending sensitive config change requests\n"
        "• /confirm &lt;id&gt; — Approve sensitive change (2FA drill)\n"
        "• /reject &lt;id&gt; — Reject sensitive change\n"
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
