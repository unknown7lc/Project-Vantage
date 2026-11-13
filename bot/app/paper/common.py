"""Shared vocabulary and money helpers for the paper-trading core.

Money is integer paise; prices are Decimal rupees with at most two decimals (the same
convention as app/models.py); rates are Decimal fractions (0.001 means 0.1%).
"""

from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Self

PAISE_PER_RUPEE = 100
TICK_SIZE = Decimal("0.05")  # NSE equity tick size


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"

    @property
    def opposite(self) -> Self:
        return type(self).SELL if self is type(self).BUY else type(self).BUY


class Horizon(StrEnum):
    INTRADAY = "INTRADAY"
    SWING = "SWING"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_LOSS = "STOP_LOSS"


class ExitReason(StrEnum):
    TARGET_HIT = "TARGET_HIT"
    STOP_LOSS = "STOP_LOSS"
    MANUAL_SQUAREOFF = "MANUAL_SQUAREOFF"
    EOD_SQUAREOFF = "EOD_SQUAREOFF"
    TIME_STOP = "TIME_STOP"
    MAX_HOLD = "MAX_HOLD"


def round_half_up(value: Decimal) -> int:
    """Round a Decimal to a whole number, halves away from zero (2.5 becomes 3)."""
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def turnover_paise(price: Decimal, quantity: int) -> int:
    """Exact traded value in paise. Rejects prices finer than one paisa."""
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    paise = price * quantity * PAISE_PER_RUPEE
    if paise != paise.to_integral_value():
        raise ValueError(f"price {price} has sub-paisa precision")
    return int(paise)