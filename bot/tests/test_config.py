import re
from datetime import timedelta
from pathlib import Path

import pytest

from app import config_service as cfg
from app.config_seed import CONFIG_SEED
from app.models import AuditLog, ConfigChangeRequest, utcnow
from app.seed import seed


def _entry(client, key):
    return next(e for e in client.get("/api/v1/config").json() if e["key"] == key)


def test_config_lists_all_seed_keys(client):
    keys = {e["key"] for e in client.get("/api/v1/config").json()}
    assert keys == {s["key"] for s in CONFIG_SEED}


def test_seed_is_idempotent_and_keeps_edits(session):
    cfg.request_update(session, "risk.max_open_positions", 5, 1, "test")
    assert seed(session) == 0
    assert cfg.get_entry(session, "risk.max_open_positions").value == 5


def test_config_schema(client):
    schema = client.get("/api/v1/config/schema").json()
    prop = schema["properties"]["risk.per_trade_risk_pct"]
    assert prop["type"] == "number" and prop["maximum"] == 1.0
    assert schema["properties"]["execution.order_type"]["enum"] == ["LIMIT", "MARKET"]


def test_update_requires_admin(client):
    body = {"value": 5, "expected_version": 1}
    assert client.put("/api/v1/config/risk.max_open_positions", json=body).status_code == 401
    bad = {"Authorization": "Bearer wrong"}
    r = client.put("/api/v1/config/risk.max_open_positions", json=body, headers=bad)
    assert r.status_code == 401


def test_normal_key_applies_and_audits(client, admin):
    r = client.put("/api/v1/config/risk.max_open_positions",
                   json={"value": 5, "expected_version": 1, "reason": "tighter"}, headers=admin)
    assert r.status_code == 200
    assert r.json()["status"] == "APPLIED"
    assert r.json()["entry"] == _entry(client, "risk.max_open_positions")
    assert _entry(client, "risk.max_open_positions")["version"] == 2

    audit = client.get("/api/v1/audit?target=risk.max_open_positions", headers=admin).json()
    assert audit[0]["action"] == "config.update"
    assert (audit[0]["before"], audit[0]["after"]) == (10, 5)


@pytest.mark.parametrize("key,value", [
    ("risk.max_open_positions", 99),        # above max
    ("risk.max_open_positions", 0),         # below min
    ("risk.max_open_positions", 2.5),       # integer key
    ("risk.max_open_positions", True),      # bool is not a number
    ("risk.quote_freshness_sec", "90"),     # string is not a number
    ("execution.order_type", "ICEBERG"),    # not an option
    ("strategy.trend_breakout.enabled", 1),  # not a boolean
])
def test_invalid_values_rejected(client, admin, key, value):
    version = _entry(client, key)["version"]
    r = client.put(f"/api/v1/config/{key}", json={"value": value, "expected_version": version},
                   headers=admin)
    assert r.status_code == 422, r.text


def test_stale_version_conflicts(client, admin):
    r = client.put("/api/v1/config/risk.max_open_positions",
                   json={"value": 5, "expected_version": 7}, headers=admin)
    assert r.status_code == 409


def test_unknown_key(client, admin):
    r = client.put("/api/v1/config/nope", json={"value": 1, "expected_version": 1}, headers=admin)
    assert r.status_code == 404


def test_sensitive_key_waits_for_confirmation(client, admin, session):
    key = "risk.per_trade_risk_pct"
    r = client.put(f"/api/v1/config/{key}", json={"value": 0.25, "expected_version": 1},
                   headers=admin)
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "PENDING_CONFIRMATION"
    assert body["entry"]["value"] == 0.5  # unchanged until confirmed

    entry = cfg.apply_change_request(session, body["change_request_id"], "telegram:42")
    assert (entry.value, entry.version) == (0.25, 2)
    assert _entry(client, key)["value"] == 0.25


def test_new_sensitive_request_supersedes_old(session):
    key = "universe.sector_cap_pct"
    _, first = cfg.request_update(session, key, 25.0, 1, "web:admin")
    _, second = cfg.request_update(session, key, 20.0, 1, "web:admin")
    assert session.get(ConfigChangeRequest, first.id).status == "SUPERSEDED"
    with pytest.raises(cfg.RequestNotPending):
        cfg.apply_change_request(session, first.id, "telegram:42")
    assert cfg.apply_change_request(session, second.id, "telegram:42").value == 20.0


def test_expired_request_cannot_apply(session):
    _, req = cfg.request_update(session, "risk.daily_loss_limit_pct", 1.5, 1, "web:admin")
    req.expires_at = utcnow() - timedelta(seconds=1)
    session.commit()
    with pytest.raises(cfg.RequestNotPending):
        cfg.apply_change_request(session, req.id, "telegram:42")
    assert session.get(ConfigChangeRequest, req.id).status == "EXPIRED"


def test_reject_request(session):
    _, req = cfg.request_update(session, "risk.daily_loss_limit_pct", 1.5, 1, "web:admin")
    cfg.reject_change_request(session, req.id, "telegram:42")
    assert cfg.get_entry(session, "risk.daily_loss_limit_pct").value == 2.0
    actions = [a.action for a in session.query(AuditLog).filter_by(target=req.key)]
    assert "config.change_rejected" in actions


def test_config_seed_matches_web_fixtures():
    """Enforce Contract & Config Parity rule between CONFIG_SEED and web/src/mocks/fixtures.ts."""
    fixtures_path = Path(__file__).resolve().parents[2] / "web" / "src" / "mocks" / "fixtures.ts"
    if not fixtures_path.exists():
        pytest.skip("web fixtures.ts not found")
    fixtures_text = fixtures_path.read_text(encoding="utf-8")
    fixture_keys = set(re.findall(r"key:\s*'([^']+)'", fixtures_text))
    seed_keys = {s["key"] for s in CONFIG_SEED}
    missing = seed_keys - fixture_keys
    assert not missing, f"Keys in CONFIG_SEED missing from web/src/mocks/fixtures.ts: {missing}"
