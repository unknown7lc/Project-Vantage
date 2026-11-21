"""Google Gemini LLM provider implementation (primary free-tier provider)."""

import logging
import time
from typing import Any

import httpx

from app.llm.providers.base import BaseLLMProvider
from app.llm.types import LLMProviderError, ProviderResult

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider(BaseLLMProvider):
    """Google Gemini Flash REST API integration via httpx."""

    def __init__(
        self, api_key: str | None = None, default_model: str = DEFAULT_GEMINI_MODEL
    ) -> None:
        self._api_key = api_key
        self._default_model = (
            default_model.strip()
            if default_model and default_model.strip()
            else DEFAULT_GEMINI_MODEL
        )

    @property
    def name(self) -> str:
        return "gemini"

    @property
    def default_model(self) -> str:
        return self._default_model

    def is_configured(self) -> bool:
        return bool(self._api_key and self._api_key.strip())

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_output_tokens: int = 1024,
        temperature: float = 0.1,
        json_mode: bool = True,
        model: str | None = None,
    ) -> ProviderResult:
        if not self.is_configured():
            raise LLMProviderError("Gemini API key is not configured in settings")

        clean_model = model.strip() if model and model.strip() else None
        target_model = clean_model or self._default_model
        url = GEMINI_API_URL.format(model=target_model)
        headers = {"Content-Type": "application/json"}
        params = {"key": self._api_key}

        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"

        if system_prompt:
            body["system_instruction"] = {"parts": [{"text": system_prompt}]}

        start_time = time.perf_counter()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(url, headers=headers, params=params, json=body)
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            logger.error("Gemini request network failure (%d ms): %s", latency_ms, exc)
            raise LLMProviderError(f"Gemini network error: {exc}") from exc

        latency_ms = int((time.perf_counter() - start_time) * 1000)

        if resp.status_code != 200:
            logger.error("Gemini API returned HTTP %d: %s", resp.status_code, resp.text)
            raise LLMProviderError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            raise LLMProviderError(f"Gemini returned no candidates: {data}")

        finish_reason = candidates[0].get("finishReason")
        parts = candidates[0].get("content", {}).get("parts", [])
        content = "".join(p.get("text", "") for p in parts)
        if not content and finish_reason and finish_reason != "STOP":
            raise LLMProviderError(
                f"Gemini returned empty content with finishReason: {finish_reason}"
            )

        usage = data.get("usageMetadata", {})
        input_tokens = usage.get("promptTokenCount", 0)
        output_tokens = usage.get("candidatesTokenCount", 0)

        return ProviderResult(
            content=content,
            provider="gemini",
            model=target_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=0.0,
        )
