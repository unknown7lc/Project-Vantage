"""WP-80: Pure-Python domain models for Project Vantage backtesting and walk-forward analysis.

All monetary figures (capital, equity, PnL, fees, Monte Carlo bands) are exact 64-bit integer
paise (`PAISE_PER_RUPEE = 100`). Prices are `Decimal` rupees aligned to NSE `TICK_SIZE`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from typing import Any

from app.paper.fees import FeeSchedule

DEFAULT_CAPITAL_PAISE = 10_000_000  # INR 1,00,000 matching default paper profile
NSE_FEE_CHANGE_DATE = date(2026, 3, 1)  # NSE txn charge changed 0.00297% -> 0.00307%


def dated_fee_schedule(trading_date: date) -> FeeSchedule:
    """Return historically accurate NSE Upstox FeeSchedule for `trading_date` (WP-81)."""
    if trading_date < NSE_FEE_CHANGE_DATE:
        return FeeSchedule(exchange_txn_rate=Decimal("0.0000297"))
    return FeeSchedule(exchange_txn_rate=Decimal("0.0000307"))


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Immutable specification for one backtest run."""

    name: str
    date_from: date
    date_to: date
    strategy: str = "all"  # all | trend_breakout | mean_reversion | earnings_drift
    run_id: str | None = None
    initial_capital_paise: int = DEFAULT_CAPITAL_PAISE
    slippage_bps: Decimal = Decimal("5")
    decision_timeframe: str = "5m"
    squareoff_time: time = time(15, 10)
    use_news_filter: bool = True
    use_earnings_filter: bool = True
    enforce_approval: bool = True
    symbols: tuple[str, ...] | None = None
    config_overrides: dict[str, Any] = field(default_factory=dict)
    monte_carlo_iterations: int = 1000
    monte_carlo_seed: int = 42
    fee_schedule: FeeSchedule | None = None
    profile_id: str = "backtest"
    gate_min_sharpe: float = 1.5
    gate_max_drawdown_pct: float = 12.0
    gate_min_profit_factor: float = 1.8
    gate_min_trades: int = 30

    def __post_init__(self) -> None:
        if self.date_from > self.date_to:
            raise ValueError(
                f"date_from ({self.date_from}) cannot be after date_to ({self.date_to})"
            )
        if self.initial_capital_paise <= 0:
            raise ValueError("initial_capital_paise must be positive")
        if self.slippage_bps < 0:
            raise ValueError("slippage_bps must be non-negative")
        if self.decision_timeframe not in ("1m", "5m"):
            raise ValueError(f"Unsupported decision_timeframe: {self.decision_timeframe}")
        if self.strategy not in ("all", "trend_breakout", "mean_reversion", "earnings_drift"):
            raise ValueError(f"Unsupported strategy selector: {self.strategy}")


@dataclass(frozen=True, slots=True)
class BacktestEquityPoint:
    timestamp: str  # YYYY-MM-DD
    equity_paise: int
    benchmark_paise: int
    drawdown_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "equity_paise": self.equity_paise,
            "benchmark_paise": self.benchmark_paise,
            "drawdown_pct": self.drawdown_pct,
        }


@dataclass(frozen=True, slots=True)
class MonthlyReturn:
    year: int
    month: int
    return_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "month": self.month,
            "return_pct": self.return_pct,
        }


@dataclass(frozen=True, slots=True)
class MonteCarloBand:
    step: int
    p05_paise: int
    p25_paise: int
    p50_paise: int
    p75_paise: int
    p95_paise: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "p05_paise": self.p05_paise,
            "p25_paise": self.p25_paise,
            "p50_paise": self.p50_paise,
            "p75_paise": self.p75_paise,
            "p95_paise": self.p95_paise,
        }


@dataclass(frozen=True, slots=True)
class BacktestTradeRecord:
    id: str
    symbol: str
    side: str
    quantity: int
    entry_date: str
    exit_date: str
    entry_price: str
    exit_price: str
    pnl_paise: int
    pnl_pct: float
    r_multiple: float
    exit_reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "entry_date": self.entry_date,
            "exit_date": self.exit_date,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "pnl_paise": self.pnl_paise,
            "pnl_pct": self.pnl_pct,
            "r_multiple": self.r_multiple,
            "exit_reason": self.exit_reason,
        }


@dataclass(frozen=True, slots=True)
class SensitivityPoint:
    value: float
    sharpe: float
    cagr: float
    max_dd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "sharpe": self.sharpe,
            "cagr": self.cagr,
            "max_dd": self.max_dd,
        }


@dataclass(frozen=True, slots=True)
class ParameterSensitivity:
    parameter: str
    values: list[SensitivityPoint]

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameter": self.parameter,
            "values": [v.to_dict() for v in self.values],
        }


@dataclass(frozen=True, slots=True)
class BacktestSummaryData:
    id: str
    name: str
    strategy: str
    date_from: str
    date_to: str
    initial_capital_paise: int
    final_equity_paise: int
    total_pnl_paise: int
    cagr_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown_pct: float
    profit_factor: float
    win_rate_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    expectancy_r: float
    slippage_bps: float
    taxes_and_charges_paise: int
    gates_passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "strategy": self.strategy,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "initial_capital_paise": self.initial_capital_paise,
            "final_equity_paise": self.final_equity_paise,
            "total_pnl_paise": self.total_pnl_paise,
            "cagr_pct": self.cagr_pct,
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "max_drawdown_pct": self.max_drawdown_pct,
            "profit_factor": self.profit_factor,
            "win_rate_pct": self.win_rate_pct,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "expectancy_r": self.expectancy_r,
            "slippage_bps": self.slippage_bps,
            "taxes_and_charges_paise": self.taxes_and_charges_paise,
            "gates_passed": self.gates_passed,
        }


@dataclass(slots=True)
class BacktestResult:
    """Full output of a backtest run: OpenAPI detail + ML feature dataset parity."""

    summary: BacktestSummaryData
    equity_curve: list[BacktestEquityPoint]
    monthly_returns: list[MonthlyReturn]
    monte_carlo_bands: list[MonteCarloBand]
    trade_log: list[BacktestTradeRecord]
    sensitivity: list[ParameterSensitivity] = field(default_factory=list)
    trade_features: list[dict[str, Any]] = field(default_factory=list)
    order_rows: list[dict[str, Any]] = field(default_factory=list)
    decision_rows: list[dict[str, Any]] = field(default_factory=list)
    dataset_summary: dict[str, Any] = field(default_factory=dict)
    feature_analysis: dict[str, Any] = field(default_factory=dict)
    sessions_simulated: int = 0
    bars_processed: int = 0

    def to_detail_dict(self) -> dict[str, Any]:
        """Serialize to OpenAPI BacktestDetail JSON contract."""
        return {
            **self.summary.to_dict(),
            "equity_curve": [p.to_dict() for p in self.equity_curve],
            "monthly_returns": [m.to_dict() for m in self.monthly_returns],
            "monte_carlo_bands": [b.to_dict() for b in self.monte_carlo_bands],
            "trade_log": [t.to_dict() for t in self.trade_log],
            "sensitivity": [s.to_dict() for s in self.sensitivity],
        }


@dataclass(frozen=True, slots=True)
class WalkForwardFold:
    fold_index: int
    train_from: str
    train_to: str
    test_from: str
    test_to: str
    embargo_days: int
    selected_param: dict[str, Any]
    train_sharpe: float
    train_trades: int
    test_sharpe: float
    test_cagr_pct: float
    test_max_drawdown_pct: float
    test_profit_factor: float
    test_trades: int
    test_net_pnl_paise: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "fold_index": self.fold_index,
            "train_from": self.train_from,
            "train_to": self.train_to,
            "test_from": self.test_from,
            "test_to": self.test_to,
            "embargo_days": self.embargo_days,
            "selected_param": self.selected_param,
            "train_sharpe": self.train_sharpe,
            "train_trades": self.train_trades,
            "test_sharpe": self.test_sharpe,
            "test_cagr_pct": self.test_cagr_pct,
            "test_max_drawdown_pct": self.test_max_drawdown_pct,
            "test_profit_factor": self.test_profit_factor,
            "test_trades": self.test_trades,
            "test_net_pnl_paise": self.test_net_pnl_paise,
        }


@dataclass(frozen=True, slots=True)
class WalkForwardReport:
    n_folds: int
    embargo_days: int
    parameter_name: str | None
    folds: list[WalkForwardFold]
    oos_total_trades: int
    oos_total_net_pnl_paise: int
    oos_avg_sharpe: float
    oos_worst_drawdown_pct: float
    oos_positive_folds: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_folds": self.n_folds,
            "embargo_days": self.embargo_days,
            "parameter_name": self.parameter_name,
            "folds": [f.to_dict() for f in self.folds],
            "oos_total_trades": self.oos_total_trades,
            "oos_total_net_pnl_paise": self.oos_total_net_pnl_paise,
            "oos_avg_sharpe": self.oos_avg_sharpe,
            "oos_worst_drawdown_pct": self.oos_worst_drawdown_pct,
            "oos_positive_folds": self.oos_positive_folds,
        }
