"""WP-13: Telegram client for outgoing messages and alerts.

Communicates with the Telegram Bot API (https://api.telegram.org/bot<token>/).
When TELEGRAM_BOT_TOKEN is unset (e.g. local dev / tests without real credentials),
it logs the message safely without throwing errors.
"""

import logging
from typing import Any

import httpx

from app.settings import get_settings

logger = logging.getLogger("telegram_client")
TELEGRAM_API_BASE = "https://api.telegram.org"


def send_telegram_message(
    text: str,
    reply_markup: dict[str, Any] | None = None,
    chat_id: str | int | None = None,
    parse_mode: str = "HTML",
) -> bool:
    """Send a message to the operator or group. Returns True if successfully sent."""
    settings = get_settings()
    token = settings.telegram_bot_token
    target_chat = chat_id or settings.telegram_chat_id

    if not token or not target_chat:
        logger.info("[Telegram Dry-Run] To %s: %s (markup=%s)", target_chat, text, reply_markup)
        return False

    url = f"{TELEGRAM_API_BASE}/bot{token}/sendMessage"
    payload: dict[str, Any] = {
        "chat_id": target_chat,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(url, json=payload)
            if resp.status_code != 200:
                logger.warning("Telegram sendMessage returned %d: %s", resp.status_code, resp.text)
                return False
            return True
    except Exception as exc:
        logger.warning("Failed to send Telegram message: %s", exc)
        return False


def answer_callback_query(callback_query_id: str, text: str | None = None) -> bool:
    """Acknowledge Telegram callback query (removes loading state on inline buttons)."""
    settings = get_settings()
    token = settings.telegram_bot_token
    if not token:
        return False

    url = f"{TELEGRAM_API_BASE}/bot{token}/answerCallbackQuery"
    payload: dict[str, Any] = {"callback_query_id": callback_query_id}
    if text:
        payload["text"] = text

    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(url, json=payload)
            return resp.status_code == 200
    except Exception as exc:
        logger.warning("Failed to answer callback query: %s", exc)
        return False


# --- Message formatting helpers ---


def make_inline_approval_keyboard(request_id: str) -> dict[str, Any]:
    """Generates an inline keyboard with Confirm and Reject buttons for a change request."""
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Confirm", "callback_data": f"confirm:{request_id}"},
                {"text": "❌ Reject", "callback_data": f"reject:{request_id}"},
            ]
        ]
    }

