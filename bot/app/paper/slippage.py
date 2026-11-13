"""Adverse slippage for paper fills.

A market-style fill (market order, stop trigger) executes worse than its reference price: buys
pay more, sells receive less. The result is snapped to the NSE tick in the unfavourable
direction, so slippage can never help the trade.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from app.paper.common import TICK_SIZE, Side

BPS_DIVISOR = Decimal(10_000)
_PRICE_QUANTUM = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class SlippageModel:
    """Slippage in basis points of the reference price, per fill (5 means 0.05%)."""

    bps: Decimal = Decimal("5")

    def __post_init__(self) -> None:
        if self.bps < 0:
            raise ValueError("slippage bps must not be negative")


def ceil_to_tick(price: Decimal) -> Decimal:
    ticks = (price / TICK_SIZE).to_integral_value(rounding=ROUND_CEILING)
    return (ticks * TICK_SIZE).quantize(_PRICE_QUANTUM)


def floor_to_tick(price: Decimal) -> Decimal:
    ticks = (price / TICK_SIZE).to_integral_value(rounding=ROUND_FLOOR)
    return (ticks * TICK_SIZE).quantize(_PRICE_QUANTUM)


def adverse_price(side: Side, reference: Decimal, model: SlippageModel) -> Decimal:
    """The fill price after slippage: higher for a buy, lower for a sell, on the tick grid."""
    if reference <= 0:
        raise ValueError("reference price must be positive")
    move = reference * model.bps / BPS_DIVISOR
    if side is Side.BUY:
        return ceil_to_tick(reference + move)
    return max(floor_to_tick(reference - move), TICK_SIZE)


def slippage_bps(side: Side, reference: Decimal, fill: Decimal) -> Decimal:
    """Realised adverse slippage in bps (positive means worse than the reference), 2 decimals."""
    adverse = (fill - reference) if side is Side.BUY else (reference - fill)
    return (adverse / reference * BPS_DIVISOR).quantize(_PRICE_QUANTUM, rounding=ROUND_HALF_UP)