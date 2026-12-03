"""WP-63 Security Review & Hardening test suite.

Verifies that every mutating route, rate limiter, fail-closed prod gate, payload cap,
security response header, and RiskApproval secret check behaves defensively under attack.
"""

from __future__ import annotations

import logging
import time

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import create_app
from app.rate_limit import auth_failure_limiter
from app.risk import hmac as risk_hmac
from app.security import require_admin, verify_password
from app.settings import Settings, get_settings
from app.telegram_service import TelegramAuthError, verify_user_authorization
from app.tick_auth import sign


def test_all_mutating_api_routes_enforce_auth() -> None:
    """Every POST/PUT/PATCH/DELETE under /api/v1 must enforce require_admin or HMAC/secret auth."""
    app = create_app()
    explicit_non_bearer_routes = {
        "/api/v1/tick",  # HMAC-SHA256 (X-Tick-Signature)
        "/api/v1/telegram/webhook",  # X-Telegram-Bot-Api-Secret-Token
    }

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith("/api/v1/"):
            continue
        mutating = route.methods & {"POST", "PUT", "PATCH", "DELETE"}
        if not mutating or route.path in explicit_non_bearer_routes:
            continue

        dep_calls = [d.call for d in route.dependant.dependencies]
        assert require_admin in dep_calls, (
            f"Mutating route {sorted(mutating)} {route.path} is missing require_admin dependency"
        )


def test_newly_protected_post_routes_reject_unauthenticated(client: TestClient) -> None:
    assert client.post("/api/v1/news/fetch").status_code == 401
    assert client.post("/api/v1/news/score").status_code == 401
    assert client.post("/api/v1/earnings/detect").status_code == 401
    assert (
        client.post(
            "/api/v1/earnings/extract",
            json={"ticker": "TCS", "text": "Revenue Rs 100 crore"},
        ).status_code
        == 401
    )


def test_earnings_extract_rejects_oversized_pdf_base64(
    client: TestClient, admin: dict[str, str]
) -> None:
    oversized = "A" * 4_000_001
    resp = client.post(
        "/api/v1/earnings/extract",
        headers=admin,
        json={"ticker": "TCS", "pdf_base64": oversized, "use_llm": False, "save": False},
    )
    assert resp.status_code == 422


def test_verify_password_fails_closed_on_malformed_hash() -> None:
    assert verify_password("any-password", "scrypt$not-valid-hex$deadbeef") is False
    assert verify_password("any-password", "bcrypt$00$00") is False
    assert verify_password("any-password", "malformed") is False


def test_xff_spoofing_cannot_bypass_admin_auth_rate_limiter(client: TestClient) -> None:
    """Rotating spoofed left-side X-Forwarded-For IPs must not evade the 5/min auth lockout."""
    auth_failure_limiter.clear()
    try:
        for i in range(5):
            resp = client.post(
                "/api/v1/auth/verify",
                headers={
                    "X-Forwarded-For": f"10.0.0.{i + 1}, 203.0.113.77",
                    "Authorization": "Bearer wrong-password",
                },
            )
            assert resp.status_code == 401

        blocked = client.post(
            "/api/v1/auth/verify",
            headers={
                "X-Forwarded-For": "192.168.99.99, 203.0.113.77",
                "Authorization": "Bearer wrong-password",
            },
        )
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After") == "60"
    finally:
        auth_failure_limiter.clear()


def test_api_security_headers_present(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "no-referrer"
    assert resp.headers.get("Cache-Control") == "no-store"


def test_prod_mode_disables_swagger_and_fails_closed_on_telegram_and_tick(
    monkeypatch,
) -> None:
    monkeypatch.setenv("BOT_ENV", "prod")
    get_settings.cache_clear()
    try:
        prod_settings = Settings(
            database_url="sqlite://",
            bot_env="prod",
            telegram_webhook_secret=None,
            telegram_allowed_user_ids="",
            tick_hmac_secret=None,
        )
        prod_app = create_app()
        prod_app.dependency_overrides[get_settings] = lambda: prod_settings
        c = TestClient(prod_app)

        # Swagger/OpenAPI disabled in prod
        assert c.get("/api/docs").status_code == 404
        assert c.get("/api/openapi.json").status_code == 404

        # Telegram webhook fails closed (503) without secret in prod
        wh_no_secret = c.post("/api/v1/telegram/webhook", json={"update_id": 1})
        assert wh_no_secret.status_code == 503

        # Telegram webhook rejects wrong secret (403)
        prod_secret_settings = Settings(
            database_url="sqlite://",
            bot_env="prod",
            telegram_webhook_secret="real-webhook-secret",
        )
        prod_app.dependency_overrides[get_settings] = lambda: prod_secret_settings
        wh_bad_secret = c.post(
            "/api/v1/telegram/webhook",
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
            json={"update_id": 1},
        )
        assert wh_bad_secret.status_code == 403

        # Empty allowlist fails closed in prod
        try:
            verify_user_authorization(12345, prod_settings)
            raise AssertionError("Expected TelegramAuthError for empty prod allowlist")
        except TelegramAuthError:
            pass

        # /tick fails closed when secret unset (503) and rejects bad signature (401)
        assert c.post("/api/v1/tick", content=b"{}").status_code == 503
        tick_settings = Settings(
            database_url="sqlite://",
            bot_env="prod",
            tick_hmac_secret="tick-secret-val",
        )
        prod_app.dependency_overrides[get_settings] = lambda: tick_settings
        ts_now = int(time.time())
        bad_tick = c.post(
            "/api/v1/tick",
            headers={
                "X-Tick-Timestamp": str(ts_now),
                "X-Tick-Signature": sign("wrong-secret", ts_now, b"{}"),
            },
            content=b"{}",
        )
        assert bad_tick.status_code == 401

        # httpx / httpcore loggers stay at WARNING to prevent Telegram token URL leakage
        assert logging.getLogger("httpx").level == logging.WARNING
        assert logging.getLogger("httpcore").level == logging.WARNING
    finally:
        get_settings.cache_clear()


def test_approval_secret_warns_in_prod_when_unset(monkeypatch) -> None:
    monkeypatch.delenv("APPROVAL_HMAC_SECRET", raising=False)
    monkeypatch.setenv("BOT_ENV", "prod")
    monkeypatch.setattr(risk_hmac, "_warned_default_secret_in_prod", False)
    logged: list[str] = []
    monkeypatch.setattr(
        risk_hmac.log,
        "warning",
        lambda msg, *args: logged.append(msg % args if args else str(msg)),
    )
    get_settings.cache_clear()
    try:
        secret = risk_hmac.get_approval_secret()
        assert secret == risk_hmac.DEFAULT_DEV_SECRET
        assert any("APPROVAL_HMAC_SECRET is unset in prod" in m for m in logged)
    finally:
        get_settings.cache_clear()
