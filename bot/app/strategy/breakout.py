"""Trend / Breakout Momentum Strategy (M4).

Rules:
- Active when `strategy.trend_breakout.enabled` is True (default True).
- Opening filter: avoid taking new breakout entries in opening volatility window
  (`strategy.trend_breakout.opening_filter_mins`, default 30 mins -> 09:45 IST).
- Lookback window: `strategy.trend_breakout.lookback_bars` (default 20 5m bars).
- Long Trigger: 5m bar close > 20-bar Donchian high (highest high of prior N bars).
- Breakout candle confirmation: close in the top 25% of the bar's range
  ((close - low) >= 0.75 * (high - low)) to eliminate shooting stars / upper wick traps.
- Volume confirmation: current 5m volume >= mult * volume_avg (default 1.8x).
- Trend filter: EMA(9) > EMA(21) and close > VWAP.
- Brackets:
  - Stop loss buffer: stop_dist = max(TWO * ATR, candle_risk, min_stop_distance)
    where candle_risk = close - low, and
    min_stop_distance = min_stop_pct * close / 100 (default 1.0%).
  - Stop loss = floor_to_tick(close - stop_dist).
  - Target = close + 2.0 * (close - stop_loss), ceil-aligned to TICK_SIZE (2.0R).
- Confidence: 0.70 base, scaled up by volume surge and EMA separation (capped at 0.95).
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.indicators import Indicators
from app.market_clock import IST, OPEN
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.paper.slippage import ceil_to_tick, floor_to_tick
from app.strategy.base import SignalCandidate

TICK_SIZE = Decimal("0.05")
TWO = Decimal(2)


class TrendBreakoutStrategy:
    name = "trend_breakout"

    def evaluate(
        self,
        symbol: str,
        ind: Indicators,
        bars_5m: Sequence[Bar],
        config: Mapping[str, Any],
    ) -> list[SignalCandidate]:
        enabled = bool(config.get("strategy.trend_breakout.enabled", True))
        if not enabled:
            return []

        lookback = int(config.get("strategy.trend_breakout.lookback_bars", 20))
        vol_mult = Decimal(str(config.get("strategy.trend_breakout.volume_multiplier", 1.8)))

        # Need at least lookback + 1 bars (current bar + lookback prior bars)
        if len(bars_5m) < lookback + 1:
            return []

        current_bar = bars_5m[-1]

        # 0. Opening Filter: Avoid taking new breakout entries in opening volatility window
        opening_filter_mins = int(config.get("strategy.trend_breakout.opening_filter_mins", 30))
        if opening_filter_mins > 0:
            bar_ist = current_bar.ts.astimezone(IST)
            session_open_dt = datetime.combine(bar_ist.date(), OPEN, tzinfo=IST)
            min_entry_dt = session_open_dt + timedelta(minutes=opening_filter_mins)
            # 5m bar with open ts closes at bar_ist + 5m
            bar_close_dt = bar_ist + timedelta(minutes=5)
            if bar_close_dt < min_entry_dt:
                return []

        prior_bars = bars_5m[-lookback - 1 : -1]
        donchian_high = max(b.high for b in prior_bars)

        # 1. Price Breakout Trigger
        if current_bar.close <= donchian_high:
            return []

        # 1b. Breakout Candle Confirmation: Close must be in the top 25% of the bar's range
        # to ensure strong conviction and reject shooting stars / upper wick traps.
        bar_range = current_bar.high - current_bar.low
        if bar_range > Decimal("0"):
            top_quartile_floor = current_bar.low + Decimal("0.75") * bar_range
            if current_bar.close < top_quartile_floor:
                return []

        # 2. Volume Confirmation Surge
        if ind.volume_avg <= 0:
            return []
        vol_ratio = Decimal(current_bar.volume) / ind.volume_avg
        if vol_ratio < vol_mult:
            return []

        # 3. Trend & VWAP Filter
        if ind.ema_fast <= ind.ema_slow:
            return []
        if ind.vwap is not None and current_bar.close <= ind.vwap:
            return []

        # 4. Bracket Stops & Targets
        candle_risk = current_bar.close - current_bar.low
        atr_stop = TWO * ind.atr
        min_stop_pct = Decimal(str(config.get("strategy.trend_breakout.min_stop_pct", "1.0")))
        min_stop_dist = min_stop_pct * current_bar.close / Decimal("100")

        stop_dist = max(atr_stop, candle_risk, min_stop_dist)
        stop_loss = floor_to_tick(current_bar.close - stop_dist)
        if stop_loss >= current_bar.close:
            return []
        target = ceil_to_tick(current_bar.close + TWO * (current_bar.close - stop_loss))

        # 5. Confidence Score
        confidence = 0.72
        if vol_ratio >= Decimal("2.5"):
            confidence += 0.10
        elif vol_ratio >= Decimal("2.0"):
            confidence += 0.06
        if ind.close > ind.ema_fast:
            confidence += 0.05
        confidence = min(0.95, round(confidence, 2))

        swing_enabled = bool(config.get("swing.enabled", False))
        horizon = Horizon.SWING if swing_enabled else Horizon.INTRADAY

        if ind.vwap is not None:
            vwap_reason = (
                f"EMA(9) {ind.ema_fast:.2f} > EMA(21) {ind.ema_slow:.2f} "
                f"and close > VWAP ₹{ind.vwap:.2f}."
            )
        else:
            vwap_reason = f"EMA(9) {ind.ema_fast:.2f} > EMA(21) {ind.ema_slow:.2f}."

        reasons = [
            (
                f"5m bar closed at ₹{current_bar.close:.2f} (top 25% of bar range) "
                f"> {lookback}-bar Donchian high."
            ),
            f"Volume surge {float(vol_ratio):.2f}x avg vol (threshold {float(vol_mult):.2f}x).",
            vwap_reason,
            (
                f"Stop at ₹{stop_loss:.2f} (buffer ₹{stop_dist:.2f}, ATR ₹{ind.atr:.2f}), "
                f"target ₹{target:.2f} (2R)."
            ),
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
