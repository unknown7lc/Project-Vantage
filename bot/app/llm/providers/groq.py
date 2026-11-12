"""Groq LLM provider implementation (high-speed secondary fallback)."""

import logging
import time
from typing import Any

import httpx

from app.llm.providers.base import BaseLLMProvider
from app.llm.types import LLMProviderError, ProviderResult

logger = logging.getLogger(__name__)

DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqProvider(BaseLLMProvider):
    """Groq OpenAI-compatible Chat Completions REST API integration via httpx."""

    def __init__(self, api_key: str | None = None, default_model: str = DEFAULT_GROQ_MODEL) -> None:
        self._api_key = api_key
        self._default_model = default_model

    @property
    def name(self) -> str:
        return "groq"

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
            raise LLMProviderError("Groq API key is not configured in settings")

        target_model = model or self._default_model
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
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
                resp = client.post(GROQ_API_URL, headers=headers, json=body)
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            logger.error("Groq request network failure (%d ms): %s", latency_ms, exc)
            raise LLMProviderError(f"Groq network error: {exc}") from exc

        latency_ms = int((time.perf_counter() - start_time) * 1000)

        if resp.status_code != 200:
            logger.error("Groq API returned HTTP %d: %s", resp.status_code, resp.text)
            raise LLMProviderError(f"Groq HTTP {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise LLMProviderError(f"Groq returned no choices: {data}")

        content = choices[0].get("message", {}).get("content", "")

        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        return ProviderResult(
            content=content,
            provider="groq",
            model=target_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=0.0,
        )

