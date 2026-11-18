from fastapi.testclient import TestClient

from app.main import create_app
from app.rate_limit import SlidingWindowLimiter, auth_failure_limiter


def test_sliding_window_limiter_caps_requests_and_keys():
    limiter = SlidingWindowLimiter(max_requests=2, window_seconds=60.0, max_keys=2)
    assert limiter.allow("1.1.1.1") is True
    assert limiter.allow("1.1.1.1") is True
    assert limiter.allow("1.1.1.1") is False

    # Bounded key eviction keeps memory flat
    assert limiter.allow("2.2.2.2") is True
    assert limiter.allow("3.3.3.3") is True
    assert len(limiter._buckets) == 2


def test_admin_auth_rate_limits_after_five_failures(client):
    auth_failure_limiter.clear()
    try:
        headers = {"X-Forwarded-For": "203.0.113.99", "Authorization": "Bearer wrong-pass"}
        for _ in range(5):
            resp = client.put(
                "/api/v1/config/risk.max_open_positions",
                json={"value": 3, "reason": "test"},
                headers=headers,
            )
            assert resp.status_code == 401

        # 6th attempt must be blocked with 429 before scrypt runs
        blocked = client.put(
            "/api/v1/config/risk.max_open_positions",
            json={"value": 3, "reason": "test"},
            headers=headers,
        )
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After") == "60"
    finally:
        auth_failure_limiter.clear()


def test_http_burst_rate_limit_triggers_429_with_cors():
    # Create an app and verify HTTP burst limiter triggers 429 after 300 hits from same IP
    app = create_app()
    test_client = TestClient(app)
    headers = {"X-Forwarded-For": "198.51.100.42", "Origin": "http://localhost:5173"}
    for _ in range(300):
        resp = test_client.get("/api/v1/health", headers=headers)
        assert resp.status_code != 429

    limited = test_client.get("/api/v1/health", headers=headers)
    assert limited.status_code == 429
    assert limited.headers.get("Retry-After") == "60"
    assert limited.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"


def test_auth_verify_endpoint_accepts_valid_and_rate_limits_failures(client, admin):
    auth_failure_limiter.clear()
    try:
        ok_resp = client.post("/api/v1/auth/verify", headers=admin)
        assert ok_resp.status_code == 200
        assert ok_resp.json() == {"ok": True, "actor": "web:admin"}

        bad_headers = {"X-Forwarded-For": "203.0.113.105", "Authorization": "Bearer wrong-pass"}
        for _ in range(5):
            bad_resp = client.post("/api/v1/auth/verify", headers=bad_headers)
            assert bad_resp.status_code == 401

        blocked = client.post("/api/v1/auth/verify", headers=bad_headers)
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After") == "60"
    finally:
        auth_failure_limiter.clear()
