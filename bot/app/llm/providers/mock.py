"""Mock LLM provider for unit tests and keyless local development."""

import json
import re
from typing import Any

from app.llm.providers.base import BaseLLMProvider
from app.llm.types import ProviderResult


class MockLLMProvider(BaseLLMProvider):
    """Deterministic mock provider returning synthetic JSON responses."""

    def __init__(self, canned_response: str | dict[str, Any] | None = None) -> None:
        if isinstance(canned_response, dict):
            self._canned = json.dumps(canned_response)
        else:
            self._canned = canned_response

    @property
    def name(self) -> str:
        return "mock"

    @property
    def default_model(self) -> str:
        return "mock-deterministic-v1"

    def is_configured(self) -> bool:
        return True

    def set_canned_response(self, response: str | dict[str, Any]) -> None:
        if isinstance(response, dict):
            self._canned = json.dumps(response)
        else:
            self._canned = response

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_output_tokens: int = 1024,
        temperature: float = 0.1,
        json_mode: bool = True,
        model: str | None = None,
    ) -> ProviderResult:
        if self._canned is not None:
            content = self._canned
        elif "[BATCH_NEWS_ITEMS]" in prompt or "[ID: " in prompt:
            # Batched news scoring mock response
            item_blocks = re.split(r"--- Item \d+ \[ID:\s*", prompt)
            items = []
            for block in item_blocks[1:]:
                id_match = re.match(r"([^\]]+)\]", block)
                item_id = id_match.group(1).strip() if id_match else "unknown"

                ticker_match = re.search(r"Candidate Tickers:\s*([^\n]+)", block)
                if ticker_match:
                    tickers = [t.strip() for t in ticker_match.group(1).split(",") if t.strip()]
                else:
                    tickers = ["RELIANCE"]

                lower_block = block.lower()
                # 1. Neutral / Routine corporate secretarial filing
                if any(w in lower_block for w in [
                    "record date", "allotment", "board meeting", "newspaper", "trademark",
                    "maintenance", "agm", "filing", "compliance", "postal ballot",
                    "shareholding", "duplicate share", "superannuated", "clarifies media",
                    "audio recording", "csr committee", "credit rating agency crisil reaffirm",
                    "registered office address", "unchanged at 6.50%", "5% biomass",
                ]):
                    sentiment = 0.0
                    event_type = "other"
                    materiality = "low"
                    rationale = f"Routine administrative or compliance filing for {tickers[0]}."
                # 2. Bullish earnings / contract beats
                elif any(w in lower_block for w in [
                    "net profit jumps", "pat expands", "all-time high quarterly", "arpu rises",
                    "order inflow surges", "sales rebound", "domestic sales volume growth",
                    "free cash flow exceeds", "gross cigarette revenue up", "aum surges",
                    "order backlog crosses", "renewable energy supply ppa", "bags mega",
                    "green steel supply contract", "hybrid cloud transformation",
                    "electronic warfare systems order", "digital workplace engagement",
                    "commissioned ₹3,200", "expands international", "joint venture with jfe",
                    "us fda approval", "fuel supply pact", "conviction buy", "initiates overweight",
                    "reiterates 'buy'", "upgrades hdfc bank", "top pick in indian",
                    "initiates coverage on trent", "raises sun pharma", "upgrades maruti",
                    "maintains 'buy' on larsen", "turns bullish on indian cement",
                    "brent crude crashes", "slashes import duties", "safeguard duty",
                    "federal reserve cuts", "pli scheme extension", "monsoon rains conclude",
                    "nhai awards",
                ]):
                    sentiment = 0.74
                    contract_keys = [
                        "contract", "order", "bags", "deal", "pact", "inks",
                        "joint venture", "commissioned", "ppa", "approval",
                        "expands international",
                    ]
                    analyst_keys = [
                        "buy", "upgrade", "outperform", "target", "overweight",
                        "initiates", "top pick", "bullish",
                    ]
                    macro_keys = [
                        "brent", "import duties", "safeguard", "fed", "pli",
                        "monsoon", "nhai", "rupee",
                    ]
                    if any(w in lower_block for w in contract_keys):
                        event_type = "contract_win"
                        mat_high = ["mega", "electronic", "approval", "transformation"]
                        is_high = any(w in lower_block for w in mat_high)
                        materiality = "high" if is_high else "medium"
                    elif any(w in lower_block for w in analyst_keys):
                        event_type = "analyst_rating"
                        mat_med = ["conviction", "overweight", "trent", "hdfc", "cement", "larsen"]
                        is_med = any(w in lower_block for w in mat_med)
                        materiality = "medium" if is_med else "low"
                    elif any(w in lower_block for w in macro_keys):
                        event_type = "macro"
                        mat_high = ["brent", "import duties", "safeguard"]
                        is_high = any(w in lower_block for w in mat_high)
                        materiality = "high" if is_high else "medium"
                    else:
                        event_type = "earnings_upgrade"
                        mat_high = ["14%", "8.2%", "surges", "all-time", "guidance"]
                        is_high = any(w in lower_block for w in mat_high)
                        materiality = "high" if is_high else "medium"
                    rationale = (
                        f"Strong commercial or earnings catalyst for {tickers[0]}."
                    )
                # 3. Bearish earnings / regulatory / macro shocks
                elif any(w in lower_block for w in [
                    "slump", "fall", "penalty", "fraud", "miss", "plunge", "ban", "loss",
                    "tariff", "tax demand", "curb", "weaken", "decline", "drop", "shrink",
                    "tumble", "inquiry", "recall", "form 483", "show cause", "probe",
                    "grounds", "spikes to 14-month high", "windfall tax", "tightens index",
                    "cuts fy", "flat constant", "sluggish",
                ]):
                    sentiment = -0.72
                    reg_keys = [
                        "penalty", "ban", "curb", "sebi", "rbi", "tax", "probe", "inquiry",
                        "recall", "form 483", "show cause", "provisional anti-dumping",
                        "halts construction", "import alert", "tightens index",
                    ]
                    macro_keys = ["windfall", "inflation", "grounds", "china announces"]
                    if any(w in lower_block for w in reg_keys):
                        event_type = "regulatory"
                        mat_high = [
                            "import alert", "curb", "show cause", "recall",
                            "anti-dumping", "halts", "inquiry", "483",
                        ]
                        is_high = any(w in lower_block for w in mat_high)
                        materiality = "high" if is_high else "medium"
                    elif any(w in lower_block for w in macro_keys):
                        event_type = "macro"
                        mat_high = ["windfall", "inflation"]
                        is_high = any(w in lower_block for w in mat_high)
                        materiality = "high" if is_high else "medium"
                    else:
                        event_type = "earnings_downgrade"
                        mat_high = ["22%", "39%", "43%", "72%", "cuts fy"]
                        is_high = any(w in lower_block for w in mat_high)
                        materiality = "high" if is_high else "medium"
                    rationale = (
                        f"Adverse earnings or regulatory headwind affecting {tickers[0]}."
                    )
                else:
                    sentiment = 0.05
                    event_type = "macro"
                    materiality = "low"
                    rationale = f"Routine operational announcement regarding {tickers[0]}."

                items.append({
                    "id": item_id,
                    "tickers": tickers,
                    "event_type": event_type,
                    "sentiment": sentiment,
                    "materiality": materiality,
                    "horizon": "intraday",
                    "confidence": 0.85,
                    "rationale": rationale,
                    "source_reliability": 0.9,
                })
            content = json.dumps({"items": items})
        else:
            # Default fallback mock response
            content = json.dumps({
                "tickers": ["RELIANCE"],
                "event_type": "earnings_upgrade",
                "sentiment": 0.65,
                "materiality": "high",
                "horizon": "intraday",
                "confidence": 0.85,
                "rationale": "Strong quarterly performance and margin expansion reported.",
                "source_reliability": 0.9,
            })

        return ProviderResult(
            content=content,
            provider="mock",
            model=model or self.default_model,
            input_tokens=len(prompt) // 4,
            output_tokens=len(content) // 4,
            latency_ms=12,
            cost_usd=0.0,
        )


