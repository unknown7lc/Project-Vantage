"""Vantage Strategy Engine v1 (WP-23).

Coordinates technical strategies, streaming indicators, position sizing, and decision journaling.
Plugs into app.engine.ports.Strategy protocol.
"""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.bars import aggregate_5m, aggregate_5m_by_symbol
from app.earnings.signal import EarningsSignalSnapshot
from app.engine.ports import ProfileSpec
from app.indicators import IndicatorCalculator, Indicators
from app.paper.account import EntryOrder, PaperAccount
from app.paper.fills import Bar
from app.risk.models import MarketRiskState, NewsScoreItem
from app.strategy.base import BaseStrategy, SignalCandidate
from app.strategy.breakout import TrendBreakoutStrategy
from app.strategy.earnings_drift import EarningsDriftStrategy
from app.strategy.journal import DecisionRecord
from app.strategy.mean_reversion import MeanReversionStrategy
from app.strategy.sizing import size_and_audit

MAX_BARS_5M_HISTORY = 200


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
            EarningsDriftStrategy(),
        ]
        self.strategies: list[BaseStrategy] = list(
            strategies if strategies is not None else default_strats
        )
        self.config: dict[str, Any] = dict(config or {})
        self._calculators: dict[str, IndicatorCalculator] = defaultdict(IndicatorCalculator)
        self._bars_1m: dict[str, list[Bar]] = defaultdict(list)
        self._bars_5m: dict[str, list[Bar]] = defaultdict(list)
        self._latest_indicators: dict[str, Indicators] = {}
        self._pending_decisions: list[DecisionRecord] = []
        self._news_scores: list[NewsScoreItem] = []
        self._earnings_calendar: dict[str, date] = {}
        self._earnings_signals: dict[str, EarningsSignalSnapshot] = {}
        self._allowed_symbols: frozenset[str] | None = None

        if warmup_bars:
            self.seed_warmup(warmup_bars)

    def set_allowed_symbols(self, symbols: Collection[str] | None) -> None:
        """Restrict entry evaluations to `symbols` (None = allow all warmed-up symbols)."""
        self._allowed_symbols = None if symbols is None else frozenset(s.upper() for s in symbols)

    def update_news(self, news_scores: Sequence[NewsScoreItem]) -> None:
        """Update scored financial news feed for Gate RC-10 news shock and Signal Fusion v2."""
        self._news_scores = list(news_scores)

    def update_earnings_calendar(self, earnings_calendar: Mapping[str, date]) -> None:
        """Update corporate earnings calendar for Gate RC-09 pre-announcement blackout."""
        self._earnings_calendar = dict(earnings_calendar)

    def update_earnings_signals(
        self, earnings_signals: Mapping[str, EarningsSignalSnapshot]
    ) -> None:
        """Update post-announcement earnings drift signals for WP-52."""
        self._earnings_signals = {k.upper(): v for k, v in earnings_signals.items()}
        for strat in self.strategies:
            if isinstance(strat, EarningsDriftStrategy):
                strat.update_signals(self._earnings_signals)

    def seed_warmup(self, warmup_bars: Mapping[str, Sequence[Bar]]) -> None:
        """Seed indicator calculators and history with completed 5m bars from candles_store."""
        for symbol, bars in warmup_bars.items():
            calc = self._calculators[symbol]
            for bar in bars:
                ind = calc.update(bar)
                if ind is not None:
                    self._latest_indicators[symbol] = ind
                self._bars_5m[symbol].append(bar)
            if len(self._bars_5m[symbol]) > MAX_BARS_5M_HISTORY:
                self._bars_5m[symbol] = self._bars_5m[symbol][-MAX_BARS_5M_HISTORY:]

    def update_bars(self, bars_1m: Sequence[tuple[str, Bar]]) -> None:
        """Aggregate 1-minute bars into 5-minute bars and update streaming indicators."""
        if not bars_1m:
            return

        # 1. Direct 5m bars if already in 5m format or multi-minute batch
        direct_5m = aggregate_5m_by_symbol(bars_1m)
        for symbol, bar_5m in direct_5m:
            existing = self._bars_5m[symbol]
            if existing and bar_5m.ts <= existing[-1].ts:
                continue
            existing.append(bar_5m)
            if len(existing) > MAX_BARS_5M_HISTORY:
                self._bars_5m[symbol] = existing[-MAX_BARS_5M_HISTORY:]
            ind = self._calculators[symbol].update(bar_5m)
            if ind is not None:
                self._latest_indicators[symbol] = ind

        # 2. Buffer 1m bars for streaming 5m bucket completion across ticks
        updated_symbols: set[str] = set()
        for symbol, bar in bars_1m:
            buf = self._bars_1m[symbol]
            if buf and bar.ts <= buf[-1].ts:
                continue
            buf.append(bar)
            if len(buf) > 30:
                self._bars_1m[symbol] = buf[-30:]
            updated_symbols.add(symbol)

        for symbol in updated_symbols:
            completed_5m = aggregate_5m(self._bars_1m[symbol])
            existing = self._bars_5m[symbol]
            last_ts = existing[-1].ts if existing else None
            for bar_5m in completed_5m:
                if last_ts is not None and bar_5m.ts <= last_ts:
                    continue
                existing.append(bar_5m)
                last_ts = bar_5m.ts
                ind = self._calculators[symbol].update(bar_5m)
                if ind is not None:
                    self._latest_indicators[symbol] = ind
            if len(existing) > MAX_BARS_5M_HISTORY:
                self._bars_5m[symbol] = existing[-MAX_BARS_5M_HISTORY:]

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
        *,
        daily_realized_pnl_paise: int | None = None,
        start_of_day_equity_paise: int | None = None,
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
            # A 5-minute bar with open timestamp ind.ts closed at ind.ts + 5m
            # (the quote timestamp is as of the bar close).
            bar_5m_close = ind.ts + timedelta(minutes=5)
            latest_1m = self._bars_1m[s][-1] if self._bars_1m.get(s) else None
            bar_1m_close = (latest_1m.ts + timedelta(minutes=1)) if latest_1m else bar_5m_close
            quote_ts[s] = max(bar_5m_close, bar_1m_close)
            latest_prices[s] = ind.close
            if ind.volume_avg is not None:
                daily_vols[s] = int(ind.volume_avg)

        market_state = MarketRiskState(
            now=now,
            quote_timestamps=quote_ts,
            latest_prices=latest_prices,
            daily_volumes=daily_vols,
            news_scores=list(self._news_scores),
            earnings_calendar=dict(self._earnings_calendar),
            earnings_signals=dict(self._earnings_signals),
        )

        # Evaluate all universe symbols that have valid indicators
        for symbol, ind in sorted(self._latest_indicators.items()):
            if self._allowed_symbols is not None and symbol.upper() not in self._allowed_symbols:
                continue
            symbol_bars_5m = self._bars_5m[symbol]
            for strat in self.strategies:
                candidates: list[SignalCandidate] = strat.evaluate(
                    symbol, ind, symbol_bars_5m, self.config
                )
                for candidate in candidates:
                    order, decision = size_and_audit(
                        candidate,
                        account,
                        now,
                        self.config,
                        seq=seq,
                        market_state=market_state,
                        profile_id=profile.id,
                        daily_realized_pnl_paise=daily_realized_pnl_paise,
                        start_of_day_equity_paise=start_of_day_equity_paise,
                    )
                    seq += 1
                    self._pending_decisions.append(decision)
                    if order is not None:
                        orders.append(order)

        return orders
