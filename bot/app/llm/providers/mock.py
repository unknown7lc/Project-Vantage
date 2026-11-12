"""Mock LLM provider for unit tests and keyless local development."""

import json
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

