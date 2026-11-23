"""What the tick function needs from the outside world, and what it hands back.

Production adapters (Upstox bars: WP-20/21, Postgres store: WP-22b) and the in-memory ones in
app.engine.memory (tests, backtest harness) implement the same protocols.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from app.paper.account import EntryOrder, OrderEvent, PaperAccount
from app.paper.common import ExitReason
from app.paper.fills import Bar


@dataclass(frozen=True, slots=True)
class ProfileSpec:
    id: str
    starting_capital_paise: int


@dataclass(frozen=True, slots=True)
class SubmittedEntry:
    """An entry the strategy queued this tick (the store writes it as a PENDING order)."""

    order_id: int
    order: EntryOrder
    ts: datetime


@dataclass(frozen=True, slots=True)
class RequestedExit:
    """An exit queued this tick (square-off); it fills on a later bar."""

    order_id: int
    position_id: int
    reason: ExitReason
    ts: datetime
    symbol: str
    quantity: int


@dataclass(slots=True)
class ProfileTickResult:
    """Everything one profile did in one tick; the store turns it into ledger rows."""

    profile_id: str
    events: list[OrderEvent] = field(default_factory=list)
    submitted: list[SubmittedEntry] = field(default_factory=list)
    exit_requests: list[RequestedExit] = field(default_factory=list)
    cancelled_order_ids: list[int] = field(default_factory=list)
    decisions: list[Any] = field(default_factory=list)
    bars_processed: int = 0


class BarSource(Protocol):
    def bars_between(self, after: datetime, upto: datetime) -> list[tuple[str, Bar]]:
        """Completed 1-minute bars with `after` < bar.ts and bar.ts + 1 minute <= `upto`."""
        ...


class AccountStore(Protocol):
    def load(self, profile_id: str) -> dict[str, Any] | None:
        """The JSON state last saved for the profile, or None if it has none yet."""
        ...

    def save(self, profile_id: str, state: dict[str, Any], result: ProfileTickResult) -> None:
        """Persist `state` and the ledger rows described by `result` in ONE transaction."""
        ...


class Strategy(Protocol):
    def decide(
        self,
        now: datetime,
        profile: ProfileSpec,
        account: PaperAccount,
        bars: Sequence[tuple[str, Bar]],
        **kwargs: Any,
    ) -> list[EntryOrder]:
        """Entries to queue now (called on decision marks, while entries are allowed)."""
        ...