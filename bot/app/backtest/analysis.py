"""WP-80 / WP-82 / WP-84: Parameter sensitivity, purged walk-forward, and ML feature analysis.

Implements:
1. `run_parameter_sensitivity`: sweeps any config key or slippage across candidate values.
2. `run_purged_walk_forward`: strict chronological rolling/expanding walk-forward splits with
   an embargo gap between `train_to` and `test_from` (zero future leakage).
3. `analyze_trade_features`: two-layer offline learning suite on zero-lookahead `TRADE_COLUMNS`:
   - Layer 1: Segmented diagnostic calibration (MAE/MFE stop/target efficiency, RSI/volume/
     VWAP/ATR/EMA-spread buckets, counterfactual blocked signal breakdown).
   - Layer 2: Purged chronological out-of-sample L2 logistic meta-labeling model predicting
     whether a deterministic signal wins net of fees (guarded against small sample sizes).
4. `compare_backtest_vs_paper`: WP-84 parity check between overlapping backtest & paper dates.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.backtest.loader import IndexedBarSource, PointInTimeContext
from app.backtest.models import (
    BacktestConfig,
    ParameterSensitivity,
    SensitivityPoint,
    WalkForwardFold,
    WalkForwardReport,
)
from app.paper.fills import Bar

META_NUMERIC_FEATURES: tuple[str, ...] = (
    "entry_ema_spread_pct",
    "entry_rsi_14",
    "entry_atr_pct",
    "entry_dist_from_vwap_pct",
    "entry_volume_ratio",
    "decision_confidence",
)
MIN_META_MODEL_SAMPLES = 40
PURGE_TRADES_GAP = 5


def _slice_warmup_5m(
    warmup_bars: Mapping[str, Sequence[Bar]] | None,
    bar_source: IndexedBarSource,
    cutoff_date: date,
) -> dict[str, list[Bar]]:
    """Build 5m warm-up bars strictly prior to `cutoff_date` from existing warmup + prior bars."""
    merged: dict[str, list[Bar]] = defaultdict(list)
    if warmup_bars:
        for sym, bars in warmup_bars.items():
            for b in bars:
                merged[sym].append(b)

    prior_end = cutoff_date - timedelta(days=1)
    if bar_source.trading_dates and bar_source.trading_dates[0] <= prior_end:
        prior_5m = bar_source.build_5m_bars_by_symbol(date_to=prior_end)
        for sym, bars in prior_5m.items():
            existing = {b.ts for b in merged[sym]}
            for b in bars:
                if b.ts not in existing:
                    merged[sym].append(b)

    out: dict[str, list[Bar]] = {}
    for sym, bars in merged.items():
        bars.sort(key=lambda b: b.ts)
        out[sym] = bars[-150:]
    return out


def _with_param_override(
    config: BacktestConfig,
    parameter: str,
    value: float | int,
) -> BacktestConfig:
    overrides = dict(config.config_overrides)
    overrides[parameter] = value
    slippage = (
        Decimal(str(value))
        if parameter == "execution.slippage_model_bps"
        else config.slippage_bps
    )
    return replace(
        config,
        run_id=None,
        slippage_bps=slippage,
        config_overrides=overrides,
    )


def run_parameter_sensitivity(
    base_config: BacktestConfig,
    bar_source: IndexedBarSource,
    parameter: str,
    values: Sequence[float | int],
    *,
    warmup_bars: Mapping[str, Sequence[Bar]] | None = None,
    context: PointInTimeContext | None = None,
    membership_fn: Callable[[date], frozenset[str]] | None = None,
    enforce_survivorship: bool = False,
) -> ParameterSensitivity:
    """Evaluate `base_config` across every candidate value of `parameter`."""
    from app.backtest.engine import BacktestEngine

    engine = BacktestEngine()
    points: list[SensitivityPoint] = []
    for val in values:
        cfg = _with_param_override(base_config, parameter, val)
        cfg = replace(cfg, monte_carlo_iterations=0, name=f"{base_config.name} [{parameter}={val}]")
        res = engine.run(
            cfg,
            bar_source,
            warmup_bars=warmup_bars,
            context=context,
            analyze_features=False,
            membership_fn=membership_fn,
            enforce_survivorship=enforce_survivorship,
        )
        points.append(
            SensitivityPoint(
                value=float(val),
                sharpe=res.summary.sharpe_ratio,
                cagr=res.summary.cagr_pct,
                max_dd=res.summary.max_drawdown_pct,
            )
        )
    return ParameterSensitivity(parameter=parameter, values=points)


def run_purged_walk_forward(
    base_config: BacktestConfig,
    bar_source: IndexedBarSource,
    *,
    n_folds: int = 3,
    embargo_days: int = 5,
    train_ratio: float = 0.6,
    param_name: str | None = None,
    param_values: Sequence[float | int] | None = None,
    warmup_bars: Mapping[str, Sequence[Bar]] | None = None,
    context: PointInTimeContext | None = None,
    membership_fn: Callable[[date], frozenset[str]] | None = None,
    enforce_survivorship: bool = False,
) -> WalkForwardReport:
    """Chronological walk-forward evaluation with strict embargo gap (never random k-fold)."""
    from app.backtest.engine import BacktestEngine

    all_dates = [
        d for d in bar_source.trading_dates if base_config.date_from <= d <= base_config.date_to
    ]
    if len(all_dates) < max(4, n_folds + 2):
        raise ValueError(
            f"Need more trading sessions ({len(all_dates)} found) for {n_folds}-fold walk-forward"
        )

    embargo = max(1, embargo_days)
    # Expanding or fixed-stride windows over trading dates
    first_split_idx = max(2, int(len(all_dates) * 0.45))
    remaining = len(all_dates) - first_split_idx
    fold_stride = max(2, remaining // max(1, n_folds))

    engine = BacktestEngine()
    folds: list[WalkForwardFold] = []

    for fold_idx in range(n_folds):
        test_start_idx = first_split_idx + fold_idx * fold_stride
        if test_start_idx >= len(all_dates):
            break
        train_end_idx = test_start_idx - embargo
        if train_end_idx < 1:
            train_end_idx = test_start_idx - 1
            test_start_idx = train_end_idx + 1
        train_start_idx = 0 if fold_idx == 0 else max(0, int(train_end_idx * (1.0 - train_ratio)))
        test_end_idx = min(len(all_dates) - 1, test_start_idx + fold_stride - 1)
        if train_end_idx <= train_start_idx or test_end_idx < test_start_idx:
            continue

        train_from = all_dates[train_start_idx]
        train_to = all_dates[train_end_idx]
        test_from = all_dates[test_start_idx]
        test_to = all_dates[test_end_idx]
        actual_embargo = (test_from - train_to).days

        train_bars = bar_source.bars_for_range(train_from, train_to)
        test_bars = bar_source.bars_for_range(test_from, test_to)
        train_warmup = _slice_warmup_5m(warmup_bars, bar_source, train_from)
        test_warmup = _slice_warmup_5m(warmup_bars, bar_source, test_from)

        best_val: float | int | None = None
        best_train_sharpe = -999.0
        best_train_trades = 0

        if param_name and param_values:
            for val in param_values:
                tr_cfg = replace(
                    _with_param_override(base_config, param_name, val),
                    date_from=train_from,
                    date_to=train_to,
                    monte_carlo_iterations=0,
                    name=f"{base_config.name} WF{fold_idx + 1} Train",
                )
                tr_res = engine.run(
                    tr_cfg,
                    train_bars,
                    warmup_bars=train_warmup,
                    context=context,
                    analyze_features=False,
                    membership_fn=membership_fn,
                    enforce_survivorship=enforce_survivorship,
                )
                if tr_res.summary.sharpe_ratio > best_train_sharpe:
                    best_train_sharpe = tr_res.summary.sharpe_ratio
                    best_val = val
                    best_train_trades = tr_res.summary.total_trades
        else:
            tr_cfg = replace(
                base_config,
                run_id=None,
                date_from=train_from,
                date_to=train_to,
                monte_carlo_iterations=0,
                name=f"{base_config.name} WF{fold_idx + 1} Train",
            )
            tr_res = engine.run(
                tr_cfg,
                train_bars,
                warmup_bars=train_warmup,
                context=context,
                analyze_features=False,
                membership_fn=membership_fn,
                enforce_survivorship=enforce_survivorship,
            )
            best_train_sharpe = tr_res.summary.sharpe_ratio
            best_train_trades = tr_res.summary.total_trades

        oos_cfg = (
            _with_param_override(base_config, param_name, best_val)
            if (param_name and best_val is not None)
            else replace(base_config, run_id=None)
        )
        oos_cfg = replace(
            oos_cfg,
            date_from=test_from,
            date_to=test_to,
            monte_carlo_iterations=0,
            name=f"{base_config.name} WF{fold_idx + 1} OOS",
        )
        oos_res = engine.run(
            oos_cfg,
            test_bars,
            warmup_bars=test_warmup,
            context=context,
            analyze_features=False,
            membership_fn=membership_fn,
            enforce_survivorship=enforce_survivorship,
        )

        folds.append(
            WalkForwardFold(
                fold_index=len(folds) + 1,
                train_from=train_from.isoformat(),
                train_to=train_to.isoformat(),
                test_from=test_from.isoformat(),
                test_to=test_to.isoformat(),
                embargo_days=actual_embargo,
                selected_param={param_name: best_val} if param_name else {},
                train_sharpe=round(best_train_sharpe, 2),
                train_trades=best_train_trades,
                test_sharpe=oos_res.summary.sharpe_ratio,
                test_cagr_pct=oos_res.summary.cagr_pct,
                test_max_drawdown_pct=oos_res.summary.max_drawdown_pct,
                test_profit_factor=oos_res.summary.profit_factor,
                test_trades=oos_res.summary.total_trades,
                test_net_pnl_paise=oos_res.summary.total_pnl_paise,
            )
        )

    if not folds:
        return WalkForwardReport(
            n_folds=0,
            embargo_days=embargo,
            parameter_name=param_name,
            folds=[],
            oos_total_trades=0,
            oos_total_net_pnl_paise=0,
            oos_avg_sharpe=0.0,
            oos_worst_drawdown_pct=0.0,
            oos_positive_folds=0,
        )

    return WalkForwardReport(
        n_folds=len(folds),
        embargo_days=embargo,
        parameter_name=param_name,
        folds=folds,
        oos_total_trades=sum(f.test_trades for f in folds),
        oos_total_net_pnl_paise=sum(f.test_net_pnl_paise for f in folds),
        oos_avg_sharpe=round(sum(f.test_sharpe for f in folds) / len(folds), 2),
        oos_worst_drawdown_pct=round(min(f.test_max_drawdown_pct for f in folds), 2),
        oos_positive_folds=sum(1 for f in folds if f.test_net_pnl_paise > 0),
    )


def _bucket_stats(rows: Sequence[dict[str, Any]], bucket_fn: Any) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        label = bucket_fn(row)
        if label is not None:
            grouped[label].append(row)

    out: dict[str, dict[str, Any]] = {}
    for label in sorted(grouped):
        items = grouped[label]
        n = len(items)
        wins = sum(int(x["is_win"]) for x in items)
        net_paise = sum(int(x["realized_pnl_paise"]) for x in items)
        avg_r = round(sum(float(x["r_multiple"]) for x in items) / n, 3)
        out[label] = {
            "trades": n,
            "win_rate_pct": round((wins / n) * 100.0, 2),
            "net_pnl_paise": net_paise,
            "avg_r_multiple": avg_r,
        }
    return out


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0
    if z <= -35.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def _roc_auc(y_true: Sequence[int], y_score: Sequence[float]) -> float | None:
    positives = [s for y, s in zip(y_true, y_score, strict=True) if y == 1]
    negatives = [s for y, s in zip(y_true, y_score, strict=True) if y == 0]
    if not positives or not negatives:
        return None
    wins = 0.0
    for p in positives:
        for neg in negatives:
            if p > neg:
                wins += 1.0
            elif p == neg:
                wins += 0.5
    return round(wins / (len(positives) * len(negatives)), 4)


def _fit_walk_forward_meta_model(trade_features: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Chronological purged L2 logistic regression on entry indicator features."""
    usable: list[tuple[list[float], int, float]] = []
    for row in trade_features:
        if not row.get("entry_indicators_warmed_up"):
            continue
        vec: list[float] = []
        valid = True
        for key in META_NUMERIC_FEATURES:
            raw = row.get(key)
            if raw is None:
                if key == "decision_confidence":
                    vec.append(0.7)
                    continue
                valid = False
                break
            vec.append(float(raw))
        if valid:
            usable.append((vec, int(row["is_win"]), float(row["r_multiple"])))

    if len(usable) < MIN_META_MODEL_SAMPLES:
        return {
            "status": "insufficient_samples",
            "usable_samples": len(usable),
            "min_required_samples": MIN_META_MODEL_SAMPLES,
            "features": list(META_NUMERIC_FEATURES),
        }

    split_idx = int(len(usable) * 0.7)
    train_end = max(10, split_idx - PURGE_TRADES_GAP)
    train_data = usable[:train_end]
    test_data = usable[split_idx:]
    if len(test_data) < 5:
        return {
            "status": "insufficient_samples",
            "usable_samples": len(usable),
            "min_required_samples": MIN_META_MODEL_SAMPLES,
            "features": list(META_NUMERIC_FEATURES),
        }

    n_feats = len(META_NUMERIC_FEATURES)
    means = [sum(x[0][j] for x in train_data) / len(train_data) for j in range(n_feats)]
    stds = []
    for j in range(n_feats):
        var = sum((x[0][j] - means[j]) ** 2 for x in train_data) / max(1, len(train_data))
        s = math.sqrt(var)
        stds.append(s if s > 1e-9 else 1.0)

    def _std_vec(raw: Sequence[float]) -> list[float]:
        return [(raw[j] - means[j]) / stds[j] for j in range(n_feats)]

    x_train = [_std_vec(x[0]) for x in train_data]
    y_train = [x[1] for x in train_data]

    weights = [0.0] * n_feats
    bias = 0.0
    lr = 0.1
    l2 = 0.05
    epochs = 250
    n_tr = float(len(x_train))

    for _ in range(epochs):
        grad_w = [0.0] * n_feats
        grad_b = 0.0
        for xi, yi in zip(x_train, y_train, strict=True):
            pred = _sigmoid(bias + sum(w * v for w, v in zip(weights, xi, strict=True)))
            err = pred - yi
            grad_b += err
            for j in range(n_feats):
                grad_w[j] += err * xi[j]
        bias -= lr * (grad_b / n_tr)
        for j in range(n_feats):
            weights[j] -= lr * ((grad_w[j] / n_tr) + l2 * weights[j])

    test_scores: list[float] = []
    test_y: list[int] = []
    test_r: list[float] = []
    for raw_vec, yi, ri in test_data:
        sv = _std_vec(raw_vec)
        prob = _sigmoid(bias + sum(w * v for w, v in zip(weights, sv, strict=True)))
        test_scores.append(prob)
        test_y.append(yi)
        test_r.append(ri)

    brier = round(
        sum((p - y) ** 2 for p, y in zip(test_scores, test_y, strict=True)) / len(test_data),
        4,
    )
    baseline_wr = round((sum(test_y) / len(test_data)) * 100.0, 2)
    baseline_r = round(sum(test_r) / len(test_data), 3)

    filtered = [(y, r) for p, y, r in zip(test_scores, test_y, test_r, strict=True) if p >= 0.55]
    if filtered:
        filt_wr = round((sum(x[0] for x in filtered) / len(filtered)) * 100.0, 2)
        filt_r = round(sum(x[1] for x in filtered) / len(filtered), 3)
    else:
        filt_wr = None
        filt_r = None

    return {
        "status": "ready",
        "usable_samples": len(usable),
        "train_samples": len(train_data),
        "purge_gap_trades": len(usable) - len(train_data) - len(test_data),
        "oos_samples": len(test_data),
        "oos_roc_auc": _roc_auc(test_y, test_scores),
        "oos_brier_score": brier,
        "oos_unfiltered_win_rate_pct": baseline_wr,
        "oos_unfiltered_avg_r": baseline_r,
        "oos_filtered_trades_p55": len(filtered),
        "oos_filtered_win_rate_pct_p55": filt_wr,
        "oos_filtered_avg_r_p55": filt_r,
        "feature_weights": {
            name: round(w, 4) for name, w in zip(META_NUMERIC_FEATURES, weights, strict=True)
        },
    }


def analyze_trade_features(
    trade_features: Sequence[dict[str, Any]],
    decision_rows: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Two-layer diagnostic & purged meta-labeling analysis on `TRADE_COLUMNS` datasets."""
    winners = [t for t in trade_features if int(t["is_win"]) == 1]
    losers = [t for t in trade_features if int(t["is_win"]) == 0]
    stopped = [t for t in trade_features if t.get("exit_reason") == "STOP_LOSS"]

    gave_back_green = sum(1 for t in stopped if int(t.get("mfe_paise") or 0) > 0)
    capture_ratios: list[float] = []
    for t in winners:
        mfe = int(t.get("mfe_paise") or 0)
        pnl = int(t.get("realized_pnl_paise") or 0)
        if mfe > 0:
            capture_ratios.append(min(1.0, max(0.0, pnl / mfe)))

    excursion_diagnostics = {
        "total_trades": len(trade_features),
        "winner_count": len(winners),
        "loser_count": len(losers),
        "winner_avg_mfe_paise": (
            round(sum(int(t["mfe_paise"]) for t in winners) / len(winners)) if winners else 0
        ),
        "winner_avg_mae_paise": (
            round(sum(int(t["mae_paise"]) for t in winners) / len(winners)) if winners else 0
        ),
        "loser_avg_mfe_paise": (
            round(sum(int(t["mfe_paise"]) for t in losers) / len(losers)) if losers else 0
        ),
        "loser_avg_mae_paise": (
            round(sum(int(t["mae_paise"]) for t in losers) / len(losers)) if losers else 0
        ),
        "winner_avg_mfe_capture_ratio": (
            round(sum(capture_ratios) / len(capture_ratios), 3) if capture_ratios else None
        ),
        "stopped_trades_that_saw_profit": gave_back_green,
    }

    def _rsi_bucket(r: Mapping[str, Any]) -> str | None:
        v = r.get("entry_rsi_14")
        if v is None:
            return None
        val = float(v)
        if val < 30.0:
            return "<30_OVERSOLD"
        if val < 55.0:
            return "30_55_NEUTRAL"
        if val < 70.0:
            return "55_70_MOMENTUM"
        return ">=70_OVERBOUGHT"

    def _vol_bucket(r: Mapping[str, Any]) -> str | None:
        v = r.get("entry_volume_ratio")
        if v is None:
            return None
        val = float(v)
        if val < 1.2:
            return "<1.2x"
        if val < 1.8:
            return "1.2x_1.8x"
        if val < 2.5:
            return "1.8x_2.5x"
        return ">=2.5x"

    def _vwap_bucket(r: Mapping[str, Any]) -> str | None:
        v = r.get("entry_dist_from_vwap_pct")
        if v is None:
            return None
        val = float(v)
        if val < 0.0:
            return "BELOW_VWAP"
        if val <= 1.0:
            return "0_TO_1PCT_ABOVE"
        return ">1PCT_EXTENDED"

    def _atr_bucket(r: Mapping[str, Any]) -> str | None:
        v = r.get("entry_atr_pct")
        if v is None:
            return None
        val = float(v)
        if val < 0.4:
            return "<0.4pct_LOW_VOL"
        if val <= 0.8:
            return "0.4_0.8pct_MED_VOL"
        return ">0.8pct_HIGH_VOL"

    indicator_buckets = {
        "by_rsi_14": _bucket_stats(trade_features, _rsi_bucket),
        "by_volume_ratio": _bucket_stats(trade_features, _vol_bucket),
        "by_dist_from_vwap_pct": _bucket_stats(trade_features, _vwap_bucket),
        "by_atr_pct": _bucket_stats(trade_features, _atr_bucket),
    }

    blocked_by_strategy: dict[str, int] = defaultdict(int)
    decisions_by_gate: dict[str, int] = defaultdict(int)
    for d in decision_rows:
        decisions_by_gate[str(d.get("risk_gate_result") or "UNKNOWN")] += 1
        if d.get("risk_gate_result") == "BLOCKED":
            blocked_by_strategy[str(d.get("strategy") or "UNKNOWN")] += 1

    return {
        "excursion_diagnostics": excursion_diagnostics,
        "indicator_buckets": indicator_buckets,
        "counterfactual_audit": {
            "total_decisions": len(decision_rows),
            "by_gate": dict(sorted(decisions_by_gate.items())),
            "blocked_by_strategy": dict(sorted(blocked_by_strategy.items())),
        },
        "walk_forward_meta_model": _fit_walk_forward_meta_model(trade_features),
    }


def compare_backtest_vs_paper(
    backtest_trades: Sequence[dict[str, Any]],
    paper_trades: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """WP-84 Go/No-Go parity check on overlapping IST session dates."""
    bt_dates = {str(t.get("entry_date_ist")) for t in backtest_trades if t.get("entry_date_ist")}
    pp_dates = {str(t.get("entry_date_ist")) for t in paper_trades if t.get("entry_date_ist")}
    overlap = sorted(bt_dates & pp_dates)
    if not overlap:
        return {
            "overlapping_dates": [],
            "overlap_days": 0,
            "status": "no_overlapping_dates",
        }

    overlap_set = set(overlap)
    bt_sub = [t for t in backtest_trades if str(t.get("entry_date_ist")) in overlap_set]
    pp_sub = [t for t in paper_trades if str(t.get("entry_date_ist")) in overlap_set]

    def _stats(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
        n = len(rows)
        if n == 0:
            return {
                "trades": 0,
                "win_rate_pct": 0.0,
                "avg_r": 0.0,
                "net_pnl_paise": 0,
                "fees_paise": 0,
                "avg_entry_slippage_bps": None,
                "avg_mfe_paise": 0,
                "avg_mae_paise": 0,
            }
        slips = [
            float(t["entry_slippage_bps"])
            for t in rows
            if t.get("entry_slippage_bps") not in (None, "")
        ]
        return {
            "trades": n,
            "win_rate_pct": round((sum(int(t["is_win"]) for t in rows) / n) * 100.0, 2),
            "avg_r": round(sum(float(t["r_multiple"]) for t in rows) / n, 3),
            "net_pnl_paise": sum(int(t["realized_pnl_paise"]) for t in rows),
            "fees_paise": sum(int(t["fees_paise"]) for t in rows),
            "avg_entry_slippage_bps": round(sum(slips) / len(slips), 2) if slips else None,
            "avg_mfe_paise": round(
                sum(int(t["mfe_paise"]) for t in rows if t.get("mfe_paise") not in (None, "")) / n
            ),
            "avg_mae_paise": round(
                sum(int(t["mae_paise"]) for t in rows if t.get("mae_paise") not in (None, "")) / n
            ),
        }

    bt_s = _stats(bt_sub)
    pp_s = _stats(pp_sub)
    return {
        "status": "compared",
        "overlapping_dates": overlap,
        "overlap_days": len(overlap),
        "backtest": bt_s,
        "paper": pp_s,
        "deltas": {
            "trade_count_diff": bt_s["trades"] - pp_s["trades"],
            "win_rate_pct_diff": round(bt_s["win_rate_pct"] - pp_s["win_rate_pct"], 2),
            "avg_r_diff": round(bt_s["avg_r"] - pp_s["avg_r"], 3),
            "net_pnl_paise_diff": bt_s["net_pnl_paise"] - pp_s["net_pnl_paise"],
            "fees_paise_diff": bt_s["fees_paise"] - pp_s["fees_paise"],
        },
    }
