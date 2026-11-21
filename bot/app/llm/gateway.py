"""LLM Gateway orchestrator: provider chain, quota management, JSON repair, cache (WP-40)."""

import contextlib
import json
import logging
import re
import uuid
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app import config_service as cfg
from app.llm.cache import compute_prompt_hash, get_cached_response, set_cached_response
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.gemini import DEFAULT_GEMINI_MODEL, GeminiProvider
from app.llm.providers.groq import GroqProvider
from app.llm.providers.mock import MockLLMProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.llm.quota import assert_quota_available, circuit_breaker
from app.llm.types import (
    LLMError,
    LLMParseError,
    LLMProviderError,
    LLMResponse,
    QuotaExceededError,
)
from app.models import LLMCall
from app.settings import Settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def repair_json_content(raw: str) -> str:
    """Strips markdown code blocks, trims surrounding prose, and fixes minor formatting."""
    if not raw or not raw.strip():
        return "{}"

    text = raw.strip()

    # 1. Strip ```json ... ``` or ``` ... ``` code blocks
    code_block_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if code_block_match:
        text = code_block_match.group(1).strip()

    # Fast path: already valid JSON
    with contextlib.suppress(json.JSONDecodeError, ValueError):
        json.loads(text)
        return text

    # 2. Extract candidate substring: JSON object {...} or JSON array [...]
    start_brace = text.find("{")
    end_brace = text.rfind("}")
    obj_candidate = (
        text[start_brace : end_brace + 1]
        if (start_brace != -1 and end_brace > start_brace)
        else None
    )

    start_bracket = text.find("[")
    end_bracket = text.rfind("]")
    arr_candidate = (
        text[start_bracket : end_bracket + 1]
        if (start_bracket != -1 and end_bracket > start_bracket)
        else None
    )

    def try_parse(candidate: str | None) -> tuple[bool, str]:
        if not candidate:
            return False, ""
        try:
            json.loads(candidate)
            return True, candidate
        except Exception:
            cleaned = re.sub(r",\s*([\]}])", r"\1", candidate)
            try:
                json.loads(cleaned)
                return True, cleaned
            except Exception:
                return False, cleaned

    # Check candidates
    if obj_candidate and not (
        arr_candidate and start_bracket < start_brace and end_bracket > end_brace
    ):
        ok, res = try_parse(obj_candidate)
        if ok:
            return res
        if arr_candidate:
            ok_arr, res_arr = try_parse(arr_candidate)
            if ok_arr:
                return res_arr
        return res
    elif arr_candidate:
        ok_arr, res_arr = try_parse(arr_candidate)
        if ok_arr:
            return res_arr
        if obj_candidate:
            ok_obj, res_obj = try_parse(obj_candidate)
            if ok_obj:
                return res_obj
        return res_arr

    # 3. Clean common trailing commas before closing braces/brackets fallback
    return re.sub(r",\s*([\]}])", r"\1", text)


class LLMGateway:
    """Provider-agnostic LLM Gateway adhering to Project Vantage Plan M7 / WP-40."""

    def __init__(
        self,
        settings: Settings,
        custom_providers: dict[str, BaseLLMProvider] | None = None,
    ) -> None:
        self._settings = settings

        # Initialize provider instances
        self._providers: dict[str, BaseLLMProvider] = {}
        if custom_providers:
            self._providers.update(custom_providers)
        else:
            self._providers["gemini"] = GeminiProvider(
                api_key=settings.gemini_api_key,
                default_model=settings.gemini_model,
            )
            self._providers["groq"] = GroqProvider(api_key=settings.groq_api_key)
            self._providers["openrouter"] = OpenRouterProvider(
                api_key=settings.openrouter_api_key
            )
            self._providers["mock"] = MockLLMProvider()

    def get_provider(self, name: str) -> BaseLLMProvider | None:
        return self._providers.get(name)

    def register_provider(self, provider: BaseLLMProvider) -> None:
        self._providers[provider.name] = provider

    def _resolve_provider_order(
        self, session: Session, entries: dict[str, Any] | None = None
    ) -> list[str]:
        """Reads priority chain from config registry or defaults."""
        if entries is None:
            entries = {e.key: e.value for e in cfg.list_entries(session)}
        priority_str = entries.get("llm.provider_priority", "gemini,groq,openrouter")
        providers = [p.strip().lower() for p in str(priority_str).split(",") if p.strip()]

        # Include any registered custom providers (e.g. mock) that are not in the chain
        for p in self._providers:
            if p not in providers:
                providers.append(p)

        return providers

    def _get_daily_cap(
        self, session: Session, entries: dict[str, Any] | None = None
    ) -> int:
        if entries is None:
            entries = {e.key: e.value for e in cfg.list_entries(session)}
        cfg_cap = int(entries.get("llm.daily_call_cap", self._settings.llm_calls_limit))
        return min(cfg_cap, self._settings.llm_calls_limit)

    def _is_cache_enabled(
        self, session: Session, entries: dict[str, Any] | None = None
    ) -> bool:
        if entries is None:
            entries = {e.key: e.value for e in cfg.list_entries(session)}
        val = entries.get("llm.cache_enabled", self._settings.llm_cache_enabled)
        return bool(val)

    def _get_gemini_model(
        self, session: Session, entries: dict[str, Any] | None = None
    ) -> str:
        if entries is None:
            entries = {e.key: e.value for e in cfg.list_entries(session)}
        raw_model = entries.get("llm.gemini_model")
        if raw_model is not None and str(raw_model).strip():
            return str(raw_model).strip()
        default = self._settings.gemini_model
        if default and str(default).strip():
            return str(default).strip()
        return DEFAULT_GEMINI_MODEL

    def complete(
        self,
        prompt: str,
        session: Session,
        system_prompt: str | None = None,
        prompt_name: str = "generic",
        prompt_version: str = "v1",
        response_schema: type[T] | None = None,
        max_output_tokens: int = 1024,
        temperature: float = 0.1,
        force_provider: str | None = None,
        bypass_cache: bool = False,
        model: str | None = None,
    ) -> LLMResponse:
        """Executes LLM call with quota enforcement, cache, and multi-provider fallback."""
        # Single database read for all configuration entries
        entries = {e.key: e.value for e in cfg.list_entries(session)}
        schema_name = response_schema.__name__ if response_schema else None
        p_hash = compute_prompt_hash(prompt, system_prompt, schema_name)
        daily_cap = self._get_daily_cap(session, entries)
        use_cache = self._is_cache_enabled(session, entries) and not bypass_cache

        # 1. Check Cache
        if use_cache:
            cached_row = get_cached_response(session, p_hash)
            if cached_row:
                parsed_obj: Any = None
                if response_schema:
                    try:
                        parsed_obj = response_schema.model_validate_json(
                            cached_row.response_json
                        )
                    except ValidationError:
                        parsed_obj = None

                # Log CACHE_HIT audit record
                call_log = LLMCall(
                    id=f"call_{uuid.uuid4().hex[:12]}",
                    prompt_name=prompt_name,
                    prompt_version=prompt_version,
                    provider=cached_row.provider,
                    model=cached_row.model,
                    prompt_hash=p_hash,
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=0,
                    status="CACHE_HIT",
                )
                session.add(call_log)
                session.commit()

                return LLMResponse(
                    content=cached_row.response_json,
                    parsed=parsed_obj,
                    provider=cached_row.provider,
                    model=cached_row.model,
                    latency_ms=0,
                    input_tokens=0,
                    output_tokens=0,
                    cached=True,
                    prompt_hash=p_hash,
                )

        # 2. Check Daily Free-Tier Quota Cap
        try:
            assert_quota_available(session, daily_cap)
        except QuotaExceededError as exc:
            # Audit quota exhaustion breach attempt
            call_log = LLMCall(
                id=f"call_{uuid.uuid4().hex[:12]}",
                prompt_name=prompt_name,
                prompt_version=prompt_version,
                provider="none",
                model="none",
                prompt_hash=p_hash,
                status="QUOTA_EXCEEDED",
                error_message=str(exc),
            )
            session.add(call_log)
            session.commit()
            raise

        # 3. Resolve Provider Priority Chain
        if force_provider:
            provider_chain = [force_provider.lower()]
        else:
            provider_chain = self._resolve_provider_order(session, entries)

        provider_errors: list[str] = []

        # 4. Iterate Provider Fallback Chain
        for p_name in provider_chain:
            provider = self._providers.get(p_name)
            if not provider or not provider.is_configured():
                continue

            if not circuit_breaker.is_available(p_name):
                logger.info("Skipping provider '%s' (circuit breaker open)", p_name)
                continue

            target_model: str | None = None
            if model and str(model).strip():
                target_model = str(model).strip()
            elif p_name == "gemini":
                target_model = self._get_gemini_model(session, entries)

            try:
                generate_kwargs: dict[str, Any] = {
                    "prompt": prompt,
                    "system_prompt": system_prompt,
                    "max_output_tokens": max_output_tokens,
                    "temperature": temperature,
                    "json_mode": bool(response_schema),
                }
                if target_model:
                    generate_kwargs["model"] = target_model

                res = provider.generate(**generate_kwargs)
                circuit_breaker.record_success(p_name)

                # 5. Schema Validation & Repair
                cleaned_content = repair_json_content(res.content)
                parsed_obj = None

                if response_schema:
                    try:
                        parsed_obj = response_schema.model_validate_json(cleaned_content)
                    except ValidationError as ve:
                        # Attempt one repair: try loads then validate
                        try:
                            raw_dict = json.loads(cleaned_content)
                            if (
                                isinstance(raw_dict, list)
                                and hasattr(response_schema, "model_fields")
                                and "items" in response_schema.model_fields
                            ):
                                raw_dict = {"items": raw_dict}
                            parsed_obj = response_schema.model_validate(raw_dict)
                        except Exception as re_err:
                            logger.warning(
                                "Provider '%s' output failed schema validation: %s. "
                                "Falling back to next provider.",
                                p_name,
                                ve,
                            )
                            raise LLMParseError(f"Validation failure: {ve}") from re_err

                # Log successful live API call
                call_log = LLMCall(
                    id=f"call_{uuid.uuid4().hex[:12]}",
                    prompt_name=prompt_name,
                    prompt_version=prompt_version,
                    provider=res.provider,
                    model=res.model,
                    prompt_hash=p_hash,
                    input_tokens=res.input_tokens,
                    output_tokens=res.output_tokens,
                    latency_ms=res.latency_ms,
                    cost_usd=res.cost_usd,
                    status="SUCCESS",
                )
                session.add(call_log)
                session.commit()

                # Store in cache
                if use_cache:
                    set_cached_response(
                        session=session,
                        prompt_hash=p_hash,
                        prompt_name=prompt_name,
                        provider=res.provider,
                        model=res.model,
                        response_json=cleaned_content,
                        tokens=res.output_tokens,
                    )

                return LLMResponse(
                    content=cleaned_content,
                    parsed=parsed_obj,
                    provider=res.provider,
                    model=res.model,
                    latency_ms=res.latency_ms,
                    input_tokens=res.input_tokens,
                    output_tokens=res.output_tokens,
                    cached=False,
                    cost_usd=res.cost_usd,
                    prompt_hash=p_hash,
                )

            except (LLMProviderError, LLMParseError, Exception) as exc:
                circuit_breaker.record_failure(p_name)
                err_msg = str(exc)
                provider_errors.append(f"{p_name}: {err_msg}")
                logger.warning(
                    "LLM provider '%s' failed (%s). Attempting next provider in fallback chain.",
                    p_name,
                    err_msg,
                )

                # Audit failed attempt with actual attempted model
                attempted_model = target_model or getattr(
                    provider, "default_model", "unknown"
                )
                call_log = LLMCall(
                    id=f"call_{uuid.uuid4().hex[:12]}",
                    prompt_name=prompt_name,
                    prompt_version=prompt_version,
                    provider=p_name,
                    model=attempted_model,
                    prompt_hash=p_hash,
                    status="FAILED",
                    error_message=err_msg[:500],
                )
                session.add(call_log)
                session.commit()

        # All providers exhausted
        full_err = f"All LLM providers failed in fallback chain: {'; '.join(provider_errors)}"
        logger.error(full_err)
        raise LLMError(full_err)
