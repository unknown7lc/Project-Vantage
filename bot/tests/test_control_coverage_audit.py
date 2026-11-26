"""WP-60: Exhaustive Control Coverage Audit tests for all CONFIG_SEED keys."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import config_service as cfg
from app.config_seed import CONFIG_SEED

REQUIRED_SENSITIVE_KEYS = {
    "risk.per_trade_risk_pct",
    "risk.max_position_size_pct",
    "risk.daily_loss_limit_pct",
    "risk.max_drawdown_limit_pct",
    "universe.sector_cap_pct",
    "intraday.squareoff_time",
    "llm.daily_call_cap",
    "execution.order_type",
    "swing.enabled",
    "strategy.trend_breakout.enabled",
    "strategy.mean_reversion.enabled",
    "strategy.fusion.enabled",
    "strategy.earnings_drift.enabled",
}


def _pick_alternate_value(entry: dict) -> object:
    """Return a valid value distinct from the default for any CONFIG_SEED entry."""
    t = entry["type"]
    default = entry["default"]
    if t == "boolean":
        return not default
    if t == "select":
        return next(opt for opt in entry["options"] if opt != default)
    if t == "number":
        lo = entry["min"]
        hi = entry["max"]
        step = entry["step"]
        is_int = step is not None and float(step).is_integer() and float(lo).is_integer()
        candidate = default + step if default + step <= hi else default - step
        return int(round(candidate)) if is_int else round(float(candidate), 4)
    if entry["key"] == "intraday.squareoff_time":
        return "15:05"
    return f"{default}_edited"


def test_every_seed_key_is_listed_and_in_schema(client):
    entries = {e["key"]: e for e in client.get("/api/v1/config").json()}
    schema_props = client.get("/api/v1/config/schema").json()["properties"]
    seed_keys = {s["key"] for s in CONFIG_SEED}

    assert set(entries.keys()) == seed_keys
    assert set(schema_props.keys()) == seed_keys


def test_critical_safety_keys_are_sensitive():
    by_key = {s["key"]: s for s in CONFIG_SEED}
    for key in REQUIRED_SENSITIVE_KEYS:
        assert key in by_key, f"Missing required safety key {key}"
        assert by_key[key]["level"] == "sensitive", f"{key} must be sensitive (2FA-guarded)"


def test_every_config_key_is_editable_with_proper_2fa_gate(client, session):
    from app.security import require_admin

    client.app.dependency_overrides[require_admin] = lambda: "web:wp60_auditor"
    try:
        for seed_entry in CONFIG_SEED:
            key = seed_entry["key"]
            new_val = _pick_alternate_value(seed_entry)

            resp = client.put(
                f"/api/v1/config/{key}",
                json={"value": new_val, "expected_version": 1, "reason": "wp60 audit"},
            )

            if seed_entry["level"] == "normal":
                assert resp.status_code == 200, f"{key} failed normal edit: {resp.text}"
                body = resp.json()
                assert body["status"] == "APPLIED", key
                assert body["entry"]["value"] == new_val, key
                assert body["entry"]["version"] == 2, key
            else:
                assert resp.status_code == 202, f"{key} failed sensitive edit: {resp.text}"
                body = resp.json()
                assert body["status"] == "PENDING_CONFIRMATION", key
                assert body["entry"]["value"] == seed_entry["default"], key
                req_id = body["change_request_id"]
                assert req_id is not None, key

                applied = cfg.apply_change_request(session, req_id, "telegram:wp60_auditor")
                assert applied.value == new_val, key
                assert applied.version == 2, key
    finally:
        client.app.dependency_overrides.pop(require_admin, None)


def test_every_config_key_rejects_invalid_values(client):
    from app.security import require_admin

    client.app.dependency_overrides[require_admin] = lambda: "web:wp60_auditor"
    try:
        for seed_entry in CONFIG_SEED:
            key = seed_entry["key"]
            t = seed_entry["type"]

            if t == "boolean":
                bad_values = ["true", 1]
            elif t == "select":
                bad_values = ["__INVALID_OPTION__"]
            elif t == "number":
                bad_values = [seed_entry["min"] - 1, seed_entry["max"] + 1, True]
            else:
                bad_values = ["", "   ", 123]

            for bad in bad_values:
                resp = client.put(
                    f"/api/v1/config/{key}",
                    json={"value": bad, "expected_version": 1},
                )
                assert resp.status_code == 422, f"{key} accepted invalid value {bad!r}: {resp.text}"
    finally:
        client.app.dependency_overrides.pop(require_admin, None)


def test_config_seed_and_web_fixtures_full_key_parity():
    fixtures_path = Path(__file__).resolve().parents[2] / "web" / "src" / "mocks" / "fixtures.ts"
    if not fixtures_path.exists():
        pytest.skip("web fixtures.ts not found")
    fixtures_text = fixtures_path.read_text(encoding="utf-8")
    fixture_keys = set(re.findall(r"key:\s*'([^']+)'", fixtures_text))
    seed_keys = {s["key"] for s in CONFIG_SEED}
    assert fixture_keys == seed_keys
