"""WP-84: Tests for Go/No-Go gate evaluation, backtest-vs-paper parity & CLI."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

from app.backtest.analysis import compare_backtest_vs_paper
from app.backtest.gonogo import (
    GoNoGoThresholds,
    evaluate_gonogo,
    format_gonogo_markdown,
)

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "gonogo_review.py"
_SPEC = importlib.util.spec_from_file_location("gonogo_review", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
gonogo_cli = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gonogo_cli)


def _passing_summary() -> dict[str, object]:
    return {
        "sharpe_ratio": 1.85,
        "max_drawdown_pct": -7.4,
        "profit_factor": 1.62,
        "total_trades": 140,
        "total_pnl_paise": 2_500_000,
    }


def _passing_wf() -> dict[str, object]:
    return {
        "n_folds": 4,
        "oos_avg_sharpe": 1.25,
        "oos_worst_drawdown_pct": -9.1,
        "oos_total_net_pnl_paise": 950_000,
    }


def _passing_slippage() -> dict[str, object]:
    return {
        "parameter": "execution.slippage_model_bps",
        "values": [
            {"value": 5.0, "sharpe": 1.85, "cagr": 18.0, "max_dd": -7.4},
            {"value": 10.0, "sharpe": 1.40, "cagr": 13.5, "max_dd": -8.2},
        ],
    }


def _overlapping_trades(
    n_days: int = 5,
    *,
    is_win: int = 1,
    r_mult: float = 1.2,
    slip_bps: float = 5.0,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for d in range(1, n_days + 1):
        rows.append(
            {
                "entry_date_ist": f"2026-11-{d:02d}",
                "is_win": is_win,
                "r_multiple": r_mult,
                "realized_pnl_paise": 15_000 if is_win else -10_000,
                "fees_paise": 500,
                "entry_slippage_bps": slip_bps,
                "mfe_paise": 20_000,
                "mae_paise": -5_000,
            }
        )
    return rows


def _passing_burnin() -> dict[str, object]:
    return {
        "overall_status": "PASS",
        "operational": {"uptime_pct": 100.0, "rss_mb_max": 115},
        "checks": [
            {"name": "tick_reliability", "status": "PASS", "detail": "OK"},
            {"name": "rss_memory_budget", "status": "PASS", "detail": "OK"},
            {"name": "llm_daily_cap", "status": "PASS", "detail": "OK"},
        ],
    }


def test_gonogo_verdict_go_when_all_gates_pass() -> None:
    trades = _overlapping_trades(6)
    ev = evaluate_gonogo(
        backtest_summary=_passing_summary(),
        walk_forward=_passing_wf(),
        slippage_sensitivity=_passing_slippage(),
        backtest_trades=trades,
        paper_trades=trades,
        burnin_report=_passing_burnin(),
        feature_analysis={
            "walk_forward_meta_model": {
                "status": "ready",
                "oos_accuracy": 0.61,
                "oos_filtered_precision": 0.68,
            }
        },
    )
    assert ev.verdict == "GO"
    assert ev.counts["failed"] == 0
    assert ev.counts["pending"] == 0
    assert ev.parity is not None and ev.parity["overlap_days"] == 6

    md = format_gonogo_markdown(ev)
    assert "# Project Vantage — WP-84 Go/No-Go Review" in md
    assert "`GO`" in md
    assert "Phase 9 Sign-Off" in md


def test_gonogo_verdict_conditional_when_parity_or_burnin_pending() -> None:
    ev = evaluate_gonogo(
        backtest_summary=_passing_summary(),
        walk_forward=_passing_wf(),
        slippage_sensitivity=_passing_slippage(),
        backtest_trades=None,
        paper_trades=None,
        burnin_report=None,
    )
    assert ev.verdict == "CONDITIONAL_NO_GO"
    by_id = {g.gate_id: g.status for g in ev.gates}
    assert by_id["G-08"] == "PENDING"
    assert by_id["G-09"] == "PENDING"
    assert by_id["G-10"] == "WARN"


def test_gonogo_verdict_no_go_on_hard_gate_failures() -> None:
    # 1. Backtest gates fail
    bad_summary = {
        "sharpe_ratio": 0.8,
        "max_drawdown_pct": -18.5,
        "profit_factor": 0.95,
        "total_trades": 25,
        "total_pnl_paise": -100_000,
    }
    ev_bt = evaluate_gonogo(
        backtest_summary=bad_summary,
        walk_forward={
            "n_folds": 3,
            "oos_avg_sharpe": 0.2,
            "oos_worst_drawdown_pct": -20.0,
            "oos_total_net_pnl_paise": -50_000,
        },
        slippage_sensitivity={"values": [{"value": 10.0, "sharpe": -0.3, "cagr": -2.0}]},
    )
    assert ev_bt.verdict == "NO_GO"
    by_id = {g.gate_id: g.status for g in ev_bt.gates}
    for gid in ("G-01", "G-02", "G-03", "G-04", "G-05", "G-06", "G-07"):
        assert by_id[gid] == "FAIL"

    # 2. Parity divergence fails G-08 and burn-in FAIL fails G-09
    bt_trades = _overlapping_trades(6, is_win=1, r_mult=2.0, slip_bps=5.0)
    pp_trades = _overlapping_trades(6, is_win=0, r_mult=-1.0, slip_bps=25.0)
    bad_burnin = {
        "overall_status": "FAIL",
        "operational": {"uptime_pct": 92.0, "rss_mb_max": 280},
        "checks": [{"name": "rss_memory_budget", "status": "FAIL", "detail": "OOM"}],
    }
    ev_live = evaluate_gonogo(
        backtest_summary=_passing_summary(),
        walk_forward=_passing_wf(),
        slippage_sensitivity=_passing_slippage(),
        backtest_trades=bt_trades,
        paper_trades=pp_trades,
        burnin_report=bad_burnin,
        thresholds=GoNoGoThresholds(min_parity_overlap_days=5),
    )
    assert ev_live.verdict == "NO_GO"
    live_by_id = {g.gate_id: g.status for g in ev_live.gates}
    assert live_by_id["G-08"] == "FAIL"
    assert live_by_id["G-09"] == "FAIL"


def test_gonogo_cli_exit_codes_and_artifacts(tmp_path: Path) -> None:
    suite_path = tmp_path / "wp82_suite.json"
    suite_path.write_text(
        json.dumps(
            {
                "headline_summary": _passing_summary(),
                "walk_forward": _passing_wf(),
                "slippage_sensitivity": _passing_slippage(),
                "feature_analysis": {
                    "walk_forward_meta_model": {
                        "status": "ready",
                        "oos_accuracy": 0.60,
                        "oos_filtered_precision": 0.65,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    burnin_path = tmp_path / "burnin.json"
    burnin_path.write_text(json.dumps(_passing_burnin()), encoding="utf-8")

    trades = _overlapping_trades(5)
    for fname in ("trades_features.csv", "paper_trades.csv"):
        csv_path = tmp_path / fname
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(trades[0].keys()))
            writer.writeheader()
            writer.writerows(trades)

    out_md = tmp_path / "gonogo.md"
    out_json = tmp_path / "gonogo.json"
    code_go = gonogo_cli.main(
        [
            "--suite-json",
            str(suite_path),
            "--paper-trades-csv",
            str(tmp_path / "paper_trades.csv"),
            "--burnin-json",
            str(burnin_path),
            "--out-md",
            str(out_md),
            "--out-json",
            str(out_json),
        ]
    )
    assert code_go == 0
    assert out_md.exists()
    assert json.loads(out_json.read_text(encoding="utf-8"))["verdict"] == "GO"

    # Without parity/burnin -> exit 2 (CONDITIONAL_NO_GO)
    code_cond = gonogo_cli.main(["--suite-json", str(suite_path)])
    assert code_cond == 2


def test_gonogo_handles_blank_csv_cells_without_value_error(tmp_path: Path) -> None:
    suite_path = tmp_path / "wp82_suite.json"
    suite_path.write_text(
        json.dumps(
            {
                "headline_summary": _passing_summary(),
                "walk_forward": _passing_wf(),
                "slippage_sensitivity": _passing_slippage(),
                "feature_analysis": {
                    "walk_forward_meta_model": {
                        "status": "ready",
                        "oos_accuracy": 0.60,
                        "oos_filtered_precision": 0.65,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    burnin_path = tmp_path / "burnin.json"
    burnin_path.write_text(json.dumps(_passing_burnin()), encoding="utf-8")

    # Simulate real CSV rows with blank optional numeric cells ("")
    rows_with_blanks = _overlapping_trades(5)
    rows_with_blanks[0]["entry_slippage_bps"] = ""
    rows_with_blanks[0]["mfe_paise"] = ""
    rows_with_blanks[0]["mae_paise"] = ""

    comp = compare_backtest_vs_paper(rows_with_blanks, rows_with_blanks)
    assert comp["status"] == "compared"

    for fname in ("trades_features.csv", "paper_trades.csv"):
        csv_path = tmp_path / fname
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows_with_blanks[0].keys()))
            writer.writeheader()
            writer.writerows(rows_with_blanks)

    out_json = tmp_path / "gonogo_blank.json"
    code = gonogo_cli.main(
        [
            "--suite-json",
            str(suite_path),
            "--paper-trades-csv",
            str(tmp_path / "paper_trades.csv"),
            "--burnin-json",
            str(burnin_path),
            "--out-json",
            str(out_json),
        ]
    )
    assert code == 0
    assert json.loads(out_json.read_text(encoding="utf-8"))["verdict"] == "GO"
