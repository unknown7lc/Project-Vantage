"""Quota tracking and per-provider circuit breaker for the LLM Gateway."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.llm.types import QuotaExceededError
from app.market_clock import ist_midnight, now_ist
from app.models import LLMCall

logger = logging.getLogger(__name__)

# Providers that fail consecutively are placed on cooldown
CONSECUTIVE_FAILURE_THRESHOLD = 2
CIRCUIT_COOLDOWN_SECONDS = 180  # 3 minutes cooldown before retrying provider


class ProviderCircuitBreaker:
    """In-memory circuit breaker per LLM provider to avoid hammering failed APIs."""

    def __init__(self) -> None:
        self._consecutive_failures: dict[str, int] = {}
        self._cooldown_until: dict[str, datetime] = {}

    def is_available(self, provider: str) -> bool:
        """Returns True if provider is healthy or cooldown period has expired."""
        now = datetime.now(UTC)
        cooldown = self._cooldown_until.get(provider)
        if cooldown and now < cooldown:
            logger.warning(
                "LLM provider '%s' circuit breaker is OPEN until %s UTC",
                provider,
                cooldown.isoformat(),
            )
            return False
        return True

    def record_success(self, provider: str) -> None:
        """Resets consecutive failure count upon successful response."""
        self._consecutive_failures[provider] = 0
        self._cooldown_until.pop(provider, None)

    def record_failure(self, provider: str) -> None:
        """Increments failure count and trips circuit breaker if threshold exceeded."""
        fails = self._consecutive_failures.get(provider, 0) + 1
        self._consecutive_failures[provider] = fails
        if fails >= CONSECUTIVE_FAILURE_THRESHOLD:
            cooldown = datetime.now(UTC) + timedelta(seconds=CIRCUIT_COOLDOWN_SECONDS)
            self._cooldown_until[provider] = cooldown
            logger.error(
                "Tripping circuit breaker for LLM provider '%s' after %d consecutive failures. "
                "Cooling down until %s UTC",
                provider,
                fails,
                cooldown.isoformat(),
            )

    def reset(self) -> None:
        """Clears all circuit breaker states (primarily for testing)."""
        self._consecutive_failures.clear()
        self._cooldown_until.clear()


# Process-level singleton circuit breaker
circuit_breaker = ProviderCircuitBreaker()


def get_calls_today(session: Session) -> int:
    """Returns the count of live API calls made today (IST midnight to now).

    CACHE_HIT and QUOTA_EXCEEDED calls do not consume free-tier external quota.
    """
    now = now_ist()
    since = ist_midnight(now).astimezone(UTC)
    query = (
        select(func.count(LLMCall.id))
        .where(
            LLMCall.created_at >= since,
            LLMCall.status.in_(["SUCCESS", "FAILED"]),
        )
    )
    count = session.scalar(query)
    return count or 0


def assert_quota_available(session: Session, daily_cap: int) -> int:
    """Verifies that daily free-tier call cap has not been exceeded.

    Raises QuotaExceededError if today's calls >= daily_cap.
    Returns today's call count.
    """
    count = get_calls_today(session)
    if count >= daily_cap:
        msg = f"Daily LLM quota exhausted: {count}/{daily_cap} calls consumed today."
        logger.warning(msg)
        raise QuotaExceededError(msg)
    return count

