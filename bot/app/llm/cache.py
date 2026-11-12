"""Content-hash response cache to conserve daily free-tier LLM call quota."""

import hashlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models import LLMCache

logger = logging.getLogger(__name__)


def compute_prompt_hash(
    prompt: str,
    system_prompt: str | None = None,
    schema_name: str | None = None,
) -> str:
    """Computes a deterministic SHA256 hex digest for caching and auditing."""
    payload = f"{schema_name or ''}::{system_prompt or ''}::{prompt}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get_cached_response(session: Session, prompt_hash: str) -> LLMCache | None:
    """Looks up cached response by prompt hash; prunes if expired."""
    entry = session.get(LLMCache, prompt_hash)
    if not entry:
        return None

    now = datetime.now(UTC)
    expires = entry.expires_at
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires < now:
            logger.info("Pruning expired LLM cache entry for hash %s", prompt_hash[:12])
            session.delete(entry)
            session.commit()
            return None

    return entry


def set_cached_response(
    session: Session,
    prompt_hash: str,
    prompt_name: str,
    provider: str,
    model: str,
    response_json: str,
    tokens: int = 0,
    ttl_seconds: int = 86400,  # 24 hour default TTL
) -> LLMCache:
    """Stores response in cache keyed by content hash."""
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
    existing = session.get(LLMCache, prompt_hash)
    if existing:
        existing.prompt_name = prompt_name
        existing.provider = provider
        existing.model = model
        existing.response_json = response_json
        existing.tokens = tokens
        existing.expires_at = expires_at
        session.commit()
        return existing

    cache_row = LLMCache(
        prompt_hash=prompt_hash,
        prompt_name=prompt_name,
        provider=provider,
        model=model,
        response_json=response_json,
        tokens=tokens,
        expires_at=expires_at,
    )
    session.add(cache_row)
    session.commit()
    return cache_row
