"""WP-22 position accounting: opening, closing (whole or partial), P&L and R-multiples.

Pure bookkeeping on frozen dataclasses. Fees are computed by the caller (see fees.py) and passed
in as paise. One position per symbol and horizon; positions are only reduced or closed, never
added to, so entry price and bracket stay simple.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.paper.common import ExitReason, Horizon, Side, round_half_up, turnover_paise

_R_QUANTUM = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Position:
    """An open position. `side` BUY is long, SELL is short; `quantity` is always positive.

    `entry_fees_paise` is the part of the entry fees not yet attributed to a closed trade.
    `initial_stop_loss` never changes, so R-multiples survive a trailing `stop_loss`.
    """

    id: int
    symbol: str
    side: Side
    quantity: int
    entry_price: Decimal
    stop_loss: Decimal
    target: Decimal
    initial_stop_loss: Decimal
    strategy: str
    horizon: Horizon
    opened_at: datetime
    entry_fees_paise: int


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    """The closed part of a position. All money is in paise; fees cover entry share plus exit."""

    position_id: int
    symbol: str
    side: Side
    quantity: int
    entry_price: Decimal
    exit_price: Decimal
    opened_at: datetime
    closed_at: datetime
    strategy: str
    horizon: Horizon
    exit_reason: ExitReason
    gross_pnl_paise: int
    fees_paise: int
    net_pnl_paise: int
    r_multiple: Decimal


def _require_aware(ts: datetime, name: str) -> None:
    if ts.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware")


def open_position(
    *,
    position_id: int,
    symbol: str,
    side: Side,
    quantity: int,
    entry_price: Decimal,
    stop_loss: Decimal,
    target: Decimal,
    strategy: str,
    horizon: Horizon,
    opened_at: datetime,
    entry_fees_paise: int,
) -> Position:
    """Create a position from an entry fill. The stop and target must bracket the fill price."""
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if entry_fees_paise < 0:
        raise ValueError("fees must not be negative")
    if min(entry_price, stop_loss, target) <= 0:
        raise ValueError("entry, stop and target must be positive")
    for price in (entry_price, stop_loss, target):
        turnover_paise(price, 1)  # rejects prices finer than one paisa
    _require_aware(opened_at, "opened_at")
    if side is Side.BUY:
        bracketed = stop_loss < entry_price < target
    else:
        bracketed = target < entry_price < stop_loss
    if not bracketed:
        raise ValueError(
            f"stop {stop_loss} and target {target} do not bracket entry {entry_price} "
            f"for a {side.value} position"
        )
    return Position(
        id=position_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target=target,
        initial_stop_loss=stop_loss,
        strategy=strategy,
        horizon=horizon,
        opened_at=opened_at,
        entry_fees_paise=entry_fees_paise,
    )


def close_position(
    position: Position,
    *,
    quantity: int,
    exit_price: Decimal,
    exit_fees_paise: int,
    closed_at: datetime,
    reason: ExitReason,
) -> tuple[ClosedTrade, Position | None]:
    """Close `quantity` shares. Returns the closed trade and the remaining position (or None).

    Entry fees are attributed in proportion to the quantity closed; the final close takes
    whatever is left, so the shares of entry fees always add up exactly.
    """
    if not 0 < quantity <= position.quantity:
        raise ValueError(f"cannot close {quantity} of {position.quantity} shares")
    if exit_fees_paise < 0:
        raise ValueError("fees must not be negative")
    if exit_price <= 0:
        raise ValueError("exit price must be positive")
    _require_aware(closed_at, "closed_at")

    entry_value = turnover_paise(position.entry_price, quantity)
    exit_value = turnover_paise(exit_price, quantity)
    gross = exit_value - entry_value if position.side is Side.BUY else entry_value - exit_value

    if quantity == position.quantity:
        entry_fees = position.entry_fees_paise
    else:
        entry_fees = round_half_up(
            Decimal(position.entry_fees_paise) * quantity / position.quantity
        )
    fees = entry_fees + exit_fees_paise
    net = gross - fees

    risk = turnover_paise(abs(position.entry_price - position.initial_stop_loss), quantity)
    r_multiple = (Decimal(net) / Decimal(risk)).quantize(_R_QUANTUM, rounding=ROUND_HALF_UP)

    trade = ClosedTrade(
        position_id=position.id,
        symbol=position.symbol,
        side=position.side,
        quantity=quantity,
        entry_price=position.entry_price,
        exit_price=exit_price,
        opened_at=position.opened_at,
        closed_at=closed_at,
        strategy=position.strategy,
        horizon=position.horizon,
        exit_reason=reason,
        gross_pnl_paise=gross,
        fees_paise=fees,
        net_pnl_paise=net,
        r_multiple=r_multiple,
    )
    if quantity == position.quantity:
        return trade, None
    remaining = replace(
        position,
        quantity=position.quantity - quantity,
        entry_fees_paise=position.entry_fees_paise - entry_fees,
    )
    return trade, remaining


def market_value_paise(position: Position, mark: Decimal) -> int:
    """Signed market value at `mark`: positive for a long, negative for a short."""
    value = turnover_paise(mark, position.quantity)
    return value if position.side is Side.BUY else -value


def unrealized_pnl_paise(position: Position, mark: Decimal) -> int:
    """Gross mark-to-market P&L (before exit fees; entry fees are already in the account)."""
    entry_value = turnover_paise(position.entry_price, position.quantity)
    mark_value = turnover_paise(mark, position.quantity)
    return mark_value - entry_value if position.side is Side.BUY else entry_value - mark_value