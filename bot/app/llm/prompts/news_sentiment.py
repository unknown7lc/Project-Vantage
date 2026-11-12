"""Versioned prompt template and Pydantic schema for news sentiment scoring (WP-42)."""

from typing import Literal

from pydantic import BaseModel, Field

NEWS_SENTIMENT_PROMPT_VERSION = "v1"

NEWS_SENTIMENT_SYSTEM_PROMPT_V1 = """\
You are an expert quantitative financial analyst specializing in Indian equity markets (NSE).
Analyze the provided news headline and text.
Evaluate its direct, near-term price impact on affected NIFTY 50 tickers.
Return ONLY valid JSON matching this schema:
{
  "tickers": ["SYMBOL1"],
  "event_type": "earnings_upgrade" | "guidance_change" | "regulatory" | "contract_win" |
                "analyst_rating" | "macro" | "other",
  "sentiment": float between -1.0 (strongly negative) and +1.0 (strongly positive), 0.0 is neutral,
  "materiality": "low" | "medium" | "high",
  "horizon": "intraday" | "swing",
  "confidence": float between 0.0 and 1.0,
  "rationale": "One concise sentence explaining the specific catalyst.",
  "source_reliability": float between 0.0 and 1.0
}
Do not include commentary or markdown outside the JSON object.
"""


class NewsSentimentResult(BaseModel):
    """Structured output for financial news sentiment and materiality."""

    tickers: list[str] = Field(description="NSE tickers directly affected, e.g. ['RELIANCE']")
    event_type: str = Field(description="Category of corporate or market event")
    sentiment: float = Field(
        ge=-1.0, le=1.0, description="Directional polarity: -1.0 (bearish) to +1.0 (bullish)"
    )
    materiality: Literal["low", "medium", "high"] = Field(description="Expected price impact")
    horizon: Literal["intraday", "swing"] = Field(description="Trading horizon most impacted")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score of assessment")
    rationale: str = Field(description="One-line explanation of catalyst")
    source_reliability: float = Field(default=0.8, ge=0.0, le=1.0)


def format_news_prompt(
    title: str,
    body: str,
    source: str = "exchange",
    published_at: str | None = None,
) -> str:
    """Formats news text into a structured prompt."""
    date_str = f"Date: {published_at}\n" if published_at else ""
    return (
        f"Source: {source}\n"
        f"{date_str}"
        f"Headline: {title}\n\n"
        f"Body:\n{body[:1500]}"
    )
