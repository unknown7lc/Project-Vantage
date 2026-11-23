"""Data models for WP-30 Risk Engine v1, RiskApproval, and Gate checks.

Pure Python dataclasses: zero SQLAlchemy or FastAPI imports.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Self

from app.paper.account import EntryOrder, PaperAccount
from app.paper.accounting import Position
from app.paper.common import Horizon, Side


class GateStatus(StrEnum):
    PASS = "PASS"  # noqa: S105
    WARNING = "WARNING"
    BREACHED = "BREACHED"


@dataclass(frozen=True, slots=True)
class GateResult:
    """Outcome of one of the 11 autonomous risk gate checks."""

    gate_id: str  # e.g. "RC-01"
    name: str  # e.g. "Per-Trade Risk Cap"
    limit: str  # e.g. "0.50% of equity"
    current: str  # e.g. "0.14%"
    status: GateStatus  # PASS | WARNING | BREACHED
    description: str
    passed: bool
    message: str


@dataclass(frozen=True, slots=True)
class NewsScoreItem:
    """Scored financial news item for Gate RC-10 news-shock evaluation and Signal Fusion v2."""

    ticker: str
    timestamp: datetime
    sentiment_score: float  # -1.0 to 1.0
    sentiment_label: str  # BULLISH | BEARISH | NEUTRAL
    materiality: str  # LOW | MEDIUM | HIGH
    materiality_score: float = 0.8
    event_type: str = "MACRO"
    headline: str = ""
    rationale: str = ""
    source_reliability: float = 0.80
    news_id: str = ""


# Alias for spec and caller parity (Master Plan Section 6 M5 / M8)
ScoredNewsItem = NewsScoreItem


@dataclass(frozen=True, slots=True)
class EarningsCalendarItem:
    """Quarterly earnings announcement date for Gate RC-09 blackout evaluation."""

    symbol: str
    earnings_date: date


@dataclass(frozen=True, slots=True)
class PortfolioRiskContext:
    """Portfolio snapshot passed to the risk engine."""

    equity_paise: int
    cash_paise: int
    positions: Mapping[int, Position]
    start_of_day_equity_paise: int
    peak_equity_paise: int
    daily_realized_pnl_paise: int
    unrealized_pnl_paise: int
    closed_trades: Sequence[Any] = ()
    pending_entries: Sequence[Any] = ()

    @classmethod
    def from_account(
        cls,
        account: PaperAccount,
        *,
        as_of: datetime | None = None,
        start_of_day_equity_paise: int | None = None,
        peak_equity_paise: int | None = None,
        daily_realized_pnl_paise: int | None = None,
        closed_trades: Sequence[Any] = (),
    ) -> Self:
        current_equity = account.equity_paise()

        if daily_realized_pnl_paise is not None:
            daily_realized = daily_realized_pnl_paise
        elif as_of is not None:
            from app.market_clock import IST

            today_date = as_of.astimezone(IST).date()
            trades_source = (
                closed_trades
                if closed_trades
                else getattr(account, "closed_trades", ())
            )
            daily_realized = sum(
                getattr(t, "net_pnl_paise", getattr(t, "realized_pnl_paise", 0))
                for t in trades_source
                if hasattr(t, "closed_at") and t.closed_at.astimezone(IST).date() == today_date
            )
        else:
            daily_realized = account.realized_net_pnl_paise

        if start_of_day_equity_paise is not None:
            sod = start_of_day_equity_paise
        elif as_of is not None:
            day_pnl = daily_realized + account.unrealized_paise()
            calculated_sod = current_equity - day_pnl
            sod = calculated_sod if calculated_sod > 0 else account.starting_capital_paise
        else:
            sod = account.starting_capital_paise

        peak_recorded = getattr(account, "peak_equity_paise", sod)
        peak = (
            peak_equity_paise
            if peak_equity_paise is not None
            else max(peak_recorded, current_equity)
        )
        trades = (
            closed_trades
            if closed_trades
            else getattr(account, "closed_trades", ())
        )
        return cls(
            equity_paise=current_equity,
            cash_paise=account.cash_paise,
            positions=dict(account.positions),
            start_of_day_equity_paise=sod,
            peak_equity_paise=peak,
            daily_realized_pnl_paise=daily_realized,
            unrealized_pnl_paise=account.unrealized_paise(),
            closed_trades=list(trades),
            pending_entries=list(getattr(account, "_pending_entries", ())),
        )


@dataclass(slots=True)
class MarketRiskState:
    """Market context passed to the risk engine."""

    now: datetime
    quote_timestamps: dict[str, datetime] = field(default_factory=dict)
    latest_prices: dict[str, Decimal] = field(default_factory=dict)
    earnings_calendar: dict[str, date] = field(default_factory=dict)
    news_scores: list[NewsScoreItem] = field(default_factory=list)
    sector_map: dict[str, str] = field(default_factory=dict)
    daily_volumes: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RiskApproval:
    """Cryptographically signed risk approval object.

    The paper broker accepts ONLY this object as authorization to execute an order.
    Carries approved size, stop loss, target, 30-second TTL expiry, and HMAC-SHA256 signature.
    """

    approval_id: str
    symbol: str
    side: Side
    quantity: int
    entry_price: Decimal
    stop_loss: Decimal
    target: Decimal
    strategy: str
    horizon: Horizon
    approved_at: datetime
    expires_at: datetime  # 30-second TTL
    risk_paise: int
    risk_pct: Decimal
    size_pct: Decimal
    signature: str
    limit_price: Decimal | None = None
    gate_results: tuple[GateResult, ...] = ()

    def is_expired(self, now: datetime) -> bool:
        return now > self.expires_at

    def to_order(self) -> EntryOrder:
        return EntryOrder(
            symbol=self.symbol,
            side=self.side,
            quantity=self.quantity,
            stop_loss=self.stop_loss,
            target=self.target,
            strategy=self.strategy,
            horizon=self.horizon,
            limit_price=self.limit_price,
            approval=self,
        )


@dataclass(frozen=True, slots=True)
class RiskRejection:
    """Structured rejection when a candidate trips one or more risk gates."""

    candidate_symbol: str
    strategy: str
    failed_gate: str
    reasons: tuple[str, ...]
    gate_results: tuple[GateResult, ...]
    ts: datetime
