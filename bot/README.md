# Project Vantage - bot

Python 3.12 FastAPI service: control plane API, config registry, audit log, and (from WP-12) the
cron-triggered tick worker. Contract: [`../contract/openapi.yaml`](../contract/openapi.yaml).

| Area | Owner | Files |
|------|-------|-------|
| WP-10 schema + migrations | Utkrist | `app/models.py`, `alembic/versions/` |
| WP-11 control plane, config registry, audit, auth | Utkrist | `app/api.py`, `app/config_service.py`, `app/security.py`, `app/config_seed.py` |
| WP-12 tick loop, locks, NSE calendar | Shaan | writes `tick_runs`; replaces `app/market_clock.is_trading_day` |
| WP-13 Telegram bot skeleton & webhook | Utkrist | `app/telegram_service.py`, `app/telegram_client.py` |

## Run locally

```bash
cd bot
uv sync                                 # installs Python 3.12 + deps into .venv
cp .env.example .env                    # SQLite by default; set DATABASE_URL for Neon
uv run python -m app.security hash      # paste the output into ADMIN_PASSWORD_HASH
uv run alembic upgrade head             # create tables
uv run python -m app.seed               # insert config keys + system_state (idempotent)
uv run uvicorn app.main:app --reload    # http://localhost:8000/api/docs
```

Point the web app at it with `VITE_API_BASE=http://localhost:8000` in `web/.env.local`.

## Telegram Bot (WP-13)

The bot handles two-way communications with the operator via Telegram (@Project_Vantage_Bot):

- **Webhook endpoint**: `POST /api/v1/telegram/webhook` (validated against `TELEGRAM_WEBHOOK_SECRET`).
- **Webhook setup CLI**:
  ```bash
  # Register public webhook (automatically sends TELEGRAM_WEBHOOK_SECRET):
  uv run python -m app.telegram_setup set-webhook https://<bot-url>/api/v1/telegram/webhook

  # Inspect active webhook status:
  uv run python -m app.telegram_setup get-info

  # Delete webhook:
  uv run python -m app.telegram_setup delete-webhook
  ```
- **Access control**: Only Telegram user IDs in `TELEGRAM_ALLOWED_USER_IDS` / `TELEGRAM_CHAT_ID` may issue commands. In `BOT_ENV=prod`, an empty allowlist denies all commands.
- **Commands**:
  - `/status` — Live IST market session, mode (`PAPER`/`LIVE`), kill-switch status, and tick count.
  - `/kill <reason>` — 🚨 Instant emergency halt (sets `SystemState.halted = True`, writes audit log).
  - `/resume` — Clears emergency halt and resumes trading engine.
  - `/pending` — Lists active sensitive configuration change requests awaiting 2FA confirmation.
  - `/confirm <id>` (or `/confirm_<id>`) — Approves sensitive config change and updates live registry.
  - `/reject <id>` (or `/reject_<id>`) — Rejects and cancels pending config change.
  - Inline buttons: Tap `[✅ Confirm]` or `[❌ Reject]` directly under notification alerts.
- **Alert broadcast**: `POST /api/v1/telegram/alert` (admin bearer protected).

## Checks

```bash
uv run ruff check .
uv run pytest          # includes 34 tests covering health, config 2FA drills, and Telegram
```

## Schema rules

- Money is integer paise (`BIGINT`); prices are `NUMERIC(12,2)`. No floats for money.
- Timestamps are `timestamptz`, stored in UTC; the API returns IST for humans.
- Every tunable value is a `config_registry` row (type, min, max, step, unit, level, version).
- Every control action writes an `audit_log` row (`actor` = `web:admin`, `telegram:<id>`, `system`).
- Sensitive keys never change directly: `PUT /config/{key}` opens a `config_change_requests` row
  (10 min TTL) that Telegram confirmation applies. A newer request supersedes an older one.
- Schema change = edit `app/models.py`, then
  `uv run alembic revision --autogenerate -m "..."`, review the file, run `pytest`.

## Endpoints implemented

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/api/v1/health` | public | Session & DB health check |
| GET | `/api/v1/system/status` | public | Telemetry & free-tier counters |
| GET | `/api/v1/config` | public | List 17 config registry entries |
| GET | `/api/v1/config/schema` | public | JSON Schema for config knobs |
| PUT | `/api/v1/config/{key}` | admin bearer | Versioned config update (2FA drill) |
| GET | `/api/v1/audit` | admin bearer | Append-only audit trail |
| POST | `/api/v1/telegram/webhook` | secret token | Telegram bot webhook dispatcher |
| POST | `/api/v1/telegram/alert` | admin bearer | Broadcast operator alert |

The other contract endpoints are still served by the web mock client until their WPs land.

