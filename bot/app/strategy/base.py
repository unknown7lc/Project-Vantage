"""Protocols and dataclasses for trading strategies."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from app.indicators import Indicators
from app.paper.common import Horizon, Side
from app.paper.fills import Bar


@dataclass(frozen=True, slots=True)
class SignalCandidate:
    """Raw trading signal emitted by a strategy rule before sizing and risk gates."""

    symbol: str
    side: Side
    strategy: str
    stop_loss: Decimal
    target: Decimal
    confidence: float
    horizon: Horizon
    reasons: list[str] = field(default_factory=list)
    limit_price: Decimal | None = None


class BaseStrategy(Protocol):
    """Protocol for a deterministic trading strategy rule."""

    @property
    def name(self) -> str:
        ...

    def evaluate(
        self,
        symbol: str,
        ind: Indicators,
        bars_5m: Sequence[Bar],
        config: Mapping[str, Any],
    ) -> list[SignalCandidate]:
        """Evaluate technical indicators and recent 5m bars for entry signals."""
        ...
