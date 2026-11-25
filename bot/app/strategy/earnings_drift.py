"""Post-Announcement Earnings Drift (PEAD) Strategy (WP-52).

Captures institutional post-earnings announcement drift when a NIFTY 50 constituent
reports a strong positive fundamental surprise and exhibits confirming intraday
accumulation (price > VWAP, EMA(9) >= EMA(21), volume surge).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.earnings.signal import EarningsSignalSnapshot
from app.indicators import Indicators
from app.market_clock import IST, OPEN
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.paper.slippage import ceil_to_tick, floor_to_tick
from app.strategy.base import SignalCandidate


class EarningsDriftStrategy:
    """Post-announcement earnings surprise drift (PEAD) strategy."""

    name = "earnings_drift"

    def __init__(
        self,
        earnings_signals: Mapping[str, EarningsSignalSnapshot] | None = None,
    ) -> None:
        self._signals: dict[str, EarningsSignalSnapshot] = (
            {k.upper(): v for k, v in earnings_signals.items()}
            if earnings_signals
            else {}
        )

    def update_signals(
        self,
        earnings_signals: Mapping[str, EarningsSignalSnapshot],
    ) -> None:
        """Refresh active post-announcement earnings drift signals."""
        self._signals = {k.upper(): v for k, v in earnings_signals.items()}

    def _lookup_signal(self, symbol: str) -> EarningsSignalSnapshot | None:
        sym = symbol.upper()
        sig = self._signals.get(sym)
        if sig is None and sym == "TMPV":
            sig = self._signals.get("TATAMOTORS")
        elif sig is None and sym == "TATAMOTORS":
            sig = self._signals.get("TMPV")
        return sig

    def evaluate(
        self,
        symbol: str,
        ind: Indicators,
        bars_5m: Sequence[Bar],
        config: Mapping[str, Any],
        *,
        earnings_signal: EarningsSignalSnapshot | None = None,
    ) -> list[SignalCandidate]:
        enabled = bool(config.get("strategy.earnings_drift.enabled", True))
        if not enabled or not bars_5m:
            return []

        sig = earnings_signal or self._lookup_signal(symbol)
        if sig is None or not sig.drift_eligible or sig.direction != "BULLISH":
            return []

        # Respect configurable window/threshold overrides if passed in runtime config
        window_days = int(config.get("strategy.earnings_drift.window_days", 5))
        min_pat_growth = float(config.get("strategy.earnings_drift.min_pat_growth_pct", 10.0))
        min_score = float(config.get("strategy.earnings_drift.min_surprise_score", 0.25))
        if sig.age_days < 0 or sig.age_days > window_days:
            return []
        if sig.surprise_score < min_score:
            return []
        if sig.yoy_pat_growth_pct < min_pat_growth and (
            sig.eps_surprise_pct is None or sig.eps_surprise_pct < 5.0
        ):
            return []

        current_bar = bars_5m[-1]
        bar_ist = current_bar.ts.astimezone(IST)
        opening_filter_mins = int(config.get("strategy.earnings_drift.opening_filter_mins", 15))
        if opening_filter_mins > 0:
            session_open_dt = datetime.combine(bar_ist.date(), OPEN, tzinfo=IST)
            if bar_ist < session_open_dt + timedelta(minutes=opening_filter_mins):
                return []

        # Technical accumulation confirmation: avoid "sell-the-news" fades
        if current_bar.close <= current_bar.open:
            return []
        if ind.vwap is not None and ind.close <= ind.vwap:
            return []
        if ind.ema_fast < ind.ema_slow:
            return []

        vol_mult = Decimal(str(config.get("strategy.earnings_drift.volume_multiplier", 1.3)))
        if ind.volume_avg is None or ind.volume_avg <= 0:
            return []
        vol_ratio = Decimal(str(current_bar.volume)) / Decimal(str(ind.volume_avg))
        if vol_ratio < vol_mult:
            return []

        # Stop-loss & 2.0R Target quantized to NSE TICK_SIZE (0.05)
        min_stop_pct = Decimal(str(config.get("strategy.trend_breakout.min_stop_pct", 1.0)))
        min_stop_dist = ind.close * min_stop_pct / Decimal("100")
        atr_dist = Decimal("1.5") * ind.atr
        candle_risk = current_bar.close - current_bar.low
        stop_dist = max(atr_dist, candle_risk, min_stop_dist)

        stop_loss = floor_to_tick(ind.close - stop_dist)
        if stop_loss >= ind.close:
            stop_loss = floor_to_tick(ind.close - min_stop_dist)
        if stop_loss <= Decimal("0"):
            return []

        risk_per_share = ind.close - stop_loss
        target = ceil_to_tick(ind.close + Decimal("2.0") * risk_per_share)

        horizon = (
            Horizon.SWING
            if bool(config.get("swing.enabled", False))
            and bool(config.get("strategy.earnings_drift.prefer_swing", True))
            else Horizon.INTRADAY
        )

        vol_bonus = min(0.08, max(0.0, float(vol_ratio - vol_mult) * 0.04))
        confidence = round(min(0.92, 0.65 + sig.surprise_score * 0.20 + vol_bonus), 2)

        reasons = [
            f"Post-earnings drift ({sig.fiscal_quarter}, T+{sig.age_days}d): "
            f"PAT YoY {sig.yoy_pat_growth_pct:+.1f}%, Rev YoY {sig.yoy_revenue_growth_pct:+.1f}%",
            f"Earnings surprise score {sig.surprise_score:+.2f} ({sig.headline_surprise})",
            f"Intraday accumulation: close ₹{ind.close:.2f} > VWAP, volume {vol_ratio:.1f}x avg",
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
                limit_price=ind.close,
            )
        ]
