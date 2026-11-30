"""WP-80: Pure-Python performance metrics, monthly heatmap, and Monte Carlo resampling.

Zero external numerical libraries (no numpy/scipy) to keep Railway container RSS <= 250 MB.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from app.backtest.models import (
    BacktestEquityPoint,
    MonteCarloBand,
    MonthlyReturn,
)

TRADING_DAYS_PER_YEAR = 252


def compute_cagr_pct(
    initial_paise: int,
    final_paise: int,
    date_from: date,
    date_to: date,
) -> float:
    """Compound annual growth rate (%) over [date_from, date_to]."""
    if initial_paise <= 0 or final_paise <= 0:
        return -100.0 if final_paise <= 0 else 0.0
    calendar_days = max(1, (date_to - date_from).days)
    years = max(calendar_days / 365.25, 1.0 / 365.25)
    total_return = final_paise / initial_paise
    if years < 0.05:
        # Avoid explosive annualization on tiny 1-14 day smoke tests; report simple % return
        return round((total_return - 1.0) * 100.0, 2)
    cagr = (total_return ** (1.0 / years)) - 1.0
    return round(cagr * 100.0, 2)


def compute_daily_returns(equity_points: Sequence[BacktestEquityPoint]) -> list[float]:
    """Compute day-over-day fractional equity returns."""
    if len(equity_points) < 2:
        return []
    out: list[float] = []
    for i in range(1, len(equity_points)):
        prev_eq = equity_points[i - 1].equity_paise
        curr_eq = equity_points[i].equity_paise
        if prev_eq > 0:
            out.append((curr_eq - prev_eq) / prev_eq)
    return out


def compute_sharpe_ratio(
    daily_returns: Sequence[float],
    risk_free_annual: float = 0.0,
) -> float:
    """Annualized Sharpe ratio from daily returns."""
    n = len(daily_returns)
    if n < 2:
        return 0.0
    rf_daily = risk_free_annual / TRADING_DAYS_PER_YEAR
    excess = [r - rf_daily for r in daily_returns]
    mean_ex = sum(excess) / n
    var = sum((r - mean_ex) ** 2 for r in excess) / (n - 1)
    std = math.sqrt(var)
    if std <= 1e-12:
        return 0.0
    return round((mean_ex / std) * math.sqrt(TRADING_DAYS_PER_YEAR), 2)


def compute_sortino_ratio(
    daily_returns: Sequence[float],
    risk_free_annual: float = 0.0,
) -> float:
    """Annualized Sortino ratio using downside deviation below daily target."""
    n = len(daily_returns)
    if n < 2:
        return 0.0
    rf_daily = risk_free_annual / TRADING_DAYS_PER_YEAR
    excess = [r - rf_daily for r in daily_returns]
    mean_ex = sum(excess) / n
    downside_sq = [min(0.0, r) ** 2 for r in excess]
    downside_dev = math.sqrt(sum(downside_sq) / n)
    if downside_dev <= 1e-12:
        return (
            round(min(9.99, mean_ex * TRADING_DAYS_PER_YEAR * 10.0), 2)
            if mean_ex > 0
            else 0.0
        )
    return round((mean_ex / downside_dev) * math.sqrt(TRADING_DAYS_PER_YEAR), 2)


def compute_max_drawdown_pct(equity_points: Sequence[BacktestEquityPoint]) -> float:
    """Return worst peak-to-trough drawdown as a negative percentage (e.g. -7.8)."""
    if not equity_points:
        return 0.0
    return round(min(p.drawdown_pct for p in equity_points), 2)


def compute_profit_factor(trade_pnls_paise: Sequence[int]) -> float:
    """Ratio of sum of winning trade net PnLs to absolute sum of losing trade net PnLs."""
    gross_wins = sum(p for p in trade_pnls_paise if p > 0)
    gross_losses = abs(sum(p for p in trade_pnls_paise if p < 0))
    if gross_losses == 0:
        return 9.99 if gross_wins > 0 else 0.0
    return round(gross_wins / gross_losses, 2)


def compute_monthly_returns(
    equity_points: Sequence[BacktestEquityPoint],
    initial_capital_paise: int,
) -> list[MonthlyReturn]:
    """Compute calendar-month compound return % from daily equity points."""
    if not equity_points:
        return []

    by_month: dict[tuple[int, int], list[BacktestEquityPoint]] = defaultdict(list)
    for pt in equity_points:
        d = date.fromisoformat(pt.timestamp)
        by_month[(d.year, d.month)].append(pt)

    out: list[MonthlyReturn] = []
    prev_end_equity = initial_capital_paise
    for year, month in sorted(by_month.keys()):
        pts = by_month[(year, month)]
        end_equity = pts[-1].equity_paise
        if prev_end_equity > 0:
            ret_pct = round(((end_equity - prev_end_equity) / prev_end_equity) * 100.0, 2)
        else:
            ret_pct = 0.0
        out.append(MonthlyReturn(year=year, month=month, return_pct=ret_pct))
        prev_end_equity = end_equity
    return out


def _percentile(sorted_vals: Sequence[int], pct: float) -> int:
    if not sorted_vals:
        return 0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return sorted_vals[int(k)]
    frac = k - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def compute_monte_carlo_bands(
    trade_pnls_paise: Sequence[int],
    initial_capital_paise: int,
    *,
    iterations: int = 1000,
    seed: int = 42,
    max_points: int = 20,
) -> list[MonteCarloBand]:
    """Deterministic seeded bootstrap resampling of trade PnLs across `iterations` paths."""
    n_trades = len(trade_pnls_paise)
    if n_trades == 0 or iterations <= 0:
        return [
            MonteCarloBand(
                step=0,
                p05_paise=initial_capital_paise,
                p25_paise=initial_capital_paise,
                p50_paise=initial_capital_paise,
                p75_paise=initial_capital_paise,
                p95_paise=initial_capital_paise,
            )
        ]

    # Sample evenly spaced checkpoints from step 0 to n_trades
    if n_trades <= max_points:
        checkpoints = list(range(0, n_trades + 1))
    else:
        step_size = n_trades / max_points
        checkpoints = sorted({0, n_trades, *(round(i * step_size) for i in range(1, max_points))})

    checkpoint_set = set(checkpoints)
    samples_by_step: dict[int, list[int]] = {cp: [] for cp in checkpoints}

    rng = random.Random(seed)  # noqa: S311 - deterministic scientific bootstrap simulation
    pnls = list(trade_pnls_paise)

    for _ in range(iterations):
        eq = initial_capital_paise
        if 0 in checkpoint_set:
            samples_by_step[0].append(eq)
        for step_idx in range(1, n_trades + 1):
            eq = max(0, eq + rng.choice(pnls))
            if step_idx in checkpoint_set:
                samples_by_step[step_idx].append(eq)

    bands: list[MonteCarloBand] = []
    for cp in checkpoints:
        vals = sorted(samples_by_step[cp])
        bands.append(
            MonteCarloBand(
                step=cp,
                p05_paise=_percentile(vals, 5),
                p25_paise=_percentile(vals, 25),
                p50_paise=_percentile(vals, 50),
                p75_paise=_percentile(vals, 75),
                p95_paise=_percentile(vals, 95),
            )
        )
    return bands


def evaluate_gates_passed(
    *,
    sharpe_ratio: float,
    max_drawdown_pct: float,
    profit_factor: float,
    total_trades: int,
    min_sharpe: float = 1.5,
    max_drawdown_limit_pct: float = 12.0,
    min_profit_factor: float = 1.8,
    min_trades: int = 30,
) -> bool:
    """Evaluate Phase 7 Backtest Go/No-Go baseline gates (matching BacktestView.tsx)."""
    return (
        sharpe_ratio >= min_sharpe
        and abs(max_drawdown_pct) <= max_drawdown_limit_pct
        and profit_factor >= min_profit_factor
        and total_trades >= min_trades
    )
