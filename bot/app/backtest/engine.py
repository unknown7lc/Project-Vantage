"""WP-80: Production-parity backtest runner built directly on `app.engine.tick.run_tick`.

Uses the exact production code path:
- `run_tick` (bar cursor, settled_bars, 1m -> 5m bar aggregation, trailing/break-even stops,
  90m stagnation TIME_STOP, EOD square-off, stale intraday cleanup)
- `VantageStrategyV1` (TrendBreakout, MeanReversion, EarningsDrift, Signal Fusion v2)
- `RiskEngine` + HMAC-signed `RiskApproval`
- `PaperAccount` + `PaperBroker` + Upstox dated `FeeSchedule` & `SlippageModel`
"""

from __future__ import annotations

import copy
import time as py_time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.backtest.analysis import analyze_trade_features
from app.backtest.data_prep import is_historical_trading_day, nifty50_members_on
from app.backtest.dataset import build_backtest_dataset_rows
from app.backtest.loader import (
    IndexedBarSource,
    PointInTimeContext,
    build_equal_weight_benchmark,
)
from app.backtest.metrics import (
    compute_cagr_pct,
    compute_daily_returns,
    compute_max_drawdown_pct,
    compute_monte_carlo_bands,
    compute_monthly_returns,
    compute_profit_factor,
    compute_sharpe_ratio,
    compute_sortino_ratio,
    evaluate_gates_passed,
)
from app.backtest.models import (
    BacktestConfig,
    BacktestEquityPoint,
    BacktestResult,
    BacktestSummaryData,
    ParameterSensitivity,
    dated_fee_schedule,
)
from app.config_seed import CONFIG_SEED
from app.engine.ports import ProfileSpec, ProfileTickResult
from app.engine.tick import EngineSettings, run_tick
from app.paper.account import PaperAccount
from app.paper.accounting import ClosedTrade
from app.paper.common import ExitReason, Horizon, OrderType
from app.paper.fills import Bar, FillModel
from app.paper.slippage import SlippageModel
from app.risk.sectors import get_symbol_sector
from app.strategy.engine import VantageStrategyV1
from app.strategy.journal import DecisionRecord

ONE_MINUTE = timedelta(minutes=1)


class BacktestAccountStore:
    """High-speed in-memory AccountStore recording full trade, order & decision history."""

    def __init__(self, profile_id: str, *, verify_deepcopy: bool = False) -> None:
        self.profile_id = profile_id
        self.verify_deepcopy = verify_deepcopy
        self.states: dict[str, dict[str, Any]] = {}
        self.closed_trades: list[ClosedTrade] = []
        self.decisions: list[DecisionRecord] = []
        self._orders_by_key: dict[str, dict[str, Any]] = {}
        self._order_sequence: list[str] = []

    def _order_key(self, raw_id: int) -> str:
        return f"bt_{self.profile_id}_{raw_id}"

    def load(self, profile_id: str) -> dict[str, Any] | None:
        state = self.states.get(profile_id)
        if state is None:
            return None
        return copy.deepcopy(state) if self.verify_deepcopy else state

    def save(self, profile_id: str, state: dict[str, Any], result: ProfileTickResult) -> None:
        self.states[profile_id] = state

        for sub in result.submitted:
            okey = self._order_key(sub.order_id)
            row = {
                "order_id": okey,
                "profile_id": profile_id,
                "position_id": None,
                "symbol": sub.order.symbol,
                "sector": get_symbol_sector(sub.order.symbol),
                "side": sub.order.side.value,
                "order_type": sub.order.order_type.value,
                "quantity": sub.order.quantity,
                "price": f"{(sub.order.limit_price or sub.order.stop_loss):.2f}",
                "trigger_price": None,
                "status": "PENDING",
                "strategy": sub.order.strategy,
                "horizon": sub.order.horizon.value,
                "mode": "BACKTEST",
                "placed_at": sub.ts.astimezone(UTC).isoformat(),
                "filled_at": None,
                "filled_price": None,
                "slippage_bps": None,
                "fees_paise": 0,
                "reject_reason": None,
            }
            self._orders_by_key[okey] = row
            self._order_sequence.append(okey)

        for req in result.exit_requests:
            okey = self._order_key(req.order_id)
            row = {
                "order_id": okey,
                "profile_id": profile_id,
                "position_id": f"{profile_id}_{req.position_id}",
                "symbol": req.symbol,
                "sector": get_symbol_sector(req.symbol),
                "side": "SELL",
                "order_type": OrderType.MARKET.value,
                "quantity": req.quantity,
                "price": "0.00",
                "trigger_price": None,
                "status": "PENDING",
                "strategy": req.reason.value,
                "horizon": Horizon.INTRADAY.value,
                "mode": "BACKTEST",
                "placed_at": req.ts.astimezone(UTC).isoformat(),
                "filled_at": None,
                "filled_price": None,
                "slippage_bps": None,
                "fees_paise": 0,
                "reject_reason": None,
            }
            self._orders_by_key[okey] = row
            self._order_sequence.append(okey)

        for cid in result.cancelled_order_ids:
            existing = self._orders_by_key.get(self._order_key(cid))
            if existing is not None and existing["status"] == "PENDING":
                existing["status"] = "CANCELLED"

        for event in result.events:
            okey = self._order_key(event.order_id)
            pos_str = f"{profile_id}_{event.position_id}" if event.position_id is not None else None
            fees_total = event.fees.total if event.fees is not None else 0
            filled_px_str = f"{event.fill_price:.2f}" if event.fill_price is not None else None
            slip_val = float(event.slippage_bps) if event.slippage_bps is not None else None
            filled_at_iso = (
                event.ts.astimezone(UTC).isoformat() if event.status == "FILLED" else None
            )

            existing = self._orders_by_key.get(okey)
            if existing is not None:
                existing["status"] = event.status
                existing["position_id"] = pos_str
                existing["filled_at"] = filled_at_iso
                existing["filled_price"] = filled_px_str
                existing["slippage_bps"] = slip_val
                existing["fees_paise"] = fees_total
                existing["reject_reason"] = event.reject_reason
                if (
                    event.fill_price is not None
                    and existing["order_type"] == OrderType.MARKET.value
                ):
                    existing["price"] = f"{event.fill_price:.2f}"
                if event.trade is not None:
                    existing["strategy"] = event.trade.strategy
                    existing["horizon"] = event.trade.horizon.value
            else:
                # Synthetic stop-loss or target LIMIT exit emitted by PaperAccount.on_bar
                strat_name = (
                    event.trade.strategy
                    if event.trade is not None
                    else (
                        event.exit_reason.value
                        if event.exit_reason is not None
                        else ExitReason.STOP_LOSS.value
                    )
                )
                horizon_val = (
                    event.trade.horizon.value
                    if event.trade is not None
                    else Horizon.INTRADAY.value
                )
                row = {
                    "order_id": okey,
                    "profile_id": profile_id,
                    "position_id": pos_str,
                    "symbol": event.symbol,
                    "sector": get_symbol_sector(event.symbol),
                    "side": event.side.value,
                    "order_type": event.order_type.value,
                    "quantity": event.quantity,
                    "price": filled_px_str or "0.00",
                    "trigger_price": (
                        filled_px_str if event.order_type == OrderType.STOP_LOSS else None
                    ),
                    "status": event.status,
                    "strategy": strat_name,
                    "horizon": horizon_val,
                    "mode": "BACKTEST",
                    "placed_at": event.ts.astimezone(UTC).isoformat(),
                    "filled_at": filled_at_iso,
                    "filled_price": filled_px_str,
                    "slippage_bps": slip_val,
                    "fees_paise": fees_total,
                    "reject_reason": event.reject_reason,
                }
                self._orders_by_key[okey] = row
                self._order_sequence.append(okey)

            if event.trade is not None:
                self.closed_trades.append(event.trade)

        for dec in result.decisions:
            if isinstance(dec, DecisionRecord):
                self.decisions.append(dec)

    @property
    def order_rows(self) -> list[dict[str, Any]]:
        return [self._orders_by_key[k] for k in self._order_sequence]


def build_runtime_config(config: BacktestConfig) -> dict[str, Any]:
    """Build deterministic runtime config map matching `CONFIG_SEED` + `config_overrides`."""
    runtime_cfg: dict[str, Any] = {entry["key"]: entry["default"] for entry in CONFIG_SEED}
    runtime_cfg.update(config.config_overrides)

    runtime_cfg["execution.slippage_model_bps"] = float(config.slippage_bps)
    runtime_cfg["intraday.squareoff_time"] = config.squareoff_time.strftime("%H:%M")
    runtime_cfg["strategy.decision_timeframe"] = config.decision_timeframe

    if config.strategy != "all":
        runtime_cfg["strategy.trend_breakout.enabled"] = config.strategy == "trend_breakout"
        runtime_cfg["strategy.mean_reversion.enabled"] = config.strategy == "mean_reversion"
        runtime_cfg["strategy.earnings_drift.enabled"] = config.strategy == "earnings_drift"

    if not config.use_news_filter:
        runtime_cfg["strategy.fusion.veto_on_negative_news"] = False

    if not config.use_earnings_filter:
        runtime_cfg["strategy.fusion.veto_on_negative_earnings"] = False

    return runtime_cfg


class BacktestEngine:
    """Executes deterministic historical replays using production `run_tick` & strategy code."""

    def run(
        self,
        config: BacktestConfig,
        bar_source: IndexedBarSource,
        *,
        warmup_bars: Mapping[str, Sequence[Bar]] | None = None,
        context: PointInTimeContext | None = None,
        benchmark_equity_by_date: Mapping[date, int] | None = None,
        sensitivity: Sequence[ParameterSensitivity] | None = None,
        analyze_features: bool = True,
        membership_fn: Callable[[date], frozenset[str]] | None = None,
        enforce_survivorship: bool = False,
    ) -> BacktestResult:
        """Run complete bar-by-bar backtest over `[config.date_from, config.date_to]`."""
        trading_dates = [
            d
            for d in bar_source.trading_dates
            if config.date_from <= d <= config.date_to and is_historical_trading_day(d)
        ]
        universe = (
            frozenset(s.upper() for s in config.symbols)
            if config.symbols is not None
            else frozenset(bar_source.symbols)
        )
        active_membership_fn = (
            membership_fn
            if membership_fn is not None
            else (nifty50_members_on if enforce_survivorship else None)
        )

        runtime_cfg = build_runtime_config(config)
        strategy = VantageStrategyV1(config=runtime_cfg, warmup_bars=warmup_bars)
        store = BacktestAccountStore(config.profile_id)
        spec = ProfileSpec(
            id=config.profile_id,
            starting_capital_paise=config.initial_capital_paise,
        )
        fill_model = FillModel(slippage=SlippageModel(config.slippage_bps))

        news_lookback_hours = int(runtime_cfg.get("strategy.fusion.news_lookback_hours", 24))
        drift_max_days = max(10, int(runtime_cfg.get("strategy.earnings_drift.window_days", 5)))

        if benchmark_equity_by_date is None:
            daily_closes = bar_source.daily_close_map(config.date_from, config.date_to)
            filtered_closes: dict[date, dict[str, Any]] = {}
            for d_close, day_map in daily_closes.items():
                allowed_on_day = (
                    universe & active_membership_fn(d_close)
                    if active_membership_fn is not None
                    else universe
                )
                filtered_closes[d_close] = {
                    sym: px for sym, px in day_map.items() if sym in allowed_on_day
                }
            bench_map = build_equal_weight_benchmark(filtered_closes, config.initial_capital_paise)
        else:
            bench_map = dict(benchmark_equity_by_date)

        equity_curve: list[BacktestEquityPoint] = []
        peak_equity = config.initial_capital_paise
        bars_processed = 0
        latest_equity = config.initial_capital_paise
        latest_fees = 0

        for d in trading_dates:
            if active_membership_fn is not None:
                strategy.set_allowed_symbols(universe & active_membership_fn(d))
            fee_sched = config.fee_schedule or dated_fee_schedule(d)
            engine_settings = EngineSettings(
                squareoff_time=config.squareoff_time,
                slippage_bps=config.slippage_bps,
                decision_timeframe=config.decision_timeframe,
                enforce_approval=config.enforce_approval,
                fee_schedule=fee_sched,
            )

            if context is not None:
                if config.use_earnings_filter:
                    strategy.update_earnings_calendar(context.earnings_calendar_at(d))
                    strategy.update_earnings_signals(
                        context.earnings_signals_at(d, max_window_days=drift_max_days)
                    )
                else:
                    strategy.update_earnings_calendar({})
                    strategy.update_earnings_signals({})

            minutes = bar_source.session_minutes(d)
            for bar_ts in minutes:
                now = bar_ts + ONE_MINUTE
                if context is not None:
                    if config.use_news_filter:
                        strategy.update_news(
                            context.news_at(now, lookback_hours=news_lookback_hours)
                        )
                    else:
                        strategy.update_news([])

                tick_res = run_tick(
                    now,
                    profiles=[spec],
                    settings=engine_settings,
                    halted=False,
                    bars=bar_source,
                    store=store,
                    strategy=strategy,
                    universe=None,
                )
                for p_res in tick_res.profiles:
                    bars_processed += p_res.bars_processed

            raw_state = store.states.get(config.profile_id)
            if raw_state is not None:
                acct = PaperAccount.from_snapshot(
                    raw_state["account"],
                    fill_model=fill_model,
                    fee_schedule=fee_sched,
                )
                latest_equity = acct.equity_paise()
                latest_fees = acct.total_fees_paise
            if latest_equity > peak_equity:
                peak_equity = latest_equity
            dd_pct = (
                round(((latest_equity - peak_equity) / peak_equity) * 100.0, 2)
                if peak_equity > 0
                else 0.0
            )
            bench_val = bench_map.get(d, config.initial_capital_paise)
            equity_curve.append(
                BacktestEquityPoint(
                    timestamp=d.isoformat(),
                    equity_paise=latest_equity,
                    benchmark_paise=bench_val,
                    drawdown_pct=dd_pct,
                )
            )

        # Build merged 5m bar history (warmup + simulated bars) for feature & excursion parity
        sim_5m = bar_source.build_5m_bars_by_symbol(
            date_from=config.date_from,
            date_to=config.date_to,
        )
        all_5m: dict[str, list[Bar]] = {}
        symbols_seen = set(sim_5m.keys()) | (set(warmup_bars.keys()) if warmup_bars else set())
        for sym in symbols_seen:
            by_ts: dict[datetime, Bar] = {}
            if warmup_bars and sym in warmup_bars:
                for b in warmup_bars[sym]:
                    by_ts[b.ts] = b
            for b in sim_5m.get(sym, ()):
                by_ts[b.ts] = b
            all_5m[sym] = [by_ts[ts] for ts in sorted(by_ts)]

        trade_features, decision_rows, api_trades, dataset_summary = build_backtest_dataset_rows(
            profile_id=config.profile_id,
            closed_trades=store.closed_trades,
            order_rows=store.order_rows,
            decisions=store.decisions,
            bars_5m_by_symbol=all_5m,
        )

        feature_analysis = (
            analyze_trade_features(trade_features, decision_rows) if analyze_features else {}
        )

        trade_pnls = [t.net_pnl_paise for t in store.closed_trades]
        total_trades = len(trade_pnls)
        winning_trades = sum(1 for p in trade_pnls if p > 0)
        losing_trades = total_trades - winning_trades
        win_rate_pct = round((winning_trades / total_trades) * 100.0, 2) if total_trades else 0.0
        expectancy_r = (
            round(sum(float(t.r_multiple) for t in store.closed_trades) / total_trades, 2)
            if total_trades
            else 0.0
        )

        daily_returns = compute_daily_returns(equity_curve)
        cagr_pct = compute_cagr_pct(
            config.initial_capital_paise,
            latest_equity,
            config.date_from,
            config.date_to,
        )
        sharpe = compute_sharpe_ratio(daily_returns)
        sortino = compute_sortino_ratio(daily_returns)
        max_dd = compute_max_drawdown_pct(equity_curve)
        profit_factor = compute_profit_factor(trade_pnls)
        monthly_returns = compute_monthly_returns(equity_curve, config.initial_capital_paise)
        monte_carlo_bands = compute_monte_carlo_bands(
            trade_pnls,
            config.initial_capital_paise,
            iterations=config.monte_carlo_iterations,
            seed=config.monte_carlo_seed,
        )
        gates_passed = evaluate_gates_passed(
            sharpe_ratio=sharpe,
            max_drawdown_pct=max_dd,
            profit_factor=profit_factor,
            total_trades=total_trades,
            min_sharpe=config.gate_min_sharpe,
            max_drawdown_limit_pct=config.gate_max_drawdown_pct,
            min_profit_factor=config.gate_min_profit_factor,
            min_trades=config.gate_min_trades,
        )

        run_id = config.run_id or f"bt_{config.strategy}_{int(py_time.time() * 1000)}"
        summary = BacktestSummaryData(
            id=run_id,
            name=config.name,
            strategy=config.strategy,
            date_from=config.date_from.isoformat(),
            date_to=config.date_to.isoformat(),
            initial_capital_paise=config.initial_capital_paise,
            final_equity_paise=latest_equity,
            total_pnl_paise=latest_equity - config.initial_capital_paise,
            cagr_pct=cagr_pct,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            max_drawdown_pct=max_dd,
            profit_factor=profit_factor,
            win_rate_pct=win_rate_pct,
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            expectancy_r=expectancy_r,
            slippage_bps=float(config.slippage_bps),
            taxes_and_charges_paise=latest_fees,
            gates_passed=gates_passed,
        )

        return BacktestResult(
            summary=summary,
            equity_curve=equity_curve,
            monthly_returns=monthly_returns,
            monte_carlo_bands=monte_carlo_bands,
            trade_log=api_trades,
            sensitivity=list(sensitivity or ()),
            trade_features=trade_features,
            order_rows=store.order_rows,
            decision_rows=decision_rows,
            dataset_summary=dataset_summary,
            feature_analysis=feature_analysis,
            sessions_simulated=len(trading_dates),
            bars_processed=bars_processed,
        )
