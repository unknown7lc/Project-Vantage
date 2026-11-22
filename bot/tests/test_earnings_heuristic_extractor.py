"""Tests for deterministic financial heuristic extraction (WP-51)."""

from __future__ import annotations

from app.earnings.eval_dataset import EVAL_EARNINGS_REPORTS_20
from app.earnings.extractor import heuristic_extract_financials


def test_heuristic_extracts_benchmark_reports():
    for item in EVAL_EARNINGS_REPORTS_20:
        res = heuristic_extract_financials(item.report_text, item.ticker, item.period)
        assert res.ticker == item.ticker
        # Revenue must match ground truth exactly
        assert abs(res.revenue_cr - item.expected_revenue_cr) / item.expected_revenue_cr < 0.01
        # PAT must match ground truth exactly
        assert abs(res.pat_cr - item.expected_pat_cr) / item.expected_pat_cr < 0.01
        # Headline surprise must be valid
        assert res.headline_surprise in ("positive", "neutral", "negative")


def test_heuristic_handles_percentage_before_amount():
    text = "Consolidated Net Profit (PAT) for the quarter rose 5.0% YoY to Rs 11,909 crore."
    res = heuristic_extract_financials(text, "TCS", "Q2 FY27")
    assert res.pat_cr == 11909.00
    assert res.yoy_pat_growth_pct == 5.00


def test_heuristic_handles_decline_and_losses():
    text = (
        "Tata Steel reports Q2 FY27 performance: Consolidated revenue from operations "
        "fell 3.2% YoY to Rs 53,905 crore. Net profit after tax (PAT) dropped 23.5% YoY "
        "to Rs 759 crore."
    )
    res = heuristic_extract_financials(text, "TATASTEEL", "Q2 FY27")
    assert res.revenue_cr == 53905.00
    assert res.pat_cr == 759.00
    assert res.yoy_revenue_growth_pct == -3.20
    assert res.yoy_pat_growth_pct == -23.50
    assert res.headline_surprise == "negative"
