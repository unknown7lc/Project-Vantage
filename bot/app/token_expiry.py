"""WP-20: warn by Telegram before the Upstox Analytics Token (1-year validity) expires.

The operator sets UPSTOX_TOKEN_EXPIRY (YYYY-MM-DD, the day the token stops working). The tick
calls check_token_expiry() once per IST day per process; it sends one message per warning
level (30, 14, 7, 3, 2, 1 days before, then expired) and records each in audit_log, so a
restart or a redeploy never repeats a warning and a new token with a new date re-arms them all.
"""

import logging
from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.market_clock import IST
from app.models import AuditLog
from app.settings import Settings, get_settings
from app.telegram_client import send_telegram_message

log = logging.getLogger(__name__)

ACTION = "upstox_token.expiry_warning"
LEVELS = (30, 14, 7, 3, 2, 1, 0)  # days before expiry; 0 = expires today or already expired

# The IST day this process last ran the check (the check does its work once per day).
_checked_on: date | None = None


def parse_expiry(raw: str | None) -> date | None:
    """The configured expiry date, or None when unset or malformed (never raises)."""
    if not raw or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        log.warning("UPSTOX_TOKEN_EXPIRY %r is not a YYYY-MM-DD date; warnings off", raw)
        return None


def warning_level(days_left: int) -> int | None:
    """The lowest warning level already reached, or None while more than 30 days remain."""
    reached = [level for level in LEVELS if days_left <= level]
    return min(reached) if reached else None


def build_message(days_left: int, expiry: date) -> str:
    if days_left > 1:
        when = f"expires in {days_left} days ({expiry.isoformat()})"
    elif days_left == 1:
        when = f"expires tomorrow ({expiry.isoformat()})"
    elif days_left == 0:
        when = f"expires today ({expiry.isoformat()})"
    else:
        when = f"expired {-days_left} day(s) ago ({expiry.isoformat()}); market data will fail"
    return (
        f"Upstox Analytics Token {when}. Create a new token in the Upstox developer app, "
        "then set UPSTOX_ANALYTICS_TOKEN and UPSTOX_TOKEN_EXPIRY on the Railway bot service "
        "and deploy."
    )


def check_token_expiry(
    session: Session,
    now: datetime,
    *,
    settings: Settings | None = None,
    send: Callable[[str], bool] = send_telegram_message,
) -> str | None:
    """Send the warning that is due, if any. Returns the message sent, else None.

    Runs its work once per IST day per process. A failed or unconfigured Telegram send is not
    recorded, so the next day (or the next restart) tries again.
    """
    global _checked_on
    today = now.astimezone(IST).date()
    if _checked_on == today:
        return None
    _checked_on = today

    settings = settings or get_settings()
    expiry = parse_expiry(settings.upstox_token_expiry)
    if expiry is None:
        return None
    days_left = (expiry - today).days
    level = warning_level(days_left)
    if level is None:
        return None

    target = f"{expiry.isoformat()}:T-{level}"
    already = session.scalar(
        select(AuditLog.id).where(AuditLog.action == ACTION, AuditLog.target == target).limit(1)
    )
    if already is not None:
        return None

    text = build_message(days_left, expiry)
    if not send(text):
        log.warning("token expiry warning (%s) was not delivered; will retry", target)
        return None
    session.add(AuditLog(actor="system", action=ACTION, target=target, detail=text))
    session.commit()
    return text
