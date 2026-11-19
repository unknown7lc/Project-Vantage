from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import patch

from app.models import (
    AuditLog,
    ConfigRegistry,
    Order,
    Position,
    SystemState,
    Trade,
)
from app.settings import Settings, get_settings
from app.telegram_service import format_exit_alert, format_trade_alert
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


def test_positions_command(client, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. No open positions
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/positions"))
        assert mock_send.called
        assert "No open positions" in mock_send.call_args[0][0]

    # 2. Add open position
    pos = Position(
        id="pos_rel_1",
        profile_id="default",
        symbol="RELIANCE",
        side="BUY",
        quantity=10,
        entry_price=Decimal("2500.00"),
        stop_loss=Decimal("2450.00"),
        target=Decimal("2600.00"),
        strategy="trend_breakout",
        horizon="INTRADAY",
        mode="PAPER",
        opened_at=datetime.now(UTC),
    )
    session.add(pos)
    session.commit()

    # 3. Query all positions
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/positions"))
        assert mock_send.called
        sent = mock_send.call_args[0][0]
        assert "OPEN POSITIONS" in sent
        assert "RELIANCE" in sent
        assert "BUY x 10" in sent
        assert "₹2,500.00" in sent

    # 4. Filter by profile
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/positions live_pilot"))
        assert mock_send.called
        assert "No open positions for profile 'live_pilot'" in mock_send.call_args[0][0]


def test_orders_command(client, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. No orders today
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/orders"))
        assert mock_send.called
        assert "No orders placed today" in mock_send.call_args[0][0]

    # 2. Add an order
    ord1 = Order(
        id="ord_tcs_1",
        profile_id="default",
        symbol="TCS",
        side="BUY",
        order_type="LIMIT",
        quantity=5,
        price=Decimal("3500.00"),
        status="PENDING",
        strategy="trend_pullback",
        horizon="INTRADAY",
        mode="PAPER",
        placed_at=datetime.now(UTC),
    )
    session.add(ord1)
    session.commit()

    # 3. Query orders
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/orders"))
        assert mock_send.called
        sent = mock_send.call_args[0][0]
        assert "TODAY'S ORDERS" in sent
        assert "TCS" in sent
        assert "PENDING" in sent
        assert "₹3,500.00" in sent


def test_pnl_command(client, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # 1. Add trade
    trade = Trade(
        id="trd_infy_1",
        profile_id="default",
        position_id="pos_infy_1",
        symbol="INFY",
        side="BUY",
        quantity=20,
        entry_price=Decimal("1500.00"),
        exit_price=Decimal("1550.00"),
        realized_pnl_paise=100000,  # ₹1,000.00
        fees_paise=4000,            # ₹40.00
        r_multiple=Decimal("2.0"),
        strategy="gap_continuation",
        horizon="INTRADAY",
        mode="PAPER",
        exit_reason="TARGET_HIT",
        opened_at=datetime.now(UTC),
        closed_at=datetime.now(UTC),
    )
    session.add(trade)
    session.commit()

    # 2. Check /pnl
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/pnl"))
        assert mock_send.called
        sent = mock_send.call_args[0][0]
        assert "PNL SUMMARY" in sent
        assert "Default Paper Profile" in sent
        assert "+₹1,000.00" in sent
        assert "1W / 0L" in sent
        assert "100% win rate" in sent

    # 3. Check /pnl with unknown profile
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/pnl unknown_profile"))
        assert mock_send.called
        assert "Profile not found" in mock_send.call_args[0][0]


def test_risk_and_digest_commands(client, session):
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://",
        telegram_chat_id=str(TEST_CHAT_ID),
        telegram_allowed_user_ids=str(OPERATOR_USER_ID),
    )

    # Test /risk
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/risk"))
        assert mock_send.called
        sent = mock_send.call_args[0][0]
        assert "RISK ENGINE & CIRCUIT BREAKER CONSOLE" in sent
        assert "System State" in sent
        assert "Open Positions:" in sent
        assert "Daily Loss Circuit Breaker:" in sent

    # Test /digest
    with patch("app.api.send_telegram_message") as mock_send:
        client.post("/api/v1/telegram/webhook", json=_make_msg("/digest"))
        assert mock_send.called
        sent = mock_send.call_args[0][0]
        assert "PROJECT VANTAGE DAILY DIGEST" in sent
        assert "default" in sent
        assert "System Telemetry & Risk" in sent


def test_trade_alert_formatter_and_endpoint(client, admin):
    # Unit test formatter
    msg = format_trade_alert(
        symbol="RELIANCE",
        side="BUY",
        quantity=42,
        horizon="INTRADAY",
        profile_id="default",
        entry_price=2918.40,
        stop_loss=2884.10,
        target=2986.00,
        risk_paise=144100,
        risk_pct=0.14,
        size_pct=12.3,
        strategy="trend_breakout",
        confidence=0.71,
        reasons=[
            "Closed above 20-day high on 1.9x average volume",
            "News: refinery margin upgrade, score +0.62 (materiality high)",
            "Sector (Energy) exposure after trade: 17% / cap 30%",
        ],
        risk_gate_status="APPROVED (all 11 checks passed)",
        journal_id="dec_01J9",
        tick_time="10:20 IST",
        mode="PAPER",
    )
    assert "[PAPER] <b>BUY RELIANCE x 42 [INTRADAY]</b>" in msg
    assert "Profile: <code>default</code>" in msg
    assert "Entry: ₹2,918.40" in msg
    assert "Risk: ₹1,441.00 (0.14% of equity)" in msg
    assert "Confidence: 0.71" in msg
    assert "1. Closed above 20-day high" in msg
    assert "Risk gate: <b>APPROVED (all 11 checks passed)</b>" in msg
    assert "Journal: <code>/decisions/dec_01J9</code>" in msg

    # API Endpoint test
    with patch("app.telegram_service.send_telegram_message", return_value=True) as mock_send:
        payload = {
            "symbol": "RELIANCE",
            "side": "BUY",
            "quantity": 42,
            "horizon": "INTRADAY",
            "profile_id": "default",
            "entry_price": 2918.40,
            "stop_loss": 2884.10,
            "target": 2986.00,
            "risk_paise": 144100,
            "risk_pct": 0.14,
            "size_pct": 12.3,
            "strategy": "trend_breakout",
            "confidence": 0.71,
            "reasons": ["Breakout above resistance"],
            "risk_gate_status": "APPROVED",
        }
        r = client.post("/api/v1/telegram/alert/trade", json=payload, headers=admin)
        assert r.status_code == 200
        assert r.json() == {"ok": True, "sent": True}
        assert mock_send.called
        assert "BUY RELIANCE x 42" in mock_send.call_args[0][0]


def test_exit_alert_formatter_and_endpoint(client, admin):
    # Unit test formatter
    msg = format_exit_alert(
        symbol="RELIANCE",
        side="BUY",
        quantity=42,
        horizon="INTRADAY",
        profile_id="default",
        entry_price=2918.40,
        exit_price=2986.00,
        realized_pnl_paise=283920,
        realized_pnl_pct=2.32,
        r_multiple=2.0,
        exit_reason="TARGET_HIT",
        strategy="trend_breakout",
        holding_time="45m",
        mode="PAPER",
    )
    assert "[PAPER] <b>EXIT RELIANCE x 42 [INTRADAY]</b>" in msg
    assert "Profile: <code>default</code>" in msg
    assert "Exit: ₹2,986.00 (Entry: ₹2,918.40)" in msg
    assert "Realized PnL: 🟢 +₹2,839.20 (+2.32%) | R-Multiple: +2.0R" in msg
    assert "Reason: <b>TARGET_HIT</b>" in msg
    assert "Holding Time: 45m" in msg

    # API Endpoint test
    with patch("app.telegram_service.send_telegram_message", return_value=True) as mock_send:
        payload = {
            "symbol": "RELIANCE",
            "side": "BUY",
            "quantity": 42,
            "horizon": "INTRADAY",
            "profile_id": "default",
            "entry_price": 2918.40,
            "exit_price": 2986.00,
            "realized_pnl_paise": 283920,
            "realized_pnl_pct": 2.32,
            "r_multiple": 2.0,
            "exit_reason": "TARGET_HIT",
            "strategy": "trend_breakout",
            "holding_time": "45m",
        }
        r = client.post("/api/v1/telegram/alert/exit", json=payload, headers=admin)
        assert r.status_code == 200
        assert r.json() == {"ok": True, "sent": True}
        assert mock_send.called
        assert "EXIT RELIANCE x 42" in mock_send.call_args[0][0]


def test_daily_digest_api_endpoint(client, admin):
    with patch("app.telegram_service.send_telegram_message", return_value=True) as mock_send:
        r = client.post(
            "/api/v1/telegram/digest",
            json={},
            headers=admin,
        )
        assert r.status_code == 200
        res = r.json()
        assert res["ok"] is True
        assert res["sent"] is True
        assert "PROJECT VANTAGE DAILY DIGEST" in res["digest"]
        assert mock_send.called


def test_engine_service_dispatch_trade_alerts(session):
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal
    from unittest.mock import patch

    from app.engine.ports import ProfileTickResult
    from app.engine.service import _dispatch_trade_alerts
    from app.engine.tick import TickResult
    from app.models import Position, Profile
    from app.paper.account import OrderEvent
    from app.paper.accounting import ClosedTrade
    from app.paper.common import ExitReason, Horizon, OrderType, Side

    # Set up profile
    prof = Profile(id="test_prof", name="Test Profile", starting_capital_paise=10000000)
    session.add(prof)
    pos = Position(
        id="test_prof:1",
        profile_id="test_prof",
        symbol="TCS",
        side="BUY",
        quantity=10,
        entry_price=Decimal("4000.00"),
        stop_loss=Decimal("3950.00"),
        target=Decimal("4100.00"),
        strategy="trend_breakout",
        horizon="INTRADAY",
    )
    session.add(pos)
    session.commit()

    now = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)
    # 1. Entry fill event
    entry_ev = OrderEvent(
        order_id=101,
        symbol="TCS",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=10,
        status="FILLED",
        ts=now,
        fill_price=Decimal("4000.00"),
        position_id=1,
    )

    # 2. Exit trade event
    closed_tr = ClosedTrade(
        position_id=1,
        symbol="INFY",
        side=Side.BUY,
        quantity=20,
        entry_price=Decimal("1800.00"),
        exit_price=Decimal("1850.00"),
        opened_at=now - timedelta(minutes=30),
        closed_at=now,
        strategy="momentum_pullback",
        horizon=Horizon.INTRADAY,
        exit_reason=ExitReason.TARGET_HIT,
        gross_pnl_paise=100000,
        fees_paise=2500,
        net_pnl_paise=97500,
        r_multiple=Decimal("2.50"),
    )
    exit_ev = OrderEvent(
        order_id=102,
        symbol="INFY",
        side=Side.SELL,
        order_type=OrderType.LIMIT,
        quantity=20,
        status="FILLED",
        ts=now,
        fill_price=Decimal("1850.00"),
        position_id=1,
        trade=closed_tr,
        exit_reason=ExitReason.TARGET_HIT,
    )

    prof_result = ProfileTickResult("test_prof")
    prof_result.events.extend([entry_ev, exit_ev])
    tick_result = TickResult("OK", profiles=[prof_result])

    with patch("app.engine.service.send_trade_alert") as mock_trade, \
         patch("app.engine.service.send_exit_alert") as mock_exit:
        _dispatch_trade_alerts(session, tick_result)
        assert mock_trade.called
        assert mock_exit.called

        trade_args = mock_trade.call_args[1]
        assert trade_args["symbol"] == "TCS"
        assert trade_args["quantity"] == 10
        assert trade_args["entry_price"] == 4000.0
        assert trade_args["profile_id"] == "test_prof"

        exit_args = mock_exit.call_args[1]
        assert exit_args["symbol"] == "INFY"
        assert exit_args["quantity"] == 20
        assert exit_args["realized_pnl_paise"] == 97500
        assert exit_args["holding_time"] == "30m"

