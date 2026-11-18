"""Vantage Strategy Engine v1 (WP-23).

Coordinates technical strategies, streaming indicators, position sizing, and decision journaling.
Plugs into app.engine.ports.Strategy protocol.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.bars import aggregate_5m_by_symbol
from app.engine.ports import ProfileSpec
from app.indicators import IndicatorCalculator, Indicators
from app.paper.account import EntryOrder, PaperAccount
from app.paper.fills import Bar
from app.risk.models import MarketRiskState
from app.strategy.base import BaseStrategy, SignalCandidate
from app.strategy.breakout import TrendBreakoutStrategy
from app.strategy.journal import DecisionRecord
from app.strategy.mean_reversion import MeanReversionStrategy
from app.strategy.sizing import size_and_audit


class VantageStrategyV1:
    """Production strategy orchestrator implementing ports.Strategy."""

    def __init__(
        self,
        strategies: Sequence[BaseStrategy] | None = None,
        config: Mapping[str, Any] | None = None,
        warmup_bars: Mapping[str, Sequence[Bar]] | None = None,
    ) -> None:
        default_strats: list[BaseStrategy] = [
            TrendBreakoutStrategy(),
            MeanReversionStrategy(),
        ]
        self.strategies: list[BaseStrategy] = list(
            strategies if strategies is not None else default_strats
        )
        self.config: dict[str, Any] = dict(config or {})
        self._calculators: dict[str, IndicatorCalculator] = defaultdict(IndicatorCalculator)
        self._bars_5m: dict[str, list[Bar]] = defaultdict(list)
        self._latest_indicators: dict[str, Indicators] = {}
        self._pending_decisions: list[DecisionRecord] = []

        if warmup_bars:
            self.seed_warmup(warmup_bars)

    def seed_warmup(self, warmup_bars: Mapping[str, Sequence[Bar]]) -> None:
        """Seed indicator calculators and history with completed 5m bars from candles_store."""
        for symbol, bars in warmup_bars.items():
            calc = self._calculators[symbol]
            for bar in bars:
                ind = calc.update(bar)
                if ind is not None:
                    self._latest_indicators[symbol] = ind
                self._bars_5m[symbol].append(bar)

    def update_bars(self, bars_1m: Sequence[tuple[str, Bar]]) -> None:
        """Aggregate 1-minute bars into 5-minute bars and update streaming indicators."""
        bars_5m = aggregate_5m_by_symbol(bars_1m)
        for symbol, bar_5m in bars_5m:
            existing = self._bars_5m[symbol]
            if existing and bar_5m.ts <= existing[-1].ts:
                continue  # already processed or older
            existing.append(bar_5m)
            ind = self._calculators[symbol].update(bar_5m)
            if ind is not None:
                self._latest_indicators[symbol] = ind

    def drain_decisions(self) -> list[DecisionRecord]:
        """Return and clear accumulated decision journal records."""
        out = self._pending_decisions
        self._pending_decisions = []
        return out

    def decide(
        self,
        now: datetime,
        profile: ProfileSpec,
        account: PaperAccount,
        bars: Sequence[tuple[str, Bar]],
    ) -> list[EntryOrder]:
        """Evaluate strategies on decision marks and return approved entry orders."""
        self.update_bars(bars)

        orders: list[EntryOrder] = []
        seq = 1

        # Populate real market risk state from latest indicators and bars
        quote_ts: dict[str, datetime] = {}
        latest_prices: dict[str, Decimal] = {}
        daily_vols: dict[str, int] = {}
        for s, ind in self._latest_indicators.items():
            quote_ts[s] = ind.ts
            latest_prices[s] = ind.close
            if ind.volume_avg is not None:
                daily_vols[s] = int(ind.volume_avg)

        market_state = MarketRiskState(
            now=now,
            quote_timestamps=quote_ts,
            latest_prices=latest_prices,
            daily_volumes=daily_vols,
        )

        # Evaluate all universe symbols that have valid indicators
        for symbol, ind in sorted(self._latest_indicators.items()):
            symbol_bars_5m = self._bars_5m[symbol]
            for strat in self.strategies:
                candidates: list[SignalCandidate] = strat.evaluate(
                    symbol, ind, symbol_bars_5m, self.config
                )
                for candidate in candidates:
                    order, decision = size_and_audit(
                        candidate, account, now, self.config, seq=seq, market_state=market_state
                    )
                    seq += 1
                    self._pending_decisions.append(decision)
                    if order is not None:
                        orders.append(order)

        return orders
