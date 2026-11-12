"""Abstract base class for LLM providers."""

from abc import ABC, abstractmethod

from app.llm.types import ProviderResult


class BaseLLMProvider(ABC):
    """Abstract interface all LLM providers (Gemini, Groq, OpenRouter, Mock) implement."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier, e.g. 'gemini', 'groq', 'openrouter', 'mock'."""

    @property
    @abstractmethod
    def default_model(self) -> str:
        """Default model identifier."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Returns True if the required API credentials exist."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_output_tokens: int = 1024,
        temperature: float = 0.1,
        json_mode: bool = True,
        model: str | None = None,
    ) -> ProviderResult:
        """Synchronously generates text from the LLM provider."""

