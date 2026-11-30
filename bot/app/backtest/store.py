"""WP-80: Postgres persistence helpers for `backtest_runs`."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtest.models import BacktestResult
from app.models import BacktestRun


def _row_to_summary_dict(row: BacktestRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "strategy": row.strategy,
        "date_from": row.date_from.isoformat(),
        "date_to": row.date_to.isoformat(),
        "initial_capital_paise": row.initial_capital_paise,
        "final_equity_paise": row.final_equity_paise,
        "total_pnl_paise": row.total_pnl_paise,
        "cagr_pct": row.cagr_pct,
        "sharpe_ratio": row.sharpe_ratio,
        "sortino_ratio": row.sortino_ratio,
        "max_drawdown_pct": row.max_drawdown_pct,
        "profit_factor": row.profit_factor,
        "win_rate_pct": row.win_rate_pct,
        "total_trades": row.total_trades,
        "winning_trades": row.winning_trades,
        "losing_trades": row.losing_trades,
        "expectancy_r": row.expectancy_r,
        "slippage_bps": row.slippage_bps,
        "taxes_and_charges_paise": row.taxes_and_charges_paise,
        "gates_passed": row.gates_passed,
    }


def save_backtest_run(session: Session, result: BacktestResult) -> BacktestRun:
    """Persist or update a `BacktestResult` in `backtest_runs`."""
    s = result.summary
    detail_dict = result.to_detail_dict()
    analysis_dict = result.feature_analysis or None

    existing = session.get(BacktestRun, s.id)
    if existing is not None:
        existing.name = s.name
        existing.strategy = s.strategy
        existing.date_from = date.fromisoformat(s.date_from)
        existing.date_to = date.fromisoformat(s.date_to)
        existing.initial_capital_paise = s.initial_capital_paise
        existing.final_equity_paise = s.final_equity_paise
        existing.total_pnl_paise = s.total_pnl_paise
        existing.cagr_pct = s.cagr_pct
        existing.sharpe_ratio = s.sharpe_ratio
        existing.sortino_ratio = s.sortino_ratio
        existing.max_drawdown_pct = s.max_drawdown_pct
        existing.profit_factor = s.profit_factor
        existing.win_rate_pct = s.win_rate_pct
        existing.total_trades = s.total_trades
        existing.winning_trades = s.winning_trades
        existing.losing_trades = s.losing_trades
        existing.expectancy_r = s.expectancy_r
        existing.slippage_bps = s.slippage_bps
        existing.taxes_and_charges_paise = s.taxes_and_charges_paise
        existing.gates_passed = s.gates_passed
        existing.detail_json = detail_dict
        existing.analysis_json = analysis_dict
        session.flush()
        return existing

    row = BacktestRun(
        id=s.id,
        name=s.name,
        strategy=s.strategy,
        date_from=date.fromisoformat(s.date_from),
        date_to=date.fromisoformat(s.date_to),
        initial_capital_paise=s.initial_capital_paise,
        final_equity_paise=s.final_equity_paise,
        total_pnl_paise=s.total_pnl_paise,
        cagr_pct=s.cagr_pct,
        sharpe_ratio=s.sharpe_ratio,
        sortino_ratio=s.sortino_ratio,
        max_drawdown_pct=s.max_drawdown_pct,
        profit_factor=s.profit_factor,
        win_rate_pct=s.win_rate_pct,
        total_trades=s.total_trades,
        winning_trades=s.winning_trades,
        losing_trades=s.losing_trades,
        expectancy_r=s.expectancy_r,
        slippage_bps=s.slippage_bps,
        taxes_and_charges_paise=s.taxes_and_charges_paise,
        gates_passed=s.gates_passed,
        detail_json=detail_dict,
        analysis_json=analysis_dict,
    )
    session.add(row)
    session.flush()
    return row


def list_backtest_runs(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    """Return ordered list of `BacktestSummary` dicts, newest first."""
    q = (
        select(BacktestRun)
        .order_by(BacktestRun.created_at.desc(), BacktestRun.id.desc())
        .limit(limit)
    )
    return [_row_to_summary_dict(row) for row in session.scalars(q)]


def get_backtest_run_detail(session: Session, run_id: str) -> dict[str, Any] | None:
    """Return full `BacktestDetail` dict for `run_id`, or None if absent."""
    row = session.get(BacktestRun, run_id)
    if row is None:
        return None
    detail = dict(row.detail_json) if isinstance(row.detail_json, dict) else {}
    return {
        **_row_to_summary_dict(row),
        "equity_curve": detail.get("equity_curve", []),
        "monthly_returns": detail.get("monthly_returns", []),
        "monte_carlo_bands": detail.get("monte_carlo_bands", []),
        "trade_log": detail.get("trade_log", []),
        "sensitivity": detail.get("sensitivity", []),
    }
