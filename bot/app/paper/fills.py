"""Paper fill rules, evaluated against one 1-minute bar.

Rules (all deliberately pessimistic):
- A decision made on a 5-minute close is executed on the NEXT bar, never on the bar that
  produced it, so there is no lookahead. The caller passes that next bar.
- Market orders fill at the bar open with adverse slippage.
- Limit orders fill at the limit, or at the open if the bar opens through it (price improvement).
  By default the bar must trade one tick beyond the limit; merely touching it does not fill.
  Limit fills carry no slippage.
- Stop orders trigger when the bar trades at or through the trigger, fill at the trigger (or at
  the open if the bar gaps through it), then take adverse slippage like a market order.
- A bracket (stop and target) that is hit on one bar exits at the stop, unless the bar gapped
  open through the target and not through the stop.
- Fills are whole-order. Volume participation caps are not modelled.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from app.paper.common import TICK_SIZE, ExitReason, Side
from app.paper.slippage import SlippageModel, adverse_price, slippage_bps

_ZERO_BPS = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class Bar:
    """One OHLCV bar. `ts` is the bar open time and must be timezone-aware."""

    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int = 0

    def __post_init__(self) -> None:
        if self.ts.tzinfo is None:
            raise ValueError("bar timestamp must be timezone-aware")
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close):
            raise ValueError(f"inconsistent OHLC at {self.ts.isoformat()}")


@dataclass(frozen=True, slots=True)
class FillModel:
    slippage: SlippageModel = field(default_factory=SlippageModel)
    limit_requires_trade_through: bool = True


@dataclass(frozen=True, slots=True)
class Fill:
    price: Decimal
    slippage_bps: Decimal


@dataclass(frozen=True, slots=True)
class BracketHit:
    reason: ExitReason
    fill: Fill


def _slipped(side: Side, reference: Decimal, model: FillModel) -> Fill:
    price = adverse_price(side, reference, model.slippage)
    return Fill(price=price, slippage_bps=slippage_bps(side, reference, price))


def fill_market(side: Side, bar: Bar, model: FillModel) -> Fill:
    """Market order executed on `bar`: the open, with adverse slippage."""
    return _slipped(side, bar.open, model)


def try_fill_limit(side: Side, limit: Decimal, bar: Bar, model: FillModel) -> Fill | None:
    """Resting limit order: a fill, or None if this bar does not reach it."""
    through = TICK_SIZE if model.limit_requires_trade_through else Decimal(0)
    if side is Side.BUY:
        if bar.open <= limit:
            return Fill(price=bar.open, slippage_bps=_ZERO_BPS)
        if bar.low <= limit - through:
            return Fill(price=limit, slippage_bps=_ZERO_BPS)
        return None
    if bar.open >= limit:
        return Fill(price=bar.open, slippage_bps=_ZERO_BPS)
    if bar.high >= limit + through:
        return Fill(price=limit, slippage_bps=_ZERO_BPS)
    return None


def try_fill_stop(side: Side, trigger: Decimal, bar: Bar, model: FillModel) -> Fill | None:
    """Stop-market order. A SELL stop triggers on the way down, a BUY stop on the way up."""
    if side is Side.SELL:
        if bar.low > trigger:
            return None
        reference = bar.open if bar.open <= trigger else trigger
    else:
        if bar.high < trigger:
            return None
        reference = bar.open if bar.open >= trigger else trigger
    return _slipped(side, reference, model)


def _gapped_through_stop(exit_side: Side, stop: Decimal, open_: Decimal) -> bool:
    return open_ <= stop if exit_side is Side.SELL else open_ >= stop


def _gapped_through_target(exit_side: Side, target: Decimal, open_: Decimal) -> bool:
    return open_ >= target if exit_side is Side.SELL else open_ <= target


def evaluate_bracket(
    position_side: Side, stop: Decimal, target: Decimal, bar: Bar, model: FillModel
) -> BracketHit | None:
    """Check an open position's stop and target against a bar; None if neither is reached."""
    exit_side = position_side.opposite
    stop_fill = try_fill_stop(exit_side, stop, bar, model)
    target_fill = try_fill_limit(exit_side, target, bar, model)
    if stop_fill is not None and target_fill is not None:
        target_first = _gapped_through_target(
            exit_side, target, bar.open
        ) and not _gapped_through_stop(exit_side, stop, bar.open)
        if target_first:
            return BracketHit(ExitReason.TARGET_HIT, target_fill)
        return BracketHit(ExitReason.STOP_LOSS, stop_fill)
    if stop_fill is not None:
        return BracketHit(ExitReason.STOP_LOSS, stop_fill)
    if target_fill is not None:
        return BracketHit(ExitReason.TARGET_HIT, target_fill)
    return None