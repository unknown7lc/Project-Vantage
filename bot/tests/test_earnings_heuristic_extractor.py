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


def test_heuristic_prevents_metric_cross_contamination_across_sentences():
    # Case 1: Revenue keyword in first sentence without amount, followed by PAT amount
    text1 = (
        "Revenue grew 12% YoY across key segments. Consolidated Net profit was Rs 1,500 crore."
    )
    res1 = heuristic_extract_financials(text1, "TEST", "Q2 FY27")
    assert res1.pat_cr == 1500.00
    # Revenue must NOT steal PAT's 1500.00 crore
    assert res1.revenue_cr == 0.0

    # Case 2: Margin mentioned before revenue in separate sentence
    text2 = "Net profit margin expanded 40 bps. Total revenue was Rs 50,000 crore."
    res2 = heuristic_extract_financials(text2, "TEST", "Q2 FY27")
    assert res2.revenue_cr == 50000.00
    # PAT must NOT steal revenue's 50000.00 crore
    assert res2.pat_cr == 0.0

    # Case 3: Growth rates in separate sentences
    text3 = "Revenue reached Rs 10,000 crore. Net profit grew 25% YoY."
    res3 = heuristic_extract_financials(text3, "TEST", "Q2 FY27")
    assert res3.revenue_cr == 10000.00
    assert res3.yoy_pat_growth_pct == 25.00
    # YoY Revenue must NOT steal PAT's 25.0%
    assert res3.yoy_revenue_growth_pct == 0.0
