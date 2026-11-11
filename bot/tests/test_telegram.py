from unittest.mock import patch

from app.models import AuditLog, ConfigRegistry, SystemState
from app.settings import Settings, get_settings
from tests.conftest import ADMIN_HASH

TEST_CHAT_ID = 123456789
OPERATOR_USER_ID = 987654321
UNAUTHORIZED_USER_ID = 999999999
SECRET_TOKEN = "super-secret-telegram-webhook-token"


def _make_msg(text: str, user_id: int = OPERATOR_USER_ID, chat_id: int = TEST_CHAT_ID) -> dict:
    return {
        "update_id": 1001,
        "message": {
            "message_id": 42,
            "from": {"id": user_id, "first_name": "Utkrist", "is_bot": False},
            "chat": {"id": chat_id, "type": "private"},
            "text": text,
        },
    }


def _make_callback(data: str, user_id: int = OPERATOR_USER_ID, chat_id: int = TEST_CHAT_ID) -> dict:
    return {
        "update_id": 1002,
        "callback_query": {
            "id": "cb_query_999",
            "from": {"id": user_id, "first_name": "Utkrist"},
            "message": {"message_id": 43, "chat": {"id": chat_id}},
            "data": data,
        },
    }


def test_webhook_secret_token_verification(client):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_webhook_secret=SECRET_TOKEN,
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. Missing header -> 403
    r = client.post("/api/v1/telegram/webhook", json=_make_msg("/status"))
    assert r.status_code == 403

    # 2. Invalid header -> 403
    r = client.post(
        "/api/v1/telegram/webhook",
        json=_make_msg("/status"),
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-token"},
    )
    assert r.status_code == 403

    # 3. Valid header -> 200
    r = client.post(
        "/api/v1/telegram/webhook",
        json=_make_msg("/status"),
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET_TOKEN},
    )
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_missing_webhook_secret_in_prod_returns_503(client):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        bot_env="prod",
        telegram_webhook_secret=None,
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )
    r = client.post("/api/v1/telegram/webhook", json=_make_msg("/status"))
    assert r.status_code == 503
    assert "not configured in production" in r.text


def test_empty_allowlist_in_prod_denies_everyone(client):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        bot_env="prod",
        telegram_webhook_secret=SECRET_TOKEN,
        telegram_chat_id=None,
        telegram_allowed_user_ids="",
    )
    with patch("app.api.send_telegram_message") as mock_send:
        r = client.post(
            "/api/v1/telegram/webhook",
            json=_make_msg("/status", user_id=OPERATOR_USER_ID),
            headers={"X-Telegram-Bot-Api-Secret-Token": SECRET_TOKEN},
        )
        assert r.status_code == 200
        assert mock_send.called
        sent_text = mock_send.call_args[0][0]
        assert "ACCESS DENIED" in sent_text


def test_operator_allowlist_authorization(client):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_webhook_secret=None,
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    with patch("app.api.send_telegram_message") as mock_send:
        # Unauthorized user
        client.post(
            "/api/v1/telegram/webhook",
            json=_make_msg("/status", user_id=UNAUTHORIZED_USER_ID),
        )
        assert mock_send.called
        sent_text = mock_send.call_args[0][0]
        assert "ACCESS DENIED" in sent_text


def test_help_and_start_commands(client):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/help"))
        assert mock_send.called
        assert "PROJECT VANTAGE CONTROL BOT" in mock_send.call_args[0][0]


def test_status_command(client):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/status"))
        assert mock_send.called
        sent = mock_send.call_args[0][0]
        assert "PROJECT VANTAGE STATUS" in sent
        assert "PAPER" in sent
        assert "Circuit Breaker:" in sent


def test_emergency_kill_and_resume_drill(client, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. Trigger /kill via Telegram
    with patch("app.api.send_telegram_message") as mock_send:
        client.post(
            "/api/v1/telegram/webhook",
            json=_make_msg("/kill High market volatility spike"),
        )
        assert mock_send.called
        assert "EMERGENCY KILL SWITCH ACTIVATED" in mock_send.call_args[0][0]

    # Verify database state
    state = session.get(SystemState, 1)
    assert state.halted is True
    assert "High market volatility" in state.halted_reason

    # Verify audit log
    audit = session.query(AuditLog).filter_by(action="system.halt").first()
    assert audit is not None
    assert audit.actor == f"telegram:{OPERATOR_USER_ID}"

    # Verify /health endpoint reports halted
    health = client.get("/api/v1/health").json()
    assert health["status"] == "halted"

    # 2. Trigger /resume via Telegram
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/resume"))
        assert mock_send.called
        assert "SYSTEM RESUMED" in mock_send.call_args[0][0]

    # Verify database cleared halt
    session.refresh(state)
    assert state.halted is False
    assert state.halted_reason is None

    # Verify /health endpoint back to normal
    health = client.get("/api/v1/health").json()
    assert health["status"] != "halted"


def test_sensitive_config_2fa_confirmation_drill(client, admin, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        admin_password_hash=ADMIN_HASH,
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. Web admin requests sensitive update (risk.per_trade_risk_pct: 0.5 -> 0.25)
    r = client.put(
        "/api/v1/config/risk.per_trade_risk_pct",
        json={"value": 0.25, "expected_version": 1, "reason": "Pre-earnings hedge"},
        headers=admin,
    )
    assert r.status_code == 202
    req_id = r.json()["change_request_id"]

    # 2. Operator checks /pending
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/pending"))
        assert mock_send.called
        assert req_id in mock_send.call_args[0][0]

    # 3. Operator approves via /confirm <req_id>
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg(f"/confirm {req_id}"))
        assert mock_send.called
        assert "CONFIG CHANGE APPLIED" in mock_send.call_args[0][0]

    # 4. Verify live registry updated
    entry = session.get(ConfigRegistry, "risk.per_trade_risk_pct")
    assert entry.value == 0.25
    assert entry.version == 2

    # 5. Verify audit log shows Telegram approval actor
    audit = (
        session.query(AuditLog)
        .filter_by(action="config.update", target="risk.per_trade_risk_pct")
        .first()
    )
    assert audit.actor == f"telegram:{OPERATOR_USER_ID}"


def test_sensitive_config_rejection(client, admin, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        admin_password_hash=ADMIN_HASH,
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. Web admin requests sensitive update
    r = client.put(
        "/api/v1/config/risk.daily_loss_limit_pct",
        json={"value": 1.5, "expected_version": 1, "reason": "Tighter stop"},
        headers=admin,
    )
    assert r.status_code == 202
    req_id = r.json()["change_request_id"]

    # 2. Operator rejects via clickable /reject_<req_id>
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg(f"/reject_{req_id}"))
        assert mock_send.called
        assert "CONFIG CHANGE REJECTED" in mock_send.call_args[0][0]

    # 3. Value unchanged
    entry = session.get(ConfigRegistry, "risk.daily_loss_limit_pct")
    assert entry.value == 2.0


def test_inline_callback_query_drill(client, admin, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        admin_password_hash=ADMIN_HASH,
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. Web admin requests sensitive update
    r = client.put(
        "/api/v1/config/universe.sector_cap_pct",
        json={"value": 25.0, "expected_version": 1},
        headers=admin,
    )
    req_id = r.json()["change_request_id"]

    # 2. Operator clicks inline Confirm button
    with (
        patch("app.api.send_telegram_message") as mock_send,
        patch("app.telegram_service.answer_callback_query") as mock_ack,
    ):
        client.post("/api/v1/telegram/webhook", json=_make_callback(f"confirm:{req_id}"))
        assert mock_ack.called
        assert mock_send.called
        assert "CONFIG CHANGE APPLIED" in mock_send.call_args[0][0]

    entry = session.get(ConfigRegistry, "universe.sector_cap_pct")
    assert entry.value == 25.0


def test_telegram_alert_broadcast_endpoint(client, admin):
    with patch("app.api.send_telegram_message", return_value=True) as mock_send:
        r = client.post(
            "/api/v1/telegram/alert",
            json={
                "text": "🚨 CRITICAL RISK BREACH: Drawdown exceeded 8%",
                "chat_id": str(TEST_CHAT_ID),
            },
            headers=admin,
        )
        assert r.status_code == 200
        assert r.json() == {"ok": True, "sent": True}
        assert mock_send.called


def test_telegram_setup_cli_helpers():
    from app.telegram_setup import delete_webhook, get_webhook_info, set_webhook

    mock_resp = patch("httpx.Client.post").start()
    mock_get = patch("httpx.Client.get").start()

    try:
        mock_resp.return_value.status_code = 200
        mock_resp.return_value.json.return_value = {"ok": True, "result": True}
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "ok": True,
            "result": {"url": "https://test/webhook"},
        }

        with patch("app.telegram_setup.get_settings") as mock_settings:
            mock_settings.return_value = Settings(
                telegram_bot_token="test-token",
                telegram_webhook_secret="test-secret",
            )
            res = set_webhook("https://example.com/api/v1/telegram/webhook")
            assert res["ok"] is True
            assert mock_resp.called

            info = get_webhook_info()
            assert info["ok"] is True
            assert mock_get.called

            deleted = delete_webhook()
            assert deleted["ok"] is True
    finally:
        patch.stopall()
