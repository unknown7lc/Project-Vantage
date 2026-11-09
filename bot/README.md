# Project Vantage - bot

Python 3.12 FastAPI service: control plane API, config registry, audit log, and (from WP-12) the
cron-triggered tick worker. Contract: [`../contract/openapi.yaml`](../contract/openapi.yaml).

| Area | Owner | Files |
|------|-------|-------|
| WP-10 schema + migrations | Utkrist | `app/models.py`, `alembic/versions/` |
| WP-11 control plane, config registry, audit, auth | Utkrist | `app/api.py`, `app/config_service.py`, `app/security.py`, `app/config_seed.py` |
| WP-12 tick loop, locks, NSE calendar | Shaan | writes `tick_runs`; replaces `app/market_clock.is_trading_day` |
| WP-13 Telegram | Utkrist | calls `config_service.apply_change_request` / `reject_change_request` |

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

## Checks

```bash
uv run ruff check .
uv run pytest          # includes a test that migrations == models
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

| Method | Path | Auth |
|--------|------|------|
| GET | `/api/v1/health` | public |
| GET | `/api/v1/system/status` | public |
| GET | `/api/v1/config` | public |
| GET | `/api/v1/config/schema` | public |
| PUT | `/api/v1/config/{key}` | admin bearer |
| GET | `/api/v1/audit` | admin bearer |

The other contract endpoints are still served by the web mock client until their WPs land.

