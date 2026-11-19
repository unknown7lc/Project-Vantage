"""Mean Reversion Strategy (M4).

Rules:
- Active when `strategy.mean_reversion.enabled` is True (default True).
- Trigger: RSI(14) <= `strategy.mean_reversion.rsi_oversold` (default 28).
- Confirmation: Bullish reversal candle (close > open) and price below VWAP.
- Brackets:
  - Stop loss = close - 1.5 * ATR, floor-aligned to TICK_SIZE.
  - Target = max(VWAP, close + 1.5 * (close - stop_loss)), ceil-aligned to TICK_SIZE.
- Confidence: 0.70 base, scaled up when RSI is deeply oversold (<20).
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from app.indicators import Indicators
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.paper.slippage import ceil_to_tick, floor_to_tick
from app.strategy.base import SignalCandidate

TICK_SIZE = Decimal("0.05")
ONE_HALF = Decimal("1.5")


class MeanReversionStrategy:
    name = "mean_reversion"

    def evaluate(
        self,
        symbol: str,
        ind: Indicators,
        bars_5m: Sequence[Bar],
        config: Mapping[str, Any],
    ) -> list[SignalCandidate]:
        enabled = bool(config.get("strategy.mean_reversion.enabled", True))
        if not enabled:
            return []

        rsi_oversold = Decimal(str(config.get("strategy.mean_reversion.rsi_oversold", 28)))

        if not bars_5m:
            return []

        current_bar = bars_5m[-1]

        # 1. RSI Oversold Check
        if ind.rsi > rsi_oversold:
            return []

        # 2. Bullish Reversal Candle (Buyers stepping in off lows)
        if current_bar.close <= current_bar.open:
            return []

        # 3. Must be below session VWAP for mean reversion toward VWAP
        if ind.vwap is None or current_bar.close >= ind.vwap:
            return []

        # 4. Trend filter: Avoid falling knives in steep waterfall downtrends
        # (Fast EMA > 5% below Slow EMA)
        if ind.ema_fast < ind.ema_slow * Decimal("0.95"):
            return []

        # 5. Bracket Stops & Targets
        stop_dist = ONE_HALF * ind.atr
        stop_loss = floor_to_tick(current_bar.close - stop_dist)
        if stop_loss >= current_bar.close:
            return []

        min_target = current_bar.close + ONE_HALF * (current_bar.close - stop_loss)
        target = ceil_to_tick(max(ind.vwap, min_target))

        # 5. Confidence Score
        confidence = 0.70
        if ind.rsi <= Decimal("20"):
            confidence += 0.12
        elif ind.rsi <= Decimal("25"):
            confidence += 0.07
        confidence = min(0.92, round(confidence, 2))

        swing_enabled = bool(config.get("swing.enabled", False))
        horizon = Horizon.SWING if swing_enabled else Horizon.INTRADAY

        reasons = [
            f"RSI(14) printed {ind.rsi:.1f} (oversold <= {rsi_oversold}).",
            f"Bullish 5m reversal bar closed at ₹{current_bar.close:.2f} < VWAP ₹{ind.vwap:.2f}.",
            f"ATR(14) = ₹{ind.atr:.2f}; stop at ₹{stop_loss:.2f} (1.5x ATR), target ₹{target:.2f}.",
        ]

        return [
            SignalCandidate(
                symbol=symbol,
                side=Side.BUY,
                strategy=self.name,
                stop_loss=stop_loss,
                target=target,
                confidence=confidence,
                horizon=horizon,
                reasons=reasons,
                limit_price=current_bar.close,
            )
        ]
