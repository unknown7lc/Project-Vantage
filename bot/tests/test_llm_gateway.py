"""Tests for LLM Gateway (WP-40): provider chain, quota tracking, cache, JSON repair."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from app.llm.cache import compute_prompt_hash, get_cached_response, set_cached_response
from app.llm.gateway import LLMGateway, repair_json_content
from app.llm.prompts.news_sentiment import (
    NEWS_SENTIMENT_SYSTEM_PROMPT_V1,
    NewsSentimentResult,
    format_news_prompt,
)
from app.llm.providers.base import BaseLLMProvider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.groq import GroqProvider
from app.llm.providers.mock import MockLLMProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.llm.quota import (
    ProviderCircuitBreaker,
    assert_quota_available,
    circuit_breaker,
    get_calls_today,
)
from app.llm.types import (
    LLMProviderError,
    ProviderResult,
    QuotaExceededError,
)
from app.models import LLMCall
from app.settings import Settings


def test_json_repair_utility():
    # 1. Strips markdown fences
    md_json = '```json\n{"tickers": ["RELIANCE"], "sentiment": 0.5}\n```'
    repaired = repair_json_content(md_json)
    assert repaired == '{"tickers": ["RELIANCE"], "sentiment": 0.5}'

    # 2. Trims leading and trailing prose
    conversational = (
        'Here is the analysis:\n{"tickers": ["TCS"], "sentiment": -0.2}\nHope this helps!'
    )
    repaired = repair_json_content(conversational)
    assert repaired == '{"tickers": ["TCS"], "sentiment": -0.2}'

    # 3. Cleans trailing commas
    trailing_comma = '{"tickers": ["INFY",], "sentiment": 0.8,}'
    repaired = repair_json_content(trailing_comma)
    assert repaired == '{"tickers": ["INFY"], "sentiment": 0.8}'


def test_mock_provider():
    provider = MockLLMProvider()
    assert provider.name == "mock"
    assert provider.is_configured() is True

    res = provider.generate("Test prompt")
    assert "RELIANCE" in res.content
    assert res.provider == "mock"
    assert res.latency_ms > 0

    # Custom canned response
    provider.set_canned_response({"custom": "value"})
    res2 = provider.generate("Another prompt")
    assert '{"custom": "value"}' in res2.content


def test_gemini_provider_mocked_network():
    provider = GeminiProvider(api_key="fake-gemini-key")
    assert provider.is_configured() is True

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": '{"result": "gemini_ok"}'}]}}],
        "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 25},
    }

    with patch("httpx.Client.post", return_value=mock_resp):
        res = provider.generate("Analyze prompt", json_mode=True)
        assert res.content == '{"result": "gemini_ok"}'
        assert res.provider == "gemini"
        assert res.input_tokens == 50
        assert res.output_tokens == 25

    # Test HTTP error handling
    mock_resp.status_code = 429
    mock_resp.text = "Quota exceeded"
    with patch("httpx.Client.post", return_value=mock_resp):
        with pytest.raises(LLMProviderError) as exc:
            provider.generate("Analyze prompt")
        assert "Gemini HTTP 429" in str(exc.value)


def test_groq_provider_mocked_network():
    provider = GroqProvider(api_key="fake-groq-key")
    assert provider.is_configured() is True

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": '{"result": "groq_ok"}'}}],
        "usage": {"prompt_tokens": 40, "completion_tokens": 20},
    }

    with patch("httpx.Client.post", return_value=mock_resp):
        res = provider.generate("Analyze prompt", json_mode=True)
        assert res.content == '{"result": "groq_ok"}'
        assert res.provider == "groq"
        assert res.input_tokens == 40
        assert res.output_tokens == 20

    # Test unconfigured provider raises
    unconfigured = GroqProvider(api_key=None)
    assert unconfigured.is_configured() is False
    with pytest.raises(LLMProviderError):
        unconfigured.generate("Prompt")


def test_openrouter_provider_mocked_network():
    provider = OpenRouterProvider(api_key="fake-or-key")
    assert provider.is_configured() is True

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": '{"result": "openrouter_ok"}'}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 15},
    }

    with patch("httpx.Client.post", return_value=mock_resp):
        res = provider.generate("Analyze prompt")
        assert res.content == '{"result": "openrouter_ok"}'
        assert res.provider == "openrouter"


def test_circuit_breaker_logic():
    cb = ProviderCircuitBreaker()
    assert cb.is_available("gemini") is True

    # 1st failure: still available
    cb.record_failure("gemini")
    assert cb.is_available("gemini") is True

    # 2nd failure: trips breaker
    cb.record_failure("gemini")
    assert cb.is_available("gemini") is False

    # Success resets breaker
    cb.record_success("gemini")
    assert cb.is_available("gemini") is True


def test_cache_storage_and_pruning(session):
    p_hash = compute_prompt_hash("Sample prompt", "System prompt", "NewsSentimentResult")

    # Set cache with positive TTL
    set_cached_response(
        session=session,
        prompt_hash=p_hash,
        prompt_name="test_prompt",
        provider="mock",
        model="mock-v1",
        response_json='{"cached": true}',
        tokens=15,
        ttl_seconds=3600,
    )

    cached = get_cached_response(session, p_hash)
    assert cached is not None
    assert cached.response_json == '{"cached": true}'

    # Prune expired entry
    cached.expires_at = datetime.now(UTC) - timedelta(seconds=10)
    session.commit()

    pruned = get_cached_response(session, p_hash)
    assert pruned is None


def test_quota_tracker_counts_correctly(session):
    circuit_breaker.reset()
    assert get_calls_today(session) == 0

    # 1. Successful call increments count
    c1 = LLMCall(
        id="call_test_1",
        prompt_name="news",
        prompt_version="v1",
        provider="mock",
        model="m1",
        prompt_hash="h1",
        status="SUCCESS",
        created_at=datetime.now(UTC),
    )
    # 2. Failed call also counts towards provider quota
    c2 = LLMCall(
        id="call_test_2",
        prompt_name="news",
        prompt_version="v1",
        provider="gemini",
        model="m1",
        prompt_hash="h2",
        status="FAILED",
        created_at=datetime.now(UTC),
    )
    # 3. Cache hit does NOT consume provider quota
    c3 = LLMCall(
        id="call_test_3",
        prompt_name="news",
        prompt_version="v1",
        provider="mock",
        model="m1",
        prompt_hash="h3",
        status="CACHE_HIT",
        created_at=datetime.now(UTC),
    )
    session.add_all([c1, c2, c3])
    session.commit()

    assert get_calls_today(session) == 2

    # Quota check
    assert assert_quota_available(session, daily_cap=5) == 2
    with pytest.raises(QuotaExceededError):
        assert_quota_available(session, daily_cap=2)


def test_llm_gateway_end_to_end_with_schema(session):
    circuit_breaker.reset()
    settings = Settings(database_url="sqlite://", llm_calls_limit=60)
    mock_prov = MockLLMProvider()
    mock_prov.set_canned_response({
        "tickers": ["HDFCBANK"],
        "event_type": "earnings_upgrade",
        "sentiment": 0.75,
        "materiality": "high",
        "horizon": "intraday",
        "confidence": 0.9,
        "rationale": "Net interest margin expanded 25 bps QoQ.",
        "source_reliability": 0.95,
    })

    gw = LLMGateway(settings=settings, custom_providers={"mock": mock_prov})

    prompt = format_news_prompt(
        title="HDFC Bank Q2 PAT surges 18% YoY",
        body="HDFC Bank reported net profit growth of 18% with improving asset quality.",
        source="Exchange Filing",
    )

    # 1. Live invocation
    resp = gw.complete(
        prompt=prompt,
        session=session,
        system_prompt=NEWS_SENTIMENT_SYSTEM_PROMPT_V1,
        prompt_name="news_sentiment",
        response_schema=NewsSentimentResult,
        force_provider="mock",
    )
    assert resp.cached is False
    assert resp.provider == "mock"
    assert isinstance(resp.parsed, NewsSentimentResult)
    assert resp.parsed.tickers == ["HDFCBANK"]
    assert resp.parsed.sentiment == 0.75

    # 2. Second invocation with identical prompt hits cache
    resp_cached = gw.complete(
        prompt=prompt,
        session=session,
        system_prompt=NEWS_SENTIMENT_SYSTEM_PROMPT_V1,
        prompt_name="news_sentiment",
        response_schema=NewsSentimentResult,
        force_provider="mock",
    )
    assert resp_cached.cached is True
    assert resp_cached.latency_ms == 0
    assert resp_cached.parsed.tickers == ["HDFCBANK"]

    # 3. Verify database calls audit log
    calls = list(session.query(LLMCall).all())
    assert len(calls) == 2
    assert calls[0].status == "SUCCESS"
    assert calls[1].status == "CACHE_HIT"


def test_llm_gateway_fallback_chain_on_failure(session):
    circuit_breaker.reset()
    settings = Settings(database_url="sqlite://", llm_calls_limit=60)

    class FailingProvider(BaseLLMProvider):
        @property
        def name(self) -> str:
            return "gemini"

        @property
        def default_model(self) -> str:
            return "gemini-2.0-flash"

        def is_configured(self) -> bool:
            return True

        def generate(self, *args, **kwargs) -> ProviderResult:
            raise LLMProviderError("Gemini 503 Service Unavailable")

    failing_gemini = FailingProvider()
    fallback_mock = MockLLMProvider(canned_response={"status": "fallback_ok"})

    gw = LLMGateway(
        settings=settings,
        custom_providers={"gemini": failing_gemini, "mock": fallback_mock},
    )

    # Configure priority chain to try gemini first, then mock
    session.execute(
        LLMCall.__table__.delete()  # clean table
    )
    session.commit()

    resp = gw.complete(
        prompt="Test fallback prompt",
        session=session,
        bypass_cache=True,
    )
    # Gemini failed, fell back to mock!
    assert resp.provider == "mock"
    assert "fallback_ok" in resp.content

    # Check audit log records failure and success
    calls = list(session.query(LLMCall).order_by(LLMCall.created_at).all())
    assert len(calls) == 2
    assert calls[0].provider == "gemini"
    assert calls[0].status == "FAILED"
    assert calls[1].provider == "mock"
    assert calls[1].status == "SUCCESS"


def test_llm_gateway_exhausted_quota_blocks_execution(session):
    circuit_breaker.reset()
    settings = Settings(database_url="sqlite://", llm_calls_limit=2)
    mock_prov = MockLLMProvider()
    gw = LLMGateway(settings=settings, custom_providers={"mock": mock_prov})

    # Seed 2 calls today (hitting limit)
    c1 = LLMCall(
        id="c1", prompt_name="p", prompt_version="v1", provider="mock",
        model="m", prompt_hash="h1", status="SUCCESS", created_at=datetime.now(UTC),
    )
    c2 = LLMCall(
        id="c2", prompt_name="p", prompt_version="v1", provider="mock",
        model="m", prompt_hash="h2", status="SUCCESS", created_at=datetime.now(UTC),
    )
    session.add_all([c1, c2])
    session.commit()

    with pytest.raises(QuotaExceededError) as exc:
        gw.complete("New prompt", session=session, bypass_cache=True)
    assert "Daily LLM quota exhausted: 2/2" in str(exc.value)

    # Verify QUOTA_EXCEEDED audit record logged
    last_call = session.query(LLMCall).filter_by(status="QUOTA_EXCEEDED").first()
    assert last_call is not None


def test_system_status_reports_live_llm_call_count(client, session):
    # Check baseline status
    r = client.get("/api/v1/system/status")
    assert r.status_code == 200
    baseline = r.json()["free_tier_meters"]["llm_calls_today"]

    # Add 3 calls today
    now = datetime.now(UTC)
    for i in range(3):
        session.add(
            LLMCall(
                id=f"call_stat_{i}",
                prompt_name="test",
                prompt_version="v1",
                provider="mock",
                model="m",
                prompt_hash=f"hash_{i}",
                status="SUCCESS",
                created_at=now,
            )
        )
    session.commit()

    r2 = client.get("/api/v1/system/status")
    assert r2.status_code == 200
    assert r2.json()["free_tier_meters"]["llm_calls_today"] == baseline + 3


def test_gemini_provider_default_model_and_override():
    provider = GeminiProvider(api_key="test-key")
    assert provider.default_model == "gemini-2.0-flash"

    custom_provider = GeminiProvider(api_key="test-key", default_model="gemini-2.5-flash")
    assert custom_provider.default_model == "gemini-2.5-flash"


def test_gateway_gemini_model_dynamic_resolution(session):
    from app import config_service as cfg

    settings = Settings(
        database_url="sqlite://", llm_calls_limit=60, gemini_model="gemini-2.0-flash"
    )

    captured_models = []

    class MockGemini(BaseLLMProvider):
        @property
        def name(self) -> str:
            return "gemini"

        @property
        def default_model(self) -> str:
            return "gemini-2.0-flash"

        def is_configured(self) -> bool:
            return True

        def generate(self, *args, **kwargs) -> ProviderResult:
            captured_models.append(kwargs.get("model"))
            return ProviderResult(
                content='{"answer": "ok"}',
                provider="gemini",
                model=kwargs.get("model") or self.default_model,
                input_tokens=10,
                output_tokens=5,
                latency_ms=100,
                cost_usd=0.0,
            )

    gemini_spy = MockGemini()
    gw = LLMGateway(settings=settings, custom_providers={"gemini": gemini_spy})

    # Default resolution
    assert gw._get_gemini_model(session) == "gemini-2.0-flash"

    # Execution with default
    gw.complete("Prompt 1", session=session, bypass_cache=True)
    assert captured_models[-1] == "gemini-2.0-flash"

    # Config entry override
    cfg.request_update(session, "llm.gemini_model", "gemini-2.5-flash", 1, "test model upgrade")
    assert gw._get_gemini_model(session) == "gemini-2.5-flash"

    gw.complete("Prompt 2", session=session, bypass_cache=True)
    assert captured_models[-1] == "gemini-2.5-flash"


def test_gateway_gemini_model_sanitization_and_whitespace(session):
    from app import config_service as cfg

    settings = Settings(
        database_url="sqlite://", llm_calls_limit=60, gemini_model="gemini-2.0-flash"
    )

    gw = LLMGateway(settings=settings)

    # Corrupt or empty/whitespace values directly in entries dict fall back cleanly to default
    assert gw._get_gemini_model(session, entries={"llm.gemini_model": "   "}) == "gemini-2.0-flash"
    assert gw._get_gemini_model(session, entries={"llm.gemini_model": None}) == "gemini-2.0-flash"

    # Config service strips and updates valid model string
    cfg.request_update(
        session, "llm.gemini_model", "  gemini-2.5-flash  ", 1, "padded model test"
    )
    assert gw._get_gemini_model(session) == "gemini-2.5-flash"


def test_gateway_model_direct_override_param(session):
    circuit_breaker.reset()
    settings = Settings(database_url="sqlite://", llm_calls_limit=60)
    captured_models = []

    class MockGemini(BaseLLMProvider):
        @property
        def name(self) -> str:
            return "gemini"

        @property
        def default_model(self) -> str:
            return "gemini-2.0-flash"

        def is_configured(self) -> bool:
            return True

        def generate(self, *args, **kwargs) -> ProviderResult:
            captured_models.append(kwargs.get("model"))
            return ProviderResult(
                content='{"answer": "ok"}',
                provider="gemini",
                model=kwargs.get("model") or self.default_model,
                input_tokens=10,
                output_tokens=5,
                latency_ms=100,
                cost_usd=0.0,
            )

    gemini_spy = MockGemini()
    gw = LLMGateway(settings=settings, custom_providers={"gemini": gemini_spy})

    # Pass model parameter explicitly to complete()
    resp = gw.complete(
        "Prompt with direct model",
        session=session,
        bypass_cache=True,
        model="custom-direct-model",
    )
    assert resp.model == "custom-direct-model"
    assert captured_models[-1] == "custom-direct-model"


def test_gateway_failed_call_audits_actual_attempted_model(session):
    circuit_breaker.reset()
    settings = Settings(
        database_url="sqlite://", llm_calls_limit=60, gemini_model="gemini-2.0-flash"
    )

    class FailingGemini(BaseLLMProvider):
        @property
        def name(self) -> str:
            return "gemini"

        @property
        def default_model(self) -> str:
            return "gemini-2.0-flash"

        def is_configured(self) -> bool:
            return True

        def generate(self, *args, **kwargs) -> ProviderResult:
            raise LLMProviderError("Google 503 Backend Overloaded")

    failing_gemini = FailingGemini()
    fallback_mock = MockLLMProvider(canned_response={"status": "ok"})
    gw = LLMGateway(
        settings=settings,
        custom_providers={"gemini": failing_gemini, "mock": fallback_mock},
    )

    from app import config_service as cfg

    cfg.request_update(
        session, "llm.gemini_model", "gemini-2.5-flash", 1, "upgrade to 2.5"
    )

    session.execute(LLMCall.__table__.delete())
    session.commit()

    resp = gw.complete("Test audit model logging", session=session, bypass_cache=True)
    assert resp.provider == "mock"

    calls = list(session.query(LLMCall).order_by(LLMCall.created_at).all())
    assert len(calls) == 2
    assert calls[0].provider == "gemini"
    assert calls[0].status == "FAILED"
    # Audited model must be the attempted model (gemini-2.5-flash)
    assert calls[0].model == "gemini-2.5-flash"


def test_gemini_provider_whitespace_sanitization_and_safety_finish_reason(monkeypatch):
    provider = GeminiProvider(api_key="test-key", default_model="  gemini-2.0-flash  ")
    assert provider.default_model == "gemini-2.0-flash"

    # Test safety block finishReason without content raises LLMProviderError
    class MockResp:
        status_code = 200

        def json(self):
            return {
                "candidates": [
                    {
                        "finishReason": "SAFETY",
                        "content": {"parts": []},
                    }
                ]
            }

    class MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, *args, **kwargs):
            assert "models/gemini-2.0-flash:generateContent" in url
            return MockResp()

    monkeypatch.setattr("httpx.Client", MockClient)

    with pytest.raises(LLMProviderError) as exc:
        provider.generate("Potentially unsafe prompt", model="  gemini-2.0-flash  ")
    assert "finishReason: SAFETY" in str(exc.value)


