"""WP-51: Hand-labelled evaluation dataset of 20 quarterly financial earnings reports.

Covers major NIFTY 50 constituent companies across IT, Banking, Energy, Auto,
FMCG, Telecom, Pharma, and Capital Goods. Used for benchmark accuracy verification
against ground-truth financial statements.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class EvalEarningsReportItem:
    """Benchmark evaluation report record with ground-truth financial figures."""

    id: str
    ticker: str
    company_name: str
    period: str
    report_text: str
    expected_revenue_cr: float
    expected_ebitda_cr: float
    expected_pat_cr: float
    expected_ebitda_margin_pct: float
    expected_yoy_revenue_pct: float
    expected_yoy_pat_pct: float
    expected_eps: float | None
    expected_headline_surprise: Literal["POSITIVE", "NEUTRAL", "NEGATIVE"]


EVAL_EARNINGS_REPORTS_20: list[EvalEarningsReportItem] = [
    # 1. TCS - IT Services (Positive / Strong)
    EvalEarningsReportItem(
        id="eval_earn_01",
        ticker="TCS",
        company_name="Tata Consultancy Services Ltd",
        period="Q2 FY27",
        report_text=(
            "Tata Consultancy Services Limited (TCS) today reported its financial results for the quarter ended "
            "September 30, 2026. Consolidated revenue from operations stood at Rs 64,259 crore, up 7.6% YoY. "
            "Operating profit (EBITDA) reached Rs 16,707 crore with an operating margin of 26.00%. "
            "Consolidated Net Profit (PAT) for the quarter rose 5.0% YoY to Rs 11,909 crore. "
            "Basic EPS for the quarter was Rs 32.80. Management announced an interim dividend of Rs 10 per share."
        ),
        expected_revenue_cr=64259.00,
        expected_ebitda_cr=16707.00,
        expected_pat_cr=11909.00,
        expected_ebitda_margin_pct=26.00,
        expected_yoy_revenue_pct=7.60,
        expected_yoy_pat_pct=5.00,
        expected_eps=32.80,
        expected_headline_surprise="POSITIVE",
    ),
    # 2. INFY - IT Services (Strong deal wins, Positive)
    EvalEarningsReportItem(
        id="eval_earn_02",
        ticker="INFY",
        company_name="Infosys Limited",
        period="Q2 FY27",
        report_text=(
            "Infosys announced results for Q2 FY27. Revenue from operations reached Rs 40,986 crore, a growth of "
            "5.1% YoY in rupee terms. EBITDA stood at Rs 8,648 crore, translating to an EBITDA margin of 21.10%. "
            "Profit after tax (PAT) rose 4.7% YoY to Rs 6,506 crore. Basic earnings per share was Rs 15.70. "
            "Large deal TCV for the quarter was $2.4 billion with strong pipeline visibility."
        ),
        expected_revenue_cr=40986.00,
        expected_ebitda_cr=8648.00,
        expected_pat_cr=6506.00,
        expected_ebitda_margin_pct=21.10,
        expected_yoy_revenue_pct=5.10,
        expected_yoy_pat_pct=4.70,
        expected_eps=15.70,
        expected_headline_surprise="POSITIVE",
    ),
    # 3. RELIANCE - Conglomerate (Positive Beat)
    EvalEarningsReportItem(
        id="eval_earn_03",
        ticker="RELIANCE",
        company_name="Reliance Industries Ltd",
        period="Q2 FY27",
        report_text=(
            "Reliance Industries Ltd (RIL) delivered record consolidated performance for Q2 FY27. "
            "Consolidated revenue from operations expanded 11.2% YoY to Rs 235,481 crore. "
            "Consolidated EBITDA surged 16.5% YoY to Rs 43,934 crore, reflecting an EBITDA margin of 18.66%. "
            "Net profit after tax attributable to owners grew 13.5% YoY to Rs 19,850 crore. "
            "Reported EPS stood at Rs 29.36. Retail segment store footfalls grew 18% YoY."
        ),
        expected_revenue_cr=235481.00,
        expected_ebitda_cr=43934.00,
        expected_pat_cr=19850.00,
        expected_ebitda_margin_pct=18.66,
        expected_yoy_revenue_pct=11.20,
        expected_yoy_pat_pct=13.50,
        expected_eps=29.36,
        expected_headline_surprise="POSITIVE",
    ),
    # 4. HDFCBANK - Banking (Steady asset quality, Positive)
    EvalEarningsReportItem(
        id="eval_earn_04",
        ticker="HDFCBANK",
        company_name="HDFC Bank Ltd",
        period="Q2 FY27",
        report_text=(
            "HDFC Bank declared its standalone financial results for Q2 FY27. Total revenue (net interest income + other income) "
            "stood at Rs 40,115 crore, climbing 10.8% YoY. Operating profit before provisions (EBITDA equivalent) reached "
            "Rs 23,266 crore with an operating margin of 58.00%. Profit after tax (PAT) jumped 12.4% YoY to "
            "Rs 16,821 crore. Standalone EPS was reported at Rs 22.10. Gross NPA declined 4 bps to 1.32%."
        ),
        expected_revenue_cr=40115.00,
        expected_ebitda_cr=23266.00,
        expected_pat_cr=16821.00,
        expected_ebitda_margin_pct=58.00,
        expected_yoy_revenue_pct=10.80,
        expected_yoy_pat_pct=12.40,
        expected_eps=22.10,
        expected_headline_surprise="POSITIVE",
    ),
    # 5. ICICIBANK - Banking (Strong Outperformance, Positive)
    EvalEarningsReportItem(
        id="eval_earn_05",
        ticker="ICICIBANK",
        company_name="ICICI Bank Ltd",
        period="Q2 FY27",
        report_text=(
            "ICICI Bank Q2 FY27 net profit surges 14.5% YoY to Rs 11,746 crore. Total net revenue advanced 13.2% YoY "
            "to Rs 26,110 crore. Core operating profit (EBITDA equivalent) stood at Rs 16,042 crore, delivering a "
            "margin of 61.44%. Reported EPS was Rs 16.70. Net interest margin stood healthy at 4.36%."
        ),
        expected_revenue_cr=26110.00,
        expected_ebitda_cr=16042.00,
        expected_pat_cr=11746.00,
        expected_ebitda_margin_pct=61.44,
        expected_yoy_revenue_pct=13.20,
        expected_yoy_pat_pct=14.50,
        expected_eps=16.70,
        expected_headline_surprise="POSITIVE",
    ),
    # 6. TATAMOTORS - Auto (JLR volumes drive beat, Positive)
    EvalEarningsReportItem(
        id="eval_earn_06",
        ticker="TMPV",
        company_name="Tata Motors Ltd",
        period="Q2 FY27",
        report_text=(
            "Tata Motors consolidated Q2 FY27 financial results: Revenue from operations stood at Rs 101,450 crore, "
            "up 9.4% YoY. EBITDA rose to Rs 14,812 crore, yielding an operating margin of 14.60%. "
            "Consolidated PAT rose 18.2% YoY to Rs 4,450 crore. Basic EPS came in at Rs 11.60. "
            "Free cash flow in JLR reached GBP 450 million for the quarter."
        ),
        expected_revenue_cr=101450.00,
        expected_ebitda_cr=14812.00,
        expected_pat_cr=4450.00,
        expected_ebitda_margin_pct=14.60,
        expected_yoy_revenue_pct=9.40,
        expected_yoy_pat_pct=18.20,
        expected_eps=11.60,
        expected_headline_surprise="POSITIVE",
    ),
    # 7. LT - Infrastructure / Capital Goods (Strong Order Inflow, Positive)
    EvalEarningsReportItem(
        id="eval_earn_07",
        ticker="LT",
        company_name="Larsen & Toubro Ltd",
        period="Q2 FY27",
        report_text=(
            "Larsen & Toubro (L&T) recorded consolidated revenue from operations of Rs 61,555 crore for Q2 FY27, "
            "registering a YoY growth of 20.6%. Operating EBITDA stood at Rs 6,340 crore with an EBITDA margin "
            "of 10.30%. Consolidated net profit (PAT) increased 5.4% YoY to Rs 3,395 crore. EPS was Rs 24.70. "
            "Order book reached a milestone of Rs 5.1 lakh crore."
        ),
        expected_revenue_cr=61555.00,
        expected_ebitda_cr=6340.00,
        expected_pat_cr=3395.00,
        expected_ebitda_margin_pct=10.30,
        expected_yoy_revenue_pct=20.60,
        expected_yoy_pat_pct=5.40,
        expected_eps=24.70,
        expected_headline_surprise="POSITIVE",
    ),
    # 8. BHARTIARTL - Telecom (ARPU expansion, Positive)
    EvalEarningsReportItem(
        id="eval_earn_08",
        ticker="BHARTIARTL",
        company_name="Bharti Airtel Ltd",
        period="Q2 FY27",
        report_text=(
            "Bharti Airtel announces Q2 FY27 results. Consolidated revenue grew 11.9% YoY to Rs 41,340 crore. "
            "EBITDA increased to Rs 21,840 crore, achieving an EBITDA margin of 52.83%. Consolidated Net Profit (PAT) "
            "surged 168.0% YoY to Rs 3,593 crore. Basic EPS stood at Rs 7.40. India mobile ARPU improved to Rs 211."
        ),
        expected_revenue_cr=41340.00,
        expected_ebitda_cr=21840.00,
        expected_pat_cr=3593.00,
        expected_ebitda_margin_pct=52.83,
        expected_yoy_revenue_pct=11.90,
        expected_yoy_pat_pct=168.00,
        expected_eps=7.40,
        expected_headline_surprise="POSITIVE",
    ),
    # 9. ITC - FMCG / Cigarettes (Steady, Neutral)
    EvalEarningsReportItem(
        id="eval_earn_09",
        ticker="ITC",
        company_name="ITC Limited",
        period="Q2 FY27",
        report_text=(
            "ITC Limited published its Q2 FY27 financial performance. Gross revenue from operations climbed 8.5% YoY "
            "to Rs 19,328 crore. EBITDA stood at Rs 6,335 crore with an EBITDA margin of 32.78%. "
            "Net profit (PAT) increased 3.1% YoY to Rs 5,078 crore. Earnings per share was Rs 4.02. "
            "Cigarette volume witnessed steady 3% uptick while agri commodity exports experienced headwinds."
        ),
        expected_revenue_cr=19328.00,
        expected_ebitda_cr=6335.00,
        expected_pat_cr=5078.00,
        expected_ebitda_margin_pct=32.78,
        expected_yoy_revenue_pct=8.50,
        expected_yoy_pat_pct=3.10,
        expected_eps=4.02,
        expected_headline_surprise="NEUTRAL",
    ),
    # 10. HINDUNILVR - FMCG (Muted rural demand, Neutral)
    EvalEarningsReportItem(
        id="eval_earn_10",
        ticker="HINDUNILVR",
        company_name="Hindustan Unilever Ltd",
        period="Q2 FY27",
        report_text=(
            "Hindustan Unilever Limited (HUL) reported standalone revenue of Rs 15,319 crore for Q2 FY27, up 1.5% YoY. "
            "EBITDA for the quarter was Rs 3,647 crore, reflecting a margin of 23.81%. "
            "Profit after tax (PAT) declined 2.4% YoY to Rs 2,612 crore. Standalone EPS was Rs 11.12. "
            "Underlying volume growth stood at 2% amid gradual rural recovery."
        ),
        expected_revenue_cr=15319.00,
        expected_ebitda_cr=3647.00,
        expected_pat_cr=2612.00,
        expected_ebitda_margin_pct=23.81,
        expected_yoy_revenue_pct=1.50,
        expected_yoy_pat_pct=-2.40,
        expected_eps=11.12,
        expected_headline_surprise="NEUTRAL",
    ),
    # 11. MARUTI - Auto (Small-car softness, Neutral)
    EvalEarningsReportItem(
        id="eval_earn_11",
        ticker="MARUTI",
        company_name="Maruti Suzuki India Ltd",
        period="Q2 FY27",
        report_text=(
            "Maruti Suzuki India Limited announces Q2 FY27 financial results: Net sales revenue stood at Rs 37,202 crore, "
            "up 0.4% YoY. Operating profit (EBITDA) was Rs 4,417 crore, delivering an EBITDA margin of 11.87%. "
            "Net profit (PAT) contracted 17.4% YoY to Rs 3,069 crore due to higher promotional spending. "
            "Reported EPS was Rs 118.20. SUV share in total sales rose to 54%."
        ),
        expected_revenue_cr=37202.00,
        expected_ebitda_cr=4417.00,
        expected_pat_cr=3069.00,
        expected_ebitda_margin_pct=11.87,
        expected_yoy_revenue_pct=0.40,
        expected_yoy_pat_pct=-17.40,
        expected_eps=118.20,
        expected_headline_surprise="NEUTRAL",
    ),
    # 12. TATASTEEL - Metals (European weakness, Negative)
    EvalEarningsReportItem(
        id="eval_earn_12",
        ticker="TATASTEEL",
        company_name="Tata Steel Ltd",
        period="Q2 FY27",
        report_text=(
            "Tata Steel reports Q2 FY27 performance: Consolidated revenue from operations fell 3.2% YoY to "
            "Rs 53,905 crore. Consolidated EBITDA declined to Rs 6,240 crore with an EBITDA margin of 11.58%. "
            "Net profit after tax (PAT) dropped 23.5% YoY to Rs 759 crore. Basic EPS stood at Rs 1.42. "
            "European deliveries faced margin compression while Indian operations maintained robust volume."
        ),
        expected_revenue_cr=53905.00,
        expected_ebitda_cr=6240.00,
        expected_pat_cr=759.00,
        expected_ebitda_margin_pct=11.58,
        expected_yoy_revenue_pct=-3.20,
        expected_yoy_pat_pct=-23.50,
        expected_eps=1.42,
        expected_headline_surprise="NEGATIVE",
    ),
    # 13. SBIN - PSU Banking (Treasury gains, Positive)
    EvalEarningsReportItem(
        id="eval_earn_13",
        ticker="SBIN",
        company_name="State Bank of India",
        period="Q2 FY27",
        report_text=(
            "State Bank of India (SBI) reported strong Q2 FY27 results. Total revenue reached Rs 112,450 crore, up 14.2% YoY. "
            "Operating profit before provisions (EBITDA) stood at Rs 28,120 crore with a 25.01% margin. "
            "Net profit (PAT) increased 12.8% YoY to Rs 18,331 crore. EPS stood at Rs 22.45. "
            "Gross NPA reduced significantly to 2.13% from 2.55% a year ago."
        ),
        expected_revenue_cr=112450.00,
        expected_ebitda_cr=28120.00,
        expected_pat_cr=18331.00,
        expected_ebitda_margin_pct=25.01,
        expected_yoy_revenue_pct=14.20,
        expected_yoy_pat_pct=12.80,
        expected_eps=22.45,
        expected_headline_surprise="POSITIVE",
    ),
    # 14. SUNPHARMA - Pharma (US generic & specialty growth, Positive)
    EvalEarningsReportItem(
        id="eval_earn_14",
        ticker="SUNPHARMA",
        company_name="Sun Pharmaceutical Industries Ltd",
        period="Q2 FY27",
        report_text=(
            "Sun Pharma announces Q2 FY27 financial results: Consolidated revenue from operations rose 9.0% YoY to "
            "Rs 13,291 crore. Operating EBITDA stood at Rs 3,939 crore, reflecting an operating margin of 29.64%. "
            "Consolidated net profit (PAT) grew 28.0% YoY to Rs 3,040 crore. Reported EPS was Rs 12.67. "
            "Global specialty sales climbed 19.2% YoY to $286 million."
        ),
        expected_revenue_cr=13291.00,
        expected_ebitda_cr=3939.00,
        expected_pat_cr=3040.00,
        expected_ebitda_margin_pct=29.64,
        expected_yoy_revenue_pct=9.00,
        expected_yoy_pat_pct=28.00,
        expected_eps=12.67,
        expected_headline_surprise="POSITIVE",
    ),
    # 15. KOTAKBANK - Banking (NIM contraction, Neutral)
    EvalEarningsReportItem(
        id="eval_earn_15",
        ticker="KOTAKBANK",
        company_name="Kotak Mahindra Bank Ltd",
        period="Q2 FY27",
        report_text=(
            "Kotak Mahindra Bank standalone Q2 FY27 results: Total net revenue rose 11.5% YoY to Rs 9,214 crore. "
            "Operating profit was Rs 4,912 crore with an operating margin of 53.31%. "
            "Net profit (PAT) grew 4.8% YoY to Rs 3,344 crore. Reported EPS was Rs 16.82. "
            "Net interest margin contracted 15 bps QoQ to 4.91%."
        ),
        expected_revenue_cr=9214.00,
        expected_ebitda_cr=4912.00,
        expected_pat_cr=3344.00,
        expected_ebitda_margin_pct=53.31,
        expected_yoy_revenue_pct=11.50,
        expected_yoy_pat_pct=4.80,
        expected_eps=16.82,
        expected_headline_surprise="NEUTRAL",
    ),
    # 16. AXISBANK - Banking (Credit costs low, Positive)
    EvalEarningsReportItem(
        id="eval_earn_16",
        ticker="AXISBANK",
        company_name="Axis Bank Ltd",
        period="Q2 FY27",
        report_text=(
            "Axis Bank declared Q2 FY27 financial results: Net revenue expanded 12.0% YoY to Rs 18,125 crore. "
            "Operating profit stood at Rs 10,712 crore with an operating margin of 59.10%. "
            "Net profit (PAT) advanced 18.0% YoY to Rs 6,917 crore. Standalone EPS was Rs 22.40. "
            "Return on Assets (RoA) sustained above 1.80% for the fourth consecutive quarter."
        ),
        expected_revenue_cr=18125.00,
        expected_ebitda_cr=10712.00,
        expected_pat_cr=6917.00,
        expected_ebitda_margin_pct=59.10,
        expected_yoy_revenue_pct=12.00,
        expected_yoy_pat_pct=18.00,
        expected_eps=22.40,
        expected_headline_surprise="POSITIVE",
    ),
    # 17. BAJFINANCE - NBFC (AUM growth 29%, Positive)
    EvalEarningsReportItem(
        id="eval_earn_17",
        ticker="BAJFINANCE",
        company_name="Bajaj Finance Ltd",
        period="Q2 FY27",
        report_text=(
            "Bajaj Finance reports robust Q2 FY27 numbers: Total revenue from operations surged 27.7% YoY to "
            "Rs 17,095 crore. Operating profit before provisions (EBITDA) stood at Rs 7,341 crore (margin 42.94%). "
            "Consolidated net profit (PAT) increased 13.0% YoY to Rs 4,014 crore. Reported EPS was Rs 64.80. "
            "Assets under management (AUM) crossed Rs 3.73 lakh crore."
        ),
        expected_revenue_cr=17095.00,
        expected_ebitda_cr=7341.00,
        expected_pat_cr=4014.00,
        expected_ebitda_margin_pct=42.94,
        expected_yoy_revenue_pct=27.70,
        expected_yoy_pat_pct=13.00,
        expected_eps=64.80,
        expected_headline_surprise="POSITIVE",
    ),
    # 18. WIPRO - IT Services (Revenue decline, Negative)
    EvalEarningsReportItem(
        id="eval_earn_18",
        ticker="WIPRO",
        company_name="Wipro Limited",
        period="Q2 FY27",
        report_text=(
            "Wipro Limited announced Q2 FY27 results: Gross revenue from operations declined 1.0% YoY to "
            "Rs 22,302 crore. EBITDA stood at Rs 3,746 crore with an EBITDA margin of 16.80%. "
            "Net profit (PAT) fell 6.2% YoY to Rs 3,209 crore. Reported EPS was Rs 6.14. "
            "Consulting business revenue faced discretionary IT spending moderation."
        ),
        expected_revenue_cr=22302.00,
        expected_ebitda_cr=3746.00,
        expected_pat_cr=3209.00,
        expected_ebitda_margin_pct=16.80,
        expected_yoy_revenue_pct=-1.00,
        expected_yoy_pat_pct=-6.20,
        expected_eps=6.14,
        expected_headline_surprise="NEGATIVE",
    ),
    # 19. HCLTECH - IT Services (Services momentum, Positive)
    EvalEarningsReportItem(
        id="eval_earn_19",
        ticker="HCLTECH",
        company_name="HCL Technologies Ltd",
        period="Q2 FY27",
        report_text=(
            "HCL Technologies Q2 FY27 financial performance: Consolidated revenue grew 8.2% YoY to Rs 28,862 crore. "
            "Operating EBITDA reached Rs 5,368 crore with an EBITDA margin of 18.60%. "
            "Net profit after tax (PAT) rose 10.5% YoY to Rs 4,235 crore. Diluted EPS was Rs 15.62. "
            "Services business grew 1.6% QoQ in constant currency."
        ),
        expected_revenue_cr=28862.00,
        expected_ebitda_cr=5368.00,
        expected_pat_cr=4235.00,
        expected_ebitda_margin_pct=18.60,
        expected_yoy_revenue_pct=8.20,
        expected_yoy_pat_pct=10.50,
        expected_eps=15.62,
        expected_headline_surprise="POSITIVE",
    ),
    # 20. TITAN - Consumer Discretionary (Gold duty impact, Neutral)
    EvalEarningsReportItem(
        id="eval_earn_20",
        ticker="TITAN",
        company_name="Titan Company Ltd",
        period="Q2 FY27",
        report_text=(
            "Titan Company Limited reported Q2 FY27 revenue from operations of Rs 13,473 crore, up 13.4% YoY. "
            "Operating EBITDA stood at Rs 1,354 crore with an EBITDA margin of 10.05%. "
            "Net profit (PAT) fell 23.1% YoY to Rs 704 crore due to one-off customs duty inventory losses. "
            "Reported EPS was Rs 7.94. Jewellery buyer growth remained healthy at 16% YoY."
        ),
        expected_revenue_cr=13473.00,
        expected_ebitda_cr=1354.00,
        expected_pat_cr=704.00,
        expected_ebitda_margin_pct=10.05,
        expected_yoy_revenue_pct=13.40,
        expected_yoy_pat_pct=-23.10,
        expected_eps=7.94,
        expected_headline_surprise="NEUTRAL",
    ),
]
