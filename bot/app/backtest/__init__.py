"""Project Vantage WP-80 Backtest Engine package."""

from app.backtest.analysis import (
    analyze_trade_features,
    compare_backtest_vs_paper,
    run_parameter_sensitivity,
    run_purged_walk_forward,
)
from app.backtest.dataset import build_backtest_dataset_rows, export_backtest_bundle
from app.backtest.engine import BacktestAccountStore, BacktestEngine, build_runtime_config
from app.backtest.loader import (
    IndexedBarSource,
    PointInTimeContext,
    build_equal_weight_benchmark,
    expand_5m_bar_to_1m,
    load_bars_from_db,
    load_bars_from_parquet,
)
from app.backtest.models import (
    DEFAULT_CAPITAL_PAISE,
    BacktestConfig,
    BacktestEquityPoint,
    BacktestResult,
    BacktestSummaryData,
    BacktestTradeRecord,
    MonteCarloBand,
    MonthlyReturn,
    ParameterSensitivity,
    SensitivityPoint,
    WalkForwardFold,
    WalkForwardReport,
    dated_fee_schedule,
)
from app.backtest.store import (
    get_backtest_run_detail,
    list_backtest_runs,
    save_backtest_run,
)

__all__ = [
    "BacktestAccountStore",
    "BacktestConfig",
    "BacktestEngine",
    "BacktestEquityPoint",
    "BacktestResult",
    "BacktestSummaryData",
    "BacktestTradeRecord",
    "DEFAULT_CAPITAL_PAISE",
    "IndexedBarSource",
    "MonteCarloBand",
    "MonthlyReturn",
    "ParameterSensitivity",
    "PointInTimeContext",
    "SensitivityPoint",
    "WalkForwardFold",
    "WalkForwardReport",
    "analyze_trade_features",
    "build_backtest_dataset_rows",
    "build_equal_weight_benchmark",
    "build_runtime_config",
    "compare_backtest_vs_paper",
    "dated_fee_schedule",
    "expand_5m_bar_to_1m",
    "export_backtest_bundle",
    "get_backtest_run_detail",
    "list_backtest_runs",
    "load_bars_from_db",
    "load_bars_from_parquet",
    "run_parameter_sensitivity",
    "run_purged_walk_forward",
    "save_backtest_run",
]
