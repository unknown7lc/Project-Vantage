"""WP-11: config registry service - validation, versioned updates, and the audit trail.

Normal keys apply immediately. Sensitive keys create a PENDING ConfigChangeRequest that is
applied only after the operator confirms on Telegram (WP-13 calls `apply_change_request`).
"""

import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import AuditLog, ConfigChangeRequest, ConfigRegistry, utcnow

PENDING_TTL = timedelta(minutes=10)


class ConfigError(Exception):
    """Base class; `http_status` lets the API layer map errors without isinstance chains."""

    http_status = 400


class UnknownKey(ConfigError):
    http_status = 404


class InvalidValue(ConfigError):
    http_status = 422


class VersionConflict(ConfigError):
    http_status = 409


class RequestNotPending(ConfigError):
    http_status = 409


def validate_value(entry: ConfigRegistry, value: Any) -> Any:
    """Returns the normalised value or raises InvalidValue."""
    if entry.type == "boolean":
        if not isinstance(value, bool):
            raise InvalidValue(f"{entry.key} expects a boolean")
        return value
    if entry.type == "number":
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise InvalidValue(f"{entry.key} expects a number")
        if entry.min is not None and value < entry.min:
            raise InvalidValue(f"{entry.key} must be >= {entry.min}")
        if entry.max is not None and value > entry.max:
            raise InvalidValue(f"{entry.key} must be <= {entry.max}")
        is_int_key = entry.step is not None and float(entry.step).is_integer()
        if is_int_key:
            if float(value) != int(value):
                raise InvalidValue(f"{entry.key} expects a whole number")
            return int(value)
        return float(value)
    if entry.type == "select":
        if value not in (entry.options or []):
            raise InvalidValue(f"{entry.key} must be one of {entry.options}")
        return value
    # string
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise InvalidValue(f"{entry.key} expects a non-empty string (max 200 chars)")
    return value.strip()


def list_entries(session: Session) -> list[ConfigRegistry]:
    return list(
        session.scalars(select(ConfigRegistry).order_by(ConfigRegistry.group, ConfigRegistry.key))
    )


def get_entry(session: Session, key: str) -> ConfigRegistry:
    entry = session.get(ConfigRegistry, key)
    if entry is None:
        raise UnknownKey(f"unknown config key {key!r}")
    return entry


def _apply(session: Session, entry: ConfigRegistry, value: Any, actor: str, detail: str | None):
    before = entry.value
    entry.value = value
    entry.version += 1
    entry.updated_at = utcnow()
    entry.updated_by = actor
    session.add(
        AuditLog(actor=actor, action="config.update", target=entry.key, before=before,
                 after=value, detail=detail)
    )


def request_update(
    session: Session, key: str, value: Any, expected_version: int, actor: str,
    reason: str | None = None,
) -> tuple[ConfigRegistry, ConfigChangeRequest | None]:
    """Applies a normal-key change, or opens a pending request for a sensitive key."""
    entry = get_entry(session, key)
    if entry.version != expected_version:
        raise VersionConflict(
            f"{key} is at version {entry.version}, you edited version {expected_version}"
        )
    value = validate_value(entry, value)

    if entry.level == "normal":
        _apply(session, entry, value, actor, reason)
        session.commit()
        return entry, None

    now = utcnow()
    session.execute(
        update(ConfigChangeRequest)
        .where(ConfigChangeRequest.key == key, ConfigChangeRequest.status == "PENDING")
        .values(status="SUPERSEDED", resolved_at=now, resolved_by=actor)
    )
    req = ConfigChangeRequest(
        id="ccr_" + secrets.token_hex(8), key=key, new_value=value, base_version=entry.version,
        reason=reason, requested_by=actor, status="PENDING", created_at=now,
        expires_at=now + PENDING_TTL,
    )
    session.add(req)
    session.add(
        AuditLog(actor=actor, action="config.change_requested", target=key, before=entry.value,
                 after=value, detail=f"{req.id}: awaiting Telegram confirmation")
    )
    session.commit()
    return entry, req


def _pending(session: Session, request_id: str, now: datetime) -> ConfigChangeRequest:
    req = session.get(ConfigChangeRequest, request_id)
    if req is None or req.status != "PENDING":
        raise RequestNotPending(f"{request_id} is not pending")
    expires_at = req.expires_at
    if expires_at.tzinfo is None:  # SQLite drops tzinfo; values are stored as UTC
        expires_at = expires_at.replace(tzinfo=now.tzinfo)
    if expires_at <= now:
        req.status, req.resolved_at, req.resolved_by = "EXPIRED", now, "system"
        session.commit()
        raise RequestNotPending(f"{request_id} expired")
    return req


def apply_change_request(session: Session, request_id: str, approver: str) -> ConfigRegistry:
    """Called by the Telegram confirmation handler (WP-13)."""
    now = utcnow()
    req = _pending(session, request_id, now)
    entry = get_entry(session, req.key)
    if entry.version != req.base_version:
        req.status, req.resolved_at, req.resolved_by = "SUPERSEDED", now, approver
        session.commit()
        raise VersionConflict(f"{req.key} changed since {request_id} was opened")
    value = validate_value(entry, req.new_value)
    _apply(session, entry, value, approver, f"confirmed {request_id} (requested by "
                                            f"{req.requested_by})")
    req.status, req.resolved_at, req.resolved_by = "APPLIED", now, approver
    session.commit()
    return entry


def reject_change_request(session: Session, request_id: str, approver: str) -> None:
    now = utcnow()
    req = _pending(session, request_id, now)
    req.status, req.resolved_at, req.resolved_by = "REJECTED", now, approver
    session.add(AuditLog(actor=approver, action="config.change_rejected", target=req.key,
                         detail=request_id))
    session.commit()


def json_schema(entries: list[ConfigRegistry]) -> dict[str, Any]:
    """JSON Schema (draft 2020-12) describing every registry key, for GET /config/schema."""
    props: dict[str, Any] = {}
    for e in entries:
        p: dict[str, Any] = {"title": e.label, "description": e.description,
                             "default": e.default, "x-group": e.group, "x-level": e.level}
        if e.unit:
            p["x-unit"] = e.unit
        if e.type == "number":
            p["type"] = "number"
            if e.min is not None:
                p["minimum"] = e.min
            if e.max is not None:
                p["maximum"] = e.max
            if e.step is not None:
                p["multipleOf"] = e.step
        elif e.type == "boolean":
            p["type"] = "boolean"
        elif e.type == "select":
            p["type"] = "string"
            p["enum"] = e.options or []
        else:
            p["type"] = "string"
        props[e.key] = p
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Project Vantage config registry",
        "type": "object",
        "properties": props,
        "additionalProperties": False,
    }
