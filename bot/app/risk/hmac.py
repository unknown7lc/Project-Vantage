"""HMAC-SHA256 signing and verification for RiskApproval objects (M8).

Guarantees integrity and 30-second expiry of risk approvals before execution.
"""

import hashlib
import hmac
import logging
import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_DEV_SECRET = "project-vantage-dev-risk-approval-secret-2026"  # noqa: S105
_warned_default_secret_in_prod = False


class RiskApprovalError(ValueError):
    """Base error for risk approval verification failures."""


class InvalidRiskApprovalError(RiskApprovalError):
    """The provided object is not a valid RiskApproval instance or required fields are missing."""


class RiskApprovalExpiredError(RiskApprovalError):
    """The RiskApproval has exceeded its 30-second TTL."""


class RiskApprovalSignatureError(RiskApprovalError):
    """HMAC-SHA256 signature verification failed (tampered approval or invalid secret)."""


def get_approval_secret() -> str:
    """Retrieve secret used for signing RiskApproval objects."""
    global _warned_default_secret_in_prod
    secret = os.environ.get("APPROVAL_HMAC_SECRET")
    if secret:
        return secret
    bot_env = os.environ.get("BOT_ENV", "")
    try:
        from app.settings import get_settings

        sett = get_settings()
        if not bot_env:
            bot_env = sett.bot_env
        if sett.approval_hmac_secret:
            return sett.approval_hmac_secret
    except Exception as exc:  # noqa: BLE001
        log.debug("Could not read approval_hmac_secret from settings: %s", exc)
    if bot_env == "prod" and not _warned_default_secret_in_prod:
        _warned_default_secret_in_prod = True
        log.warning(
            "APPROVAL_HMAC_SECRET is unset in prod; falling back to DEFAULT_DEV_SECRET. "
            "Configure APPROVAL_HMAC_SECRET in Railway."
        )
    return DEFAULT_DEV_SECRET


def canonical_approval_payload(
    approval_id: str,
    symbol: str,
    side_value: str,
    quantity: int,
    entry_price: Decimal,
    stop_loss: Decimal,
    target: Decimal,
    strategy: str,
    horizon_value: str,
    approved_at: datetime,
    expires_at: datetime,
    risk_paise: int,
    limit_price: Decimal | None = None,
) -> bytes:
    """Deterministic payload representation for HMAC-SHA256 signing."""
    limit_str = f"{limit_price:.2f}" if limit_price is not None else "NONE"
    raw = (
        f"{approval_id}:{symbol}:{side_value}:{quantity}:"
        f"{entry_price:.2f}:{stop_loss:.2f}:{target:.2f}:{limit_str}:"
        f"{strategy}:{horizon_value}:{approved_at.isoformat()}:{expires_at.isoformat()}:"
        f"{risk_paise}"
    )
    return raw.encode("utf-8")


def sign_approval(
    approval_id: str,
    symbol: str,
    side_value: str,
    quantity: int,
    entry_price: Decimal,
    stop_loss: Decimal,
    target: Decimal,
    strategy: str,
    horizon_value: str,
    approved_at: datetime,
    expires_at: datetime,
    risk_paise: int,
    secret: str | bytes,
    limit_price: Decimal | None = None,
) -> str:
    """Sign risk approval fields using HMAC-SHA256."""
    secret_bytes = secret.encode("utf-8") if isinstance(secret, str) else secret
    payload = canonical_approval_payload(
        approval_id=approval_id,
        symbol=symbol,
        side_value=side_value,
        quantity=quantity,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target=target,
        strategy=strategy,
        horizon_value=horizon_value,
        approved_at=approved_at,
        expires_at=expires_at,
        risk_paise=risk_paise,
        limit_price=limit_price,
    )
    return hmac.new(secret_bytes, payload, hashlib.sha256).hexdigest()


def verify_approval(
    approval: Any,
    secret: str | bytes,
    now: datetime | None = None,
    verify_expiry: bool = True,
) -> bool:
    """Verify HMAC signature and expiry for a RiskApproval object.

    Raises:
        InvalidRiskApprovalError: If object is not a RiskApproval.
        RiskApprovalExpiredError: If now > approval.expires_at.
        RiskApprovalSignatureError: If HMAC signature is invalid or tampered.
    """
    from app.risk.models import RiskApproval

    if not isinstance(approval, RiskApproval):
        raise InvalidRiskApprovalError(
            f"Expected RiskApproval instance, got {type(approval).__name__}"
        )

    if verify_expiry:
        eval_time = now if now is not None else datetime.now(UTC)
        if eval_time.tzinfo is None and approval.expires_at.tzinfo is not None:
            eval_time = eval_time.replace(tzinfo=approval.expires_at.tzinfo)
        elif eval_time.tzinfo is not None and approval.expires_at.tzinfo is None:
            eval_time = eval_time.astimezone(UTC).replace(tzinfo=None)

        if approval.is_expired(eval_time):
            raise RiskApprovalExpiredError(
                f"RiskApproval #{approval.approval_id} expired at "
                f"{approval.expires_at.isoformat()} (evaluated at {eval_time.isoformat()})"
            )

    expected_sig = sign_approval(
        approval_id=approval.approval_id,
        symbol=approval.symbol,
        side_value=approval.side.value,
        quantity=approval.quantity,
        entry_price=approval.entry_price,
        stop_loss=approval.stop_loss,
        target=approval.target,
        strategy=approval.strategy,
        horizon_value=approval.horizon.value,
        approved_at=approval.approved_at,
        expires_at=approval.expires_at,
        risk_paise=approval.risk_paise,
        secret=secret,
        limit_price=approval.limit_price,
    )

    if not hmac.compare_digest(approval.signature, expected_sig):
        raise RiskApprovalSignatureError(
            f"HMAC verification failed for RiskApproval #{approval.approval_id}"
        )

    return True
