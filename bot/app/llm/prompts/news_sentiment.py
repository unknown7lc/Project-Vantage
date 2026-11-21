"""Versioned prompt template and Pydantic schema for news sentiment scoring (WP-42)."""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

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

BATCH_NEWS_SENTIMENT_SYSTEM_PROMPT_V1 = """\
You are an expert quantitative financial analyst specializing in Indian equity markets (NSE).
Analyze the provided batch of news articles. For each article, evaluate its direct,
near-term price impact on affected NIFTY 50 tickers.
Return ONLY valid JSON with an "items" array matching this schema:
{
  "items": [
    {
      "id": "ITEM_ID",
      "tickers": ["SYMBOL1"],
      "event_type": "earnings_upgrade" | "guidance_change" | "regulatory" | "contract_win" |
                    "analyst_rating" | "macro" | "other",
      "sentiment": float between -1.0 (bearish) and +1.0 (bullish), 0.0 is neutral,
      "materiality": "low" | "medium" | "high",
      "horizon": "intraday" | "swing",
      "confidence": float between 0.0 and 1.0,
      "rationale": "One concise sentence explaining the specific catalyst.",
      "source_reliability": float between 0.0 and 1.0
    }
  ]
}
Do not include commentary or markdown outside the JSON object.
"""


class NewsSentimentResult(BaseModel):
    """Structured output for single financial news sentiment and materiality."""

    tickers: list[str] = Field(description="NSE tickers directly affected, e.g. ['RELIANCE']")
    event_type: str = Field(description="Category of corporate or market event")
    sentiment: float = Field(
        ge=-1.0, le=1.0, description="Directional polarity: -1.0 (bearish) to +1.0 (bullish)"
    )
    materiality: Literal["low", "medium", "high", "LOW", "MEDIUM", "HIGH"] = Field(
        description="Expected price impact"
    )
    horizon: Literal["intraday", "swing", "INTRADAY", "SWING"] = Field(
        default="intraday", description="Trading horizon most impacted"
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score of assessment")
    rationale: str = Field(description="One-line explanation of catalyst")
    source_reliability: float = Field(default=0.8, ge=0.0, le=1.0)


class BatchedNewsSentimentItem(BaseModel):
    """Structured output for one item in a batched news sentiment evaluation."""

    id: str = Field(description="Identifier of the news item being scored")
    tickers: list[str] = Field(
        default_factory=list,
        description="NSE tickers directly affected, e.g. ['RELIANCE']",
    )
    event_type: str = Field(
        default="other", description="Category of corporate or market event"
    )
    sentiment: float = Field(
        default=0.0,
        description="Directional polarity: -1.0 (bearish) to +1.0 (bullish)",
    )
    materiality: str = Field(
        default="low", description="Expected price impact: low | medium | high"
    )
    horizon: str = Field(
        default="intraday", description="Trading horizon most impacted: intraday | swing"
    )
    confidence: float = Field(
        default=0.7, description="Confidence score of assessment"
    )
    rationale: str = Field(default="", description="One-line explanation of catalyst")
    source_reliability: float = Field(default=0.8)

    @field_validator("id", mode="before")
    @classmethod
    def coerce_id(cls, v: Any) -> str:
        return str(v).strip()

    @field_validator("tickers", mode="before")
    @classmethod
    def clean_tickers(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            return [t.strip().upper() for t in v.split(",") if t.strip()]
        if isinstance(v, (list, tuple, set)):
            return [str(t).strip().upper() for t in v if str(t).strip()]
        return []

    @field_validator("sentiment", mode="before")
    @classmethod
    def clamp_sentiment(cls, v: Any) -> float:
        try:
            val = float(v)
            return max(-1.0, min(1.0, val))
        except (ValueError, TypeError):
            return 0.0

    @field_validator("confidence", mode="before")
    @classmethod
    def clamp_confidence(cls, v: Any) -> float:
        try:
            val = float(v)
            return max(0.0, min(1.0, val))
        except (ValueError, TypeError):
            return 0.7

    @field_validator("source_reliability", mode="before")
    @classmethod
    def clamp_reliability(cls, v: Any) -> float:
        try:
            val = float(v)
            return max(0.0, min(1.0, val))
        except (ValueError, TypeError):
            return 0.8


class BatchNewsSentimentResult(BaseModel):
    """Structured container for batched news sentiment scoring outputs."""

    items: list[BatchedNewsSentimentItem] = Field(
        default_factory=list, description="Collection of scored news items"
    )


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


def format_batch_news_prompt(
    items: Sequence[Any],
) -> str:
    """Formats a batch of news items into a single LLM scoring prompt."""
    lines = ["[BATCH_NEWS_ITEMS]"]
    for idx, item in enumerate(items, 1):
        item_id = getattr(item, "id", None) or (
            item.get("id") if isinstance(item, dict) else f"item_{idx}"
        )
        title = getattr(item, "title", None) or (
            item.get("title") if isinstance(item, dict) else ""
        )
        summary = getattr(item, "summary", None) or (
            item.get("summary") if isinstance(item, dict) else ""
        )
        content = getattr(item, "content", None) or (
            item.get("content") if isinstance(item, dict) else ""
        )
        body = getattr(item, "body", None) or (
            item.get("body") if isinstance(item, dict) else ""
        )
        source = getattr(item, "source", None) or (
            item.get("source") if isinstance(item, dict) else "exchange"
        )
        pub = getattr(item, "published_at", None) or (
            item.get("published_at") if isinstance(item, dict) else ""
        )
        candidate_tickers = (
            getattr(item, "candidate_tickers", None)
            or getattr(item, "tickers", None)
            or (item.get("candidate_tickers") if isinstance(item, dict) else None)
            or (item.get("tickers") if isinstance(item, dict) else [])
        )

        body_text = summary or content or body or ""
        body_snippet = str(body_text)[:500].strip()
        pub_str = f"Date: {pub}\n" if pub else ""
        ticker_hint = (
            f"Candidate Tickers: {', '.join(candidate_tickers)}\n"
            if candidate_tickers
            else ""
        )

        lines.append(
            f"--- Item {idx} [ID: {item_id}] ---\n"
            f"Source: {source}\n"
            f"{pub_str}"
            f"{ticker_hint}"
            f"Headline: {title}\n"
            f"Body:\n{body_snippet}\n"
        )
    lines.append(
        "[END_BATCH_NEWS_ITEMS]\n"
        "Evaluate each item above and return valid JSON with an 'items' array."
    )
    return "\n".join(lines)

