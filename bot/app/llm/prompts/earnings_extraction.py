"""Versioned prompt template and Pydantic schema for corporate earnings extraction (WP-51)."""

from typing import Literal

from pydantic import BaseModel, Field

EARNINGS_PROMPT_VERSION = "v1"

EARNINGS_SYSTEM_PROMPT_V1 = """\
You are an expert financial forensic analyst analyzing quarterly earnings results
of Indian NSE listed companies.
Extract the key financial figures from the provided earnings text into ONLY valid JSON
matching this schema:
{
  "ticker": "NSE Ticker symbol",
  "period": "e.g. Q2 FY27",
  "revenue_cr": float (net sales / revenue from operations in INR Crores),
  "ebitda_cr": float (operating profit before interest, tax, dep in INR Crores),
  "pat_cr": float (profit after tax in INR Crores),
  "ebitda_margin_pct": float (EBITDA margin percentage),
  "yoy_revenue_growth_pct": float (YoY percentage change),
  "yoy_pat_growth_pct": float (YoY percentage change),
  "qoq_revenue_growth_pct": float or null,
  "qoq_pat_growth_pct": float or null,
  "eps": float (reported Basic EPS in INR) or null,
  "guidance_summary": "One sentence summary of management guidance" or null,
  "one_offs": ["List of exceptional items if any"],
  "headline_surprise": "positive" | "neutral" | "negative"
}
Do not include commentary or markdown outside the JSON object.
"""


class EarningsExtractionResult(BaseModel):
    """Structured financial results extracted from quarterly earnings filing."""

    ticker: str = Field(description="NSE symbol, e.g. 'TCS'")
    period: str = Field(description="Quarterly period, e.g. 'Q2 FY27'")
    revenue_cr: float = Field(description="Revenue from operations in INR Crores")
    ebitda_cr: float = Field(description="EBITDA in INR Crores")
    pat_cr: float = Field(description="PAT in INR Crores")
    ebitda_margin_pct: float = Field(description="EBITDA Margin percentage")
    yoy_revenue_growth_pct: float = Field(description="YoY revenue growth %")
    yoy_pat_growth_pct: float = Field(description="YoY PAT growth %")
    qoq_revenue_growth_pct: float | None = None
    qoq_pat_growth_pct: float | None = None
    eps: float | None = None
    guidance_summary: str | None = None
    one_offs: list[str] = Field(default_factory=list)
    headline_surprise: Literal["positive", "neutral", "negative"] = "neutral"


def format_earnings_prompt(ticker: str, text: str, quarter: str | None = None) -> str:
    """Formats corporate announcement text into an earnings extraction prompt."""
    quarter_hint = f"Expected Period: {quarter}\n" if quarter else ""
    return f"Company Ticker: {ticker}\n{quarter_hint}\nFiling Text:\n{text[:6000]}"

