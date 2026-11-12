"""Data structures and domain exceptions for the LLM Gateway (WP-40)."""

from dataclasses import dataclass
from typing import Any


class LLMError(Exception):
    """Base exception for all LLM Gateway errors."""


class QuotaExceededError(LLMError):
    """Raised when daily free-tier LLM call quota is reached."""


class LLMProviderError(LLMError):
    """Raised when a specific LLM provider API fails or times out."""


class LLMParseError(LLMError):
    """Raised when LLM response fails JSON schema validation even after repair."""


@dataclass(frozen=True)
class ProviderResult:
    """Raw result returned by a concrete provider implementation."""

    content: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0


@dataclass(frozen=True)
class LLMResponse:
    """Unified response returned by the LLM Gateway to callers."""

    content: str
    parsed: Any | None
    provider: str
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cached: bool = False
    cost_usd: float = 0.0
    prompt_hash: str = ""

