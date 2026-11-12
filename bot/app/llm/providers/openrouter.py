"""OpenRouter LLM provider implementation (tertiary free fallback)."""

import logging
import time
from typing import Any

import httpx

from app.llm.providers.base import BaseLLMProvider
from app.llm.types import LLMProviderError, ProviderResult

logger = logging.getLogger(__name__)

DEFAULT_OPENROUTER_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterProvider(BaseLLMProvider):
    """OpenRouter free-tier endpoint integration via httpx."""

    def __init__(
        self, api_key: str | None = None, default_model: str = DEFAULT_OPENROUTER_MODEL
    ) -> None:
        self._api_key = api_key
        self._default_model = default_model

    @property
    def name(self) -> str:
        return "openrouter"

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
            raise LLMProviderError("OpenRouter API key is not configured in settings")

        target_model = model or self._default_model
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://project-vantage.pages.dev",
            "X-Title": "Project Vantage",
        }

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        body: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_output_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        start_time = time.perf_counter()
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(OPENROUTER_API_URL, headers=headers, json=body)
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            logger.error("OpenRouter network failure (%d ms): %s", latency_ms, exc)
            raise LLMProviderError(f"OpenRouter network error: {exc}") from exc

        latency_ms = int((time.perf_counter() - start_time) * 1000)

        if resp.status_code != 200:
            logger.error("OpenRouter returned HTTP %d: %s", resp.status_code, resp.text)
            raise LLMProviderError(f"OpenRouter HTTP {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise LLMProviderError(f"OpenRouter returned no choices: {data}")

        content = choices[0].get("message", {}).get("content", "")

        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        return ProviderResult(
            content=content,
            provider="openrouter",
            model=target_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=0.0,
        )

