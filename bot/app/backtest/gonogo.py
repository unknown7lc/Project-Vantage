"""WP-84: Formal pre-Phase-9 Go/No-Go gate evaluator and parity review generator.

Pure-Python module (zero SQLAlchemy, FastAPI, or network dependencies).
Combines WP-82 backtest & purged walk-forward results, friction stress checks,
WP-84 backtest-vs-paper parity (`compare_backtest_vs_paper`), WP-70 burn-in health,
and Layer-2 meta-model diagnostics into a deterministic `GO | CONDITIONAL_NO_GO | NO_GO` verdict.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.backtest.analysis import compare_backtest_vs_paper


def _fmt_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    return f"{sign}INR {abs(paise) / 100:,.2f}"


@dataclass(frozen=True, slots=True)
class GoNoGoThresholds:
    """Explicit numerical gates required before funding real capital in Phase 9."""

    min_sharpe: float = 1.5
    max_drawdown_pct: float = 12.0
    min_profit_factor: float = 1.3
    min_total_trades: int = 100
    min_oos_sharpe: float = 1.0
    max_oos_drawdown_pct: float = 15.0
    stress_slippage_bps: float = 10.0
    min_parity_overlap_days: int = 5
    max_parity_win_rate_diff_pct: float = 15.0
    max_parity_avg_r_diff: float = 0.50
    max_parity_slippage_diff_bps: float = 10.0


@dataclass(frozen=True, slots=True)
class GateEvaluation:
    """Outcome of a single Go/No-Go gate check."""

    gate_id: str
    category: str
    name: str
    status: str  # PASS | FAIL | PENDING | WARN
    threshold: str
    actual: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "category": self.category,
            "name": self.name,
            "status": self.status,
            "threshold": self.threshold,
            "actual": self.actual,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class GoNoGoEvaluation:
    """Complete WP-84 Go/No-Go review evaluation."""

    generated_at: str
    verdict: str  # GO | CONDITIONAL_NO_GO | NO_GO
    summary: str
    gates: tuple[GateEvaluation, ...]
    parity: dict[str, Any] | None
    meta_model: dict[str, Any] | None
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "verdict": self.verdict,
            "summary": self.summary,
            "gates": [g.to_dict() for g in self.gates],
            "parity": self.parity,
            "meta_model": self.meta_model,
            "counts": self.counts,
        }


def evaluate_gonogo(
    *,
    backtest_summary: Mapping[str, Any],
    walk_forward: Mapping[str, Any] | None = None,
    slippage_sensitivity: Mapping[str, Any] | None = None,
    backtest_trades: Sequence[dict[str, Any]] | None = None,
    paper_trades: Sequence[dict[str, Any]] | None = None,
    burnin_report: Mapping[str, Any] | None = None,
    feature_analysis: Mapping[str, Any] | None = None,
    thresholds: GoNoGoThresholds | None = None,
) -> GoNoGoEvaluation:
    """Evaluate all 10 WP-84 Go/No-Go gates deterministically."""
    th = thresholds or GoNoGoThresholds()
    gates: list[GateEvaluation] = []

    sharpe = float(backtest_summary.get("sharpe_ratio", 0.0))
    max_dd = abs(float(backtest_summary.get("max_drawdown_pct", 0.0)))
    pf = float(backtest_summary.get("profit_factor", 0.0))
    total_trades = int(backtest_summary.get("total_trades", 0))
    total_pnl = int(backtest_summary.get("total_pnl_paise", 0))

    # G-01: Sharpe Ratio
    gates.append(
        GateEvaluation(
            gate_id="G-01",
            category="Backtest",
            name="backtest_sharpe",
            status="PASS" if sharpe >= th.min_sharpe else "FAIL",
            threshold=f">= {th.min_sharpe:.2f}",
            actual=f"{sharpe:.2f}",
            detail=f"Headline annualized Sharpe {sharpe:.2f} vs >= {th.min_sharpe:.2f}.",
        )
    )

    # G-02: Max Drawdown
    gates.append(
        GateEvaluation(
            gate_id="G-02",
            category="Backtest",
            name="backtest_max_drawdown",
            status="PASS" if max_dd <= th.max_drawdown_pct else "FAIL",
            threshold=f"<= {th.max_drawdown_pct:.1f}%",
            actual=f"{max_dd:.2f}%",
            detail=f"Peak-to-trough drawdown {max_dd:.2f}% vs <= {th.max_drawdown_pct:.1f}%.",
        )
    )

    # G-03: Profit Factor
    gates.append(
        GateEvaluation(
            gate_id="G-03",
            category="Backtest",
            name="backtest_profit_factor",
            status="PASS" if pf >= th.min_profit_factor else "FAIL",
            threshold=f">= {th.min_profit_factor:.2f}",
            actual=f"{pf:.2f}",
            detail=f"Net profit factor {pf:.2f} vs >= {th.min_profit_factor:.2f}.",
        )
    )

    # G-04: Trade Sample Size
    gates.append(
        GateEvaluation(
            gate_id="G-04",
            category="Backtest",
            name="backtest_trade_sample",
            status="PASS" if total_trades >= th.min_total_trades else "FAIL",
            threshold=f">= {th.min_total_trades}",
            actual=str(total_trades),
            detail=f"Simulated closed trades {total_trades} vs >= {th.min_total_trades}.",
        )
    )

    # G-05: Net Positive PnL
    gates.append(
        GateEvaluation(
            gate_id="G-05",
            category="Backtest",
            name="backtest_net_positive",
            status="PASS" if total_pnl > 0 else "FAIL",
            threshold="> INR 0.00",
            actual=_fmt_inr(total_pnl),
            detail=f"Net PnL after charges & slippage is {_fmt_inr(total_pnl)}.",
        )
    )

    # G-06: Purged Walk-Forward Out-Of-Sample Validation
    if walk_forward is None or walk_forward.get("status") == "skipped":
        reason = (
            walk_forward.get("reason", "not provided")
            if walk_forward is not None
            else "not provided"
        )
        gates.append(
            GateEvaluation(
                gate_id="G-06",
                category="Walk-Forward",
                name="walk_forward_oos",
                status="PENDING",
                threshold=(
                    f"OOS Sharpe >= {th.min_oos_sharpe:.2f}, "
                    f"DD <= {th.max_oos_drawdown_pct:.1f}%, Net > 0"
                ),
                actual="PENDING",
                detail=f"Walk-forward validation pending ({reason}).",
            )
        )
    else:
        n_folds = int(walk_forward.get("n_folds", 0))
        oos_sharpe = float(walk_forward.get("oos_avg_sharpe", 0.0))
        oos_dd = abs(float(walk_forward.get("oos_worst_drawdown_pct", 0.0)))
        oos_net = int(walk_forward.get("oos_total_net_pnl_paise", 0))
        wf_ok = (
            n_folds >= 1
            and oos_sharpe >= th.min_oos_sharpe
            and oos_dd <= th.max_oos_drawdown_pct
            and oos_net > 0
        )
        gates.append(
            GateEvaluation(
                gate_id="G-06",
                category="Walk-Forward",
                name="walk_forward_oos",
                status="PASS" if wf_ok else "FAIL",
                threshold=(
                    f"OOS Sharpe >= {th.min_oos_sharpe:.2f}, "
                    f"DD <= {th.max_oos_drawdown_pct:.1f}%, Net > 0"
                ),
                actual=f"Sharpe {oos_sharpe:.2f}, DD {oos_dd:.2f}%, {_fmt_inr(oos_net)}",
                detail=(
                    f"{n_folds} purged folds; OOS avg Sharpe {oos_sharpe:.2f}, "
                    f"worst DD {oos_dd:.2f}%."
                ),
            )
        )

    # G-07: Friction Stress Test (Slippage >= stress_slippage_bps)
    stress_pts = [
        pt
        for pt in (slippage_sensitivity.get("values", []) if slippage_sensitivity else [])
        if float(pt.get("value", 0.0)) >= th.stress_slippage_bps
    ]
    if not stress_pts:
        gates.append(
            GateEvaluation(
                gate_id="G-07",
                category="Friction",
                name="slippage_stress",
                status="PENDING",
                threshold=f"Sharpe > 0 & CAGR > 0 at >= {th.stress_slippage_bps:.1f} bps",
                actual="PENDING",
                detail="No slippage stress sweep >= threshold provided.",
            )
        )
    else:
        pt = min(stress_pts, key=lambda x: float(x["value"]))
        s_val = float(pt["value"])
        s_sharpe = float(pt.get("sharpe", 0.0))
        s_cagr = float(pt.get("cagr", 0.0))
        stress_ok = s_sharpe > 0.0 and s_cagr > 0.0
        gates.append(
            GateEvaluation(
                gate_id="G-07",
                category="Friction",
                name="slippage_stress",
                status="PASS" if stress_ok else "FAIL",
                threshold=f"Sharpe > 0 & CAGR > 0 at >= {th.stress_slippage_bps:.1f} bps",
                actual=f"{s_val:.1f}bps: Sharpe {s_sharpe:.2f}, CAGR {s_cagr:+.2f}%",
                detail=f"At {s_val:.1f} bps slippage: Sharpe {s_sharpe:.2f}, CAGR {s_cagr:+.2f}%.",
            )
        )

    # G-08: Backtest vs Paper Parity (WP-84)
    parity: dict[str, Any] | None = None
    if backtest_trades is None or paper_trades is None:
        gates.append(
            GateEvaluation(
                gate_id="G-08",
                category="Parity",
                name="paper_parity",
                status="PENDING",
                threshold=f">= {th.min_parity_overlap_days} overlap days within tolerances",
                actual="PENDING",
                detail="Both backtest and paper trade datasets are required for parity.",
            )
        )
    else:
        parity = compare_backtest_vs_paper(backtest_trades, paper_trades)
        overlap_days = int(parity.get("overlap_days", 0))
        if parity.get("status") != "compared" or overlap_days < th.min_parity_overlap_days:
            gates.append(
                GateEvaluation(
                    gate_id="G-08",
                    category="Parity",
                    name="paper_parity",
                    status="PENDING",
                    threshold=f">= {th.min_parity_overlap_days} overlap days",
                    actual=f"{overlap_days} overlap days",
                    detail=(
                        f"Only {overlap_days} overlapping IST day(s) found "
                        f"(need >= {th.min_parity_overlap_days})."
                    ),
                )
            )
        else:
            deltas = parity["deltas"]
            wr_diff = abs(float(deltas["win_rate_pct_diff"]))
            r_diff = abs(float(deltas["avg_r_diff"]))
            bt_slip = parity["backtest"].get("avg_entry_slippage_bps")
            pp_slip = parity["paper"].get("avg_entry_slippage_bps")
            slip_diff = (
                abs(float(bt_slip) - float(pp_slip))
                if (bt_slip is not None and pp_slip is not None)
                else 0.0
            )
            parity_ok = (
                wr_diff <= th.max_parity_win_rate_diff_pct
                and r_diff <= th.max_parity_avg_r_diff
                and slip_diff <= th.max_parity_slippage_diff_bps
            )
            gates.append(
                GateEvaluation(
                    gate_id="G-08",
                    category="Parity",
                    name="paper_parity",
                    status="PASS" if parity_ok else "FAIL",
                    threshold=(
                        f"|dWR| <= {th.max_parity_win_rate_diff_pct:.1f}%, "
                        f"|dR| <= {th.max_parity_avg_r_diff:.2f}, "
                        f"|dSlip| <= {th.max_parity_slippage_diff_bps:.1f}bps"
                    ),
                    actual=(
                        f"{overlap_days}d: dWR={wr_diff:.1f}%, dR={r_diff:.2f}, "
                        f"dSlip={slip_diff:.1f}bps"
                    ),
                    detail=(
                        f"Overlap={overlap_days}d; BT trades={parity['backtest']['trades']} vs "
                        f"Paper trades={parity['paper']['trades']}."
                    ),
                )
            )

    # G-09: WP-70 Operational Burn-In Health
    if burnin_report is None:
        gates.append(
            GateEvaluation(
                gate_id="G-09",
                category="Burn-In",
                name="burnin_operational",
                status="PENDING",
                threshold="WP-70 burn-in overall_status == PASS",
                actual="PENDING",
                detail="WP-70 burn-in report not provided.",
            )
        )
    else:
        b_status = str(burnin_report.get("overall_status", "WARN"))
        b_checks = {
            c.get("name"): c.get("status")
            for c in burnin_report.get("checks", [])
            if isinstance(c, Mapping)
        }
        hard_fail = b_status == "FAIL" or any(
            b_checks.get(k) == "FAIL"
            for k in ("tick_reliability", "rss_memory_budget", "llm_daily_cap")
        )
        if hard_fail:
            g9_status = "FAIL"
        elif b_status == "PASS":
            g9_status = "PASS"
        else:
            g9_status = "WARN"
        op = burnin_report.get("operational", {})
        gates.append(
            GateEvaluation(
                gate_id="G-09",
                category="Burn-In",
                name="burnin_operational",
                status=g9_status,
                threshold="WP-70 overall_status == PASS",
                actual=b_status,
                detail=(
                    f"Burn-in status={b_status}, uptime={op.get('uptime_pct', 'N/A')}%, "
                    f"RSS max={op.get('rss_mb_max', 'N/A')} MB."
                ),
            )
        )

    # G-10: Layer-2 Meta-Model Advisory (never blocks GO by itself)
    meta_model = (
        dict(feature_analysis.get("walk_forward_meta_model", {}))
        if feature_analysis is not None
        else None
    )
    if not meta_model or meta_model.get("status") != "ready":
        mm_status = meta_model.get("status", "not_provided") if meta_model else "not_provided"
        gates.append(
            GateEvaluation(
                gate_id="G-10",
                category="Advisory",
                name="meta_model_advisory",
                status="WARN",
                threshold="Advisory only (>= 40 warmed-up trades)",
                actual=str(mm_status),
                detail="Layer-2 meta-model is advisory only and does not block Phase 9.",
            )
        )
    else:
        acc = meta_model.get("oos_accuracy")
        prec = meta_model.get("oos_filtered_precision")
        gates.append(
            GateEvaluation(
                gate_id="G-10",
                category="Advisory",
                name="meta_model_advisory",
                status="PASS",
                threshold="Advisory only (purged OOS logistic)",
                actual=f"acc={acc}, prec={prec}",
                detail=f"Layer-2 purged meta-model ready (OOS accuracy={acc}, precision={prec}).",
            )
        )

    required_statuses = {g.status for g in gates if g.gate_id != "G-10"}
    if "FAIL" in required_statuses:
        verdict = "NO_GO"
        summary = "One or more hard Go/No-Go gates FAILED. Do not fund Phase 9 live capital."
    elif "PENDING" in required_statuses or "WARN" in required_statuses:
        verdict = "CONDITIONAL_NO_GO"
        summary = (
            "No hard failures, but required validation/parity/burn-in gates remain PENDING/WARN."
        )
    else:
        verdict = "GO"
        summary = "All required WP-84 gates PASSED. Eligible for Phase 9 staged pilot review."

    counts = {
        "passed": sum(1 for g in gates if g.status == "PASS"),
        "failed": sum(1 for g in gates if g.status == "FAIL"),
        "pending": sum(1 for g in gates if g.status == "PENDING"),
        "warned": sum(1 for g in gates if g.status == "WARN"),
        "total": len(gates),
    }

    return GoNoGoEvaluation(
        generated_at=datetime.now(UTC).isoformat(),
        verdict=verdict,
        summary=summary,
        gates=tuple(gates),
        parity=parity,
        meta_model=meta_model,
        counts=counts,
    )


def format_gonogo_markdown(evaluation: GoNoGoEvaluation | Mapping[str, Any]) -> str:
    """Render a formal WP-84 Go/No-Go sign-off Markdown document."""
    data = evaluation.to_dict() if isinstance(evaluation, GoNoGoEvaluation) else dict(evaluation)
    counts = data["counts"]
    lines = [
        "# Project Vantage — WP-84 Go/No-Go Review",
        "",
        f"- **Verdict:** `{data['verdict']}`",
        f"- **Summary:** {data['summary']}",
        (
            f"- **Gate Tally:** {counts['passed']} PASS | {counts['failed']} FAIL | "
            f"{counts['pending']} PENDING | {counts['warned']} WARN (of {counts['total']})"
        ),
        f"- **Generated At:** `{data['generated_at']}`",
        "",
        "## Gate Scorecard",
        "| Gate | Category | Name | Status | Threshold | Actual | Detail |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for g in data["gates"]:
        lines.append(
            f"| `{g['gate_id']}` | {g['category']} | `{g['name']}` | **{g['status']}** | "
            f"{g['threshold']} | {g['actual']} | {g['detail']} |"
        )

    parity = data.get("parity")
    lines.extend(["", "## Backtest vs Paper Parity (WP-84)"])
    if not parity:
        lines.append("- Parity check not yet supplied.")
    elif parity.get("status") != "compared":
        lines.append(f"- Status: `{parity.get('status')}` (0 overlapping IST trading days).")
    else:
        bt = parity["backtest"]
        pp = parity["paper"]
        dl = parity["deltas"]
        lines.extend(
            [
                f"- **Overlapping IST Days:** {parity['overlap_days']}",
                "",
                "| Metric | Backtest | Paper | Delta |",
                "| --- | ---: | ---: | ---: |",
                f"| Trades | {bt['trades']} | {pp['trades']} | {dl['trade_count_diff']:+d} |",
                (
                    f"| Win Rate % | {bt['win_rate_pct']:.2f}% | {pp['win_rate_pct']:.2f}% | "
                    f"{dl['win_rate_pct_diff']:+.2f}% |"
                ),
                f"| Avg R | {bt['avg_r']:+.3f} | {pp['avg_r']:+.3f} | {dl['avg_r_diff']:+.3f} |",
                (
                    f"| Net PnL | {_fmt_inr(bt['net_pnl_paise'])} | "
                    f"{_fmt_inr(pp['net_pnl_paise'])} | {_fmt_inr(dl['net_pnl_paise_diff'])} |"
                ),
                (
                    f"| Entry Slippage (bps) | {bt['avg_entry_slippage_bps']} | "
                    f"{pp['avg_entry_slippage_bps']} | - |"
                ),
            ]
        )

    lines.extend(
        [
            "",
            "## Phase 9 Sign-Off",
            "| Owner | Role | Decision | Date |",
            "| --- | --- | --- | --- |",
            "| Shaan | Bot / Strategy / Execution | Pending Sign-Off | - |",
            "| Utkrist | Web / Risk / Monitoring | Pending Sign-Off | - |",
        ]
    )
    return "\n".join(lines)
