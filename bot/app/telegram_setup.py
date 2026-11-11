"""WP-13: CLI helper to register or inspect Telegram webhooks.

Usage:
  uv run python -m app.telegram_setup set-webhook https://<bot-url>/api/v1/telegram/webhook
  uv run python -m app.telegram_setup get-info
  uv run python -m app.telegram_setup delete-webhook
"""

import json
import sys
from typing import Any

import httpx

from app.settings import get_settings

TELEGRAM_API_BASE = "https://api.telegram.org"


def set_webhook(url: str, drop_pending_updates: bool = False) -> dict[str, Any]:
    settings = get_settings()
    token = settings.telegram_bot_token
    secret = settings.telegram_webhook_secret

    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured in settings or environment")

    endpoint = f"{TELEGRAM_API_BASE}/bot{token}/setWebhook"
    payload: dict[str, Any] = {
        "url": url,
        "allowed_updates": ["message", "callback_query"],
        "drop_pending_updates": drop_pending_updates,
    }
    if secret:
        payload["secret_token"] = secret

    with httpx.Client(timeout=10.0) as client:
        resp = client.post(endpoint, json=payload)
        resp.raise_for_status()
        return resp.json()


def get_webhook_info() -> dict[str, Any]:
    settings = get_settings()
    token = settings.telegram_bot_token
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured in settings or environment")

    endpoint = f"{TELEGRAM_API_BASE}/bot{token}/getWebhookInfo"
    with httpx.Client(timeout=10.0) as client:
        resp = client.get(endpoint)
        resp.raise_for_status()
        return resp.json()


def delete_webhook(drop_pending_updates: bool = False) -> dict[str, Any]:
    settings = get_settings()
    token = settings.telegram_bot_token
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured in settings or environment")

    endpoint = f"{TELEGRAM_API_BASE}/bot{token}/deleteWebhook"
    payload = {"drop_pending_updates": drop_pending_updates}
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(endpoint, json=payload)
        resp.raise_for_status()
        return resp.json()


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print("Usage:")
        print("  python -m app.telegram_setup set-webhook <webhook_url>")
        print("  python -m app.telegram_setup get-info")
        print("  python -m app.telegram_setup delete-webhook")
        sys.exit(0)

    action = args[0]
    try:
        if action == "set-webhook":
            if len(args) < 2:
                sys.exit("Error: missing webhook URL. Example: set-webhook https://domain/api/v1/telegram/webhook")
            url = args[1]
            print(f"Registering webhook: {url}")
            res = set_webhook(url)
            print(json.dumps(res, indent=2))
        elif action in ("get-info", "get-webhook-info"):
            res = get_webhook_info()
            print(json.dumps(res, indent=2))
        elif action == "delete-webhook":
            res = delete_webhook()
            print(json.dumps(res, indent=2))
        else:
            sys.exit(f"Unknown action: {action}")
    except Exception as exc:
        sys.exit(f"Failed: {exc}")


if __name__ == "__main__":
    main()

