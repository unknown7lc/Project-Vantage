"""WP-30 PaperBroker implementation.

Accepts ONLY a cryptographically signed, unexpired RiskApproval object as authorization
to place an order. There is no other execution path.
"""

from datetime import datetime
from typing import Any, Protocol

from app.paper.account import EntryOrder, PaperAccount
from app.risk.hmac import (
    DEFAULT_DEV_SECRET,
    InvalidRiskApprovalError,
    verify_approval,
)
from app.risk.models import RiskApproval


class Broker(Protocol):
    """Execution broker protocol shared by PaperBroker and Phase 9 UpstoxBroker."""

    def submit(
        self,
        approval: RiskApproval,
        now: datetime | None = None,
        secret: str | bytes | None = None,
    ) -> int:
        """Submit a risk-approved order for execution. Returns the assigned order id."""
        ...


class PaperBroker:
    """Execution broker for simulated paper trading.

    Strictly enforces that every submitted order carries a valid HMAC-signed RiskApproval
    within its 30-second TTL.
    """

    def __init__(
        self,
        account: PaperAccount,
        secret: str | bytes | None = None,
    ) -> None:
        self.account = account
        self.secret = secret

    def submit(
        self,
        approval: Any,
        now: datetime | None = None,
        secret: str | bytes | None = None,
    ) -> int:
        """Execute an entry order authorized by a signed RiskApproval.

        Raises:
            InvalidRiskApprovalError: If approval is missing or not a RiskApproval.
            RiskApprovalExpiredError: If approval is older than 30s.
            RiskApprovalSignatureError: If HMAC signature is invalid or tampered.
        """
        if not isinstance(approval, RiskApproval):
            if isinstance(approval, EntryOrder) and isinstance(
                getattr(approval, "approval", None), RiskApproval
            ):
                approval = approval.approval
            else:
                msg = f"PaperBroker requires signed RiskApproval, got {type(approval).__name__}"
                raise InvalidRiskApprovalError(msg)

        effective_secret = secret or self.secret or DEFAULT_DEV_SECRET
        verify_approval(approval, effective_secret, now=now)

        order = approval.to_order()
        return self.account.submit_entry(order, approval=approval, now=now)
