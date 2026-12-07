"""WP-82: Multi-strategy backtest suite, ablations, carry comparison & walk-forward orchestrator.

Pure-Python orchestration module (zero SQLAlchemy, FastAPI, or network dependencies).
Coordinates `BacktestEngine`, `run_parameter_sensitivity`, `run_purged_walk_forward`, and
`analyze_trade_features` across strategies, D-020 carry-to-swing vs square-off, D-023 friction
sweeps, and news/earnings/survivorship ablations.
"""

from __future__ import annotations

import multiprocessing
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Any

from app.backtest.analysis import (
    _with_param_override,
    run_purged_walk_forward,
)
from app.backtest.engine import BacktestEngine
from app.backtest.loader import IndexedBarSource, PointInTimeContext
from app.backtest.models import (
    BacktestConfig,
    BacktestResult,
    ParameterSensitivity,
    SensitivityPoint,
)
from app.paper.fills import Bar

DEFAULT_STRATEGIES: tuple[str, ...] = (
    "all",
    "trend_breakout",
    "mean_reversion",
    "earnings_drift",
)
DEFAULT_SLIPPAGE_SWEEP: tuple[float, ...] = (0.0, 5.0, 10.0, 15.0)
DEFAULT_PARAM_SWEEPS: dict[str, tuple[float, ...]] = {
    "strategy.trend_breakout.volume_multiplier": (1.4, 1.8, 2.2),
    "strategy.mean_reversion.rsi_oversold": (22.0, 25.0, 30.0),
}


def _default_param_sweeps() -> dict[str, tuple[float, ...]]:
    return dict(DEFAULT_PARAM_SWEEPS)


def _fmt_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    return f"{sign}INR {abs(paise) / 100:,.2f}"


@dataclass(frozen=True, slots=True)
class WP82SuiteConfig:
    """Configuration for a complete WP-82 validation suite."""

    base_config: BacktestConfig
    strategies: tuple[str, ...] = DEFAULT_STRATEGIES
    include_carry_comparison: bool = True
    include_ablations: bool = True
    slippage_bps_values: tuple[float, ...] = DEFAULT_SLIPPAGE_SWEEP
    parameter_sweeps: dict[str, tuple[float, ...]] = field(default_factory=_default_param_sweeps)
    walk_forward_folds: int = 4
    embargo_days: int = 5
    enforce_survivorship: bool = True
    max_workers: int = 1


@dataclass(slots=True)
class WP82SuiteReport:
    """Structured output of a WP-82 multi-strategy validation run."""

    generated_at: str
    date_from: str
    date_to: str
    enforce_survivorship: bool
    headline_summary: dict[str, Any]
    strategy_runs: dict[str, dict[str, Any]]
    carry_comparison: dict[str, dict[str, Any]]
    ablations: dict[str, dict[str, Any]]
    slippage_sensitivity: dict[str, Any]
    parameter_sensitivities: list[dict[str, Any]]
    walk_forward: dict[str, Any] | None
    feature_analysis: dict[str, Any]
    dataset_summary: dict[str, Any]
    primary_result: BacktestResult | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "enforce_survivorship": self.enforce_survivorship,
            "headline_summary": self.headline_summary,
            "strategy_runs": self.strategy_runs,
            "carry_comparison": self.carry_comparison,
            "ablations": self.ablations,
            "slippage_sensitivity": self.slippage_sensitivity,
            "parameter_sensitivities": self.parameter_sensitivities,
            "walk_forward": self.walk_forward,
            "feature_analysis": self.feature_analysis,
            "dataset_summary": self.dataset_summary,
        }


def _serialize_sensitivity(sens: ParameterSensitivity) -> dict[str, Any]:
    return {
        "parameter": sens.parameter,
        "values": [
            {
                "value": p.value,
                "sharpe": p.sharpe,
                "cagr": p.cagr,
                "max_dd": p.max_dd,
            }
            for p in sens.values
        ],
    }


_FORK_CTX: dict[str, Any] = {}


def _run_suite_job(
    job: tuple[str, str, BacktestConfig, bool, bool, float | None],
) -> tuple[str, str, Any, float | None]:
    kind, key, cfg, enforce_surv, is_primary, param_val = job
    engine = BacktestEngine()
    res = engine.run(
        cfg,
        _FORK_CTX["bar_source"],
        warmup_bars=_FORK_CTX["warmup_bars"],
        context=_FORK_CTX["context"],
        analyze_features=is_primary,
        membership_fn=_FORK_CTX["membership_fn"],
        enforce_survivorship=enforce_surv,
    )
    if is_primary:
        return kind, key, res, param_val
    if kind in ("slippage", "param"):
        pt = SensitivityPoint(
            value=float(param_val or 0.0),
            sharpe=res.summary.sharpe_ratio,
            cagr=res.summary.cagr_pct,
            max_dd=res.summary.max_drawdown_pct,
        )
        return kind, key, pt, param_val
    return kind, key, res.summary.to_dict(), param_val


def run_wp82_suite(
    suite_config: WP82SuiteConfig,
    bar_source: IndexedBarSource,
    *,
    warmup_bars: Mapping[str, Sequence[Bar]] | None = None,
    context: PointInTimeContext | None = None,
    membership_fn: Callable[[date], frozenset[str]] | None = None,
) -> WP82SuiteReport:
    """Execute the full WP-82 backtest matrix, sensitivity sweeps, ablations & walk-forward."""
    base = suite_config.base_config
    if not suite_config.strategies:
        raise ValueError("WP82SuiteConfig.strategies cannot be empty")

    jobs: list[tuple[str, str, BacktestConfig, bool, bool, float | None]] = []
    primary_idx: int | None = None
    for idx, strat in enumerate(suite_config.strategies):
        if strat == "all":
            primary_idx = idx
            break
    if primary_idx is None:
        primary_idx = 0

    for idx, strat in enumerate(suite_config.strategies):
        is_primary = idx == primary_idx
        cfg = replace(
            base,
            run_id=base.run_id if strat == "all" else None,
            strategy=strat,
            name=f"{base.name} [{strat}]",
            monte_carlo_iterations=base.monte_carlo_iterations if is_primary else 0,
        )
        jobs.append(("strategy", strat, cfg, suite_config.enforce_survivorship, is_primary, None))

    # D-020: Intraday mandatory square-off vs carry-to-swing comparison
    if suite_config.include_carry_comparison:
        carry_overrides = dict(base.config_overrides)
        carry_overrides["intraday.carry_to_swing_enabled"] = True
        carry_overrides["swing.enabled"] = True
        carry_cfg = replace(
            base,
            run_id=None,
            strategy="all",
            name=f"{base.name} [carry_to_swing]",
            config_overrides=carry_overrides,
            monte_carlo_iterations=0,
        )
        jobs.append(
            ("carry", "carry_to_swing", carry_cfg, suite_config.enforce_survivorship, False, None)
        )

    # Filter & survivorship ablations
    if suite_config.include_ablations:
        if base.use_news_filter:
            no_news_cfg = replace(
                base,
                run_id=None,
                strategy="all",
                name=f"{base.name} [no_news_filter]",
                use_news_filter=False,
                monte_carlo_iterations=0,
            )
            jobs.append(
                (
                    "ablation",
                    "no_news_filter",
                    no_news_cfg,
                    suite_config.enforce_survivorship,
                    False,
                    None,
                )
            )
        if base.use_earnings_filter:
            no_earn_cfg = replace(
                base,
                run_id=None,
                strategy="all",
                name=f"{base.name} [no_earnings_filter]",
                use_earnings_filter=False,
                monte_carlo_iterations=0,
            )
            jobs.append(
                (
                    "ablation",
                    "no_earnings_filter",
                    no_earn_cfg,
                    suite_config.enforce_survivorship,
                    False,
                    None,
                )
            )
        if suite_config.enforce_survivorship:
            no_surv_cfg = replace(
                base,
                run_id=None,
                strategy="all",
                name=f"{base.name} [no_survivorship]",
                monte_carlo_iterations=0,
            )
            jobs.append(("ablation", "no_survivorship", no_surv_cfg, False, False, None))

    # D-023: Slippage friction sensitivity
    for val in suite_config.slippage_bps_values:
        slip_base = _with_param_override(
            replace(base, strategy="all"), "execution.slippage_model_bps", val
        )
        s_cfg = replace(
            slip_base,
            monte_carlo_iterations=0,
            name=f"{base.name} [execution.slippage_model_bps={val}]",
        )
        jobs.append(
            (
                "slippage",
                "execution.slippage_model_bps",
                s_cfg,
                suite_config.enforce_survivorship,
                False,
                float(val),
            )
        )

    # Parameter sensitivities
    for param_name, vals in suite_config.parameter_sweeps.items():
        for val in vals:
            p_cfg = replace(
                _with_param_override(replace(base, strategy="all"), param_name, val),
                monte_carlo_iterations=0,
                name=f"{base.name} [{param_name}={val}]",
            )
            jobs.append(
                (
                    "param",
                    param_name,
                    p_cfg,
                    suite_config.enforce_survivorship,
                    False,
                    float(val),
                )
            )

    _FORK_CTX["bar_source"] = bar_source
    _FORK_CTX["warmup_bars"] = warmup_bars
    _FORK_CTX["context"] = context
    _FORK_CTX["membership_fn"] = membership_fn

    try:
        use_fork = (
            suite_config.max_workers > 1
            and len(jobs) > 1
            and "fork" in multiprocessing.get_all_start_methods()
        )
        if use_fork:
            mp_ctx = multiprocessing.get_context("fork")
            with ProcessPoolExecutor(
                max_workers=min(suite_config.max_workers, len(jobs)),
                mp_context=mp_ctx,
            ) as pool:
                outcomes = list(pool.map(_run_suite_job, jobs))
        else:
            outcomes = [_run_suite_job(j) for j in jobs]
    finally:
        _FORK_CTX.clear()

    strategy_runs: dict[str, dict[str, Any]] = {}
    primary_result: BacktestResult | None = None
    carry_comparison: dict[str, dict[str, Any]] = {}
    ablations: dict[str, dict[str, Any]] = {}
    slip_pts: list[SensitivityPoint] = []
    param_pts: dict[str, list[SensitivityPoint]] = {}

    for kind, key, payload, _ in outcomes:
        if kind == "strategy":
            if isinstance(payload, BacktestResult):
                primary_result = payload
                strategy_runs[key] = payload.summary.to_dict()
            else:
                strategy_runs[key] = payload
        elif kind == "carry":
            carry_comparison[key] = payload
        elif kind == "ablation":
            ablations[key] = payload
        elif kind == "slippage":
            slip_pts.append(payload)
        elif kind == "param":
            param_pts.setdefault(key, []).append(payload)

    assert primary_result is not None
    headline_summary = primary_result.summary.to_dict()
    if suite_config.include_carry_comparison:
        carry_comparison = {
            "intraday_squareoff": headline_summary,
            **carry_comparison,
        }

    slippage_sens_dict = _serialize_sensitivity(
        ParameterSensitivity(parameter="execution.slippage_model_bps", values=slip_pts)
    )
    param_sensitivities = [
        _serialize_sensitivity(ParameterSensitivity(parameter=p_name, values=pts))
        for p_name, pts in param_pts.items()
    ]

    # Purged chronological walk-forward validation
    walk_forward_dict: dict[str, Any] | None = None
    if suite_config.walk_forward_folds > 0:
        try:
            wf = run_purged_walk_forward(
                replace(base, strategy="all"),
                bar_source,
                n_folds=suite_config.walk_forward_folds,
                embargo_days=suite_config.embargo_days,
                warmup_bars=warmup_bars,
                context=context,
                membership_fn=membership_fn,
                enforce_survivorship=suite_config.enforce_survivorship,
            )
            walk_forward_dict = wf.to_dict()
        except ValueError as exc:
            walk_forward_dict = {"status": "skipped", "reason": str(exc)}

    return WP82SuiteReport(
        generated_at=datetime.now(UTC).isoformat(),
        date_from=base.date_from.isoformat(),
        date_to=base.date_to.isoformat(),
        enforce_survivorship=suite_config.enforce_survivorship,
        headline_summary=headline_summary,
        strategy_runs=strategy_runs,
        carry_comparison=carry_comparison,
        ablations=ablations,
        slippage_sensitivity=slippage_sens_dict,
        parameter_sensitivities=param_sensitivities,
        walk_forward=walk_forward_dict,
        feature_analysis=primary_result.feature_analysis,
        dataset_summary=primary_result.dataset_summary,
        primary_result=primary_result,
    )


def format_wp82_markdown(report: WP82SuiteReport | Mapping[str, Any]) -> str:
    """Render a structured Markdown scorecard for a WP-82 validation suite."""
    data = report.to_dict() if isinstance(report, WP82SuiteReport) else dict(report)
    h = data["headline_summary"]
    lines = [
        f"# Project Vantage — WP-82 Backtest Suite ({data['date_from']} to {data['date_to']})",
        "",
        (
            f"- **Survivorship Enforced:** `{data['enforce_survivorship']}` | "
            f"**Gates Passed (Headline):** `{h['gates_passed']}`"
        ),
        (
            f"- **Headline (`all`):** Capital `{_fmt_inr(h['initial_capital_paise'])}` -> "
            f"`{_fmt_inr(h['final_equity_paise'])}` | Net `{_fmt_inr(h['total_pnl_paise'])}` | "
            f"CAGR `{h['cagr_pct']:+.2f}%` | Sharpe `{h['sharpe_ratio']:.2f}` | "
            f"MaxDD `{h['max_drawdown_pct']:.2f}%` | PF `{h['profit_factor']:.2f}` | "
            f"Trades `{h['total_trades']}`"
        ),
        "",
        "## Strategy Matrix",
        "| Strategy | Trades | Win % | Net PnL | CAGR % | Sharpe | MaxDD % | PF |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for strat, s in data.get("strategy_runs", {}).items():
        lines.append(
            f"| `{strat}` | {s['total_trades']} | {s['win_rate_pct']:.2f}% | "
            f"{_fmt_inr(s['total_pnl_paise'])} | {s['cagr_pct']:+.2f}% | "
            f"{s['sharpe_ratio']:.2f} | {s['max_drawdown_pct']:.2f}% | "
            f"{s['profit_factor']:.2f} |"
        )

    carry = data.get("carry_comparison", {})
    if carry:
        lines.extend(
            [
                "",
                "## Intraday Square-Off vs Carry-to-Swing (D-020)",
                "| Mode | Trades | Win % | Net PnL | Sharpe | MaxDD % | PF |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for mode, s in carry.items():
            lines.append(
                f"| `{mode}` | {s['total_trades']} | {s['win_rate_pct']:.2f}% | "
                f"{_fmt_inr(s['total_pnl_paise'])} | {s['sharpe_ratio']:.2f} | "
                f"{s['max_drawdown_pct']:.2f}% | {s['profit_factor']:.2f} |"
            )

    ablations = data.get("ablations", {})
    if ablations:
        lines.extend(
            [
                "",
                "## Filter & Survivorship Ablations",
                "| Variant | Trades | Win % | Net PnL | Sharpe | MaxDD % | PF |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for name, s in ablations.items():
            lines.append(
                f"| `{name}` | {s['total_trades']} | {s['win_rate_pct']:.2f}% | "
                f"{_fmt_inr(s['total_pnl_paise'])} | {s['sharpe_ratio']:.2f} | "
                f"{s['max_drawdown_pct']:.2f}% | {s['profit_factor']:.2f} |"
            )

    slip = data.get("slippage_sensitivity", {})
    if slip.get("values"):
        lines.extend(
            [
                "",
                "## Friction Sensitivity (`execution.slippage_model_bps`, D-023)",
                "| Slippage (bps) | Sharpe | CAGR % | MaxDD % |",
                "| ---: | ---: | ---: | ---: |",
            ]
        )
        for pt in slip["values"]:
            lines.append(
                f"| {pt['value']:.1f} | {pt['sharpe']:.2f} | "
                f"{pt['cagr']:+.2f}% | {pt['max_dd']:.2f}% |"
            )

    for ps in data.get("parameter_sensitivities", []):
        lines.extend(
            [
                "",
                f"## Parameter Sensitivity (`{ps['parameter']}`)",
                "| Value | Sharpe | CAGR % | MaxDD % |",
                "| ---: | ---: | ---: | ---: |",
            ]
        )
        for pt in ps.get("values", []):
            lines.append(
                f"| {pt['value']} | {pt['sharpe']:.2f} | "
                f"{pt['cagr']:+.2f}% | {pt['max_dd']:.2f}% |"
            )

    wf = data.get("walk_forward")
    lines.extend(["", "## Purged Walk-Forward Validation"])
    if not wf:
        lines.append("- Not executed.")
    elif wf.get("status") == "skipped":
        lines.append(f"- Skipped: {wf.get('reason', 'insufficient sessions')}")
    else:
        lines.append(
            f"- **Folds:** {wf['n_folds']} (embargo={wf['embargo_days']}d) | "
            f"**OOS Trades:** {wf['oos_total_trades']} | "
            f"**OOS Avg Sharpe:** {wf['oos_avg_sharpe']} | "
            f"**OOS Worst DD:** {wf['oos_worst_drawdown_pct']}% | "
            f"**OOS Net PnL:** {_fmt_inr(wf['oos_total_net_pnl_paise'])}"
        )

    fa = data.get("feature_analysis", {})
    mm = fa.get("walk_forward_meta_model", {})
    if mm:
        lines.extend(
            [
                "",
                "## Layer-2 Meta-Model Advisory",
                f"- **Status:** `{mm.get('status', 'unknown')}`",
            ]
        )
        if mm.get("oos_accuracy") is not None:
            lines.append(
                f"- **OOS Accuracy:** {mm['oos_accuracy']} | "
                f"**OOS Precision (Filtered):** {mm.get('oos_filtered_precision')}"
            )

    return "\n".join(lines)
